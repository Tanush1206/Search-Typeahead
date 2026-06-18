import threading
import time
import os
import json
from collections import defaultdict
from typing import Dict, Optional

from .store import QueryStore


class BatchWriter:
    def __init__(self, store: QueryStore, batch_size: int = 100,
                 flush_interval: float = 1.0, wal_path: Optional[str] = None):
        self.store = store
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.wal_path = wal_path

        self._buffer: Dict[str, int] = defaultdict(int)
        self._buffered_recent: Dict[str, float] = defaultdict(float)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self.total_submissions = 0
        self.total_flushes = 0
        self.total_store_writes = 0

    def submit(self, query: str, recent_bump: float = 1.0) -> None:
        query = query.lower().strip()
        if not query:
            return
        with self._lock:
            self._buffer[query] += 1
            self._buffered_recent[query] += recent_bump
            self.total_submissions += 1
            self._append_wal(query)
            size_trigger = len(self._buffer) >= self.batch_size
        if size_trigger:
            self.flush()

    def flush(self) -> int:
        with self._lock:
            if not self._buffer:
                return 0
            pending = dict(self._buffer)
            pending_recent = dict(self._buffered_recent)
            self._buffer.clear()
            self._buffered_recent.clear()

        now = time.time()
        for query, count in pending.items():
            self.store.add_query(query, count=count,
                                 recent_bump=pending_recent.get(query, 0.0), now=now)
        self.total_flushes += 1
        self.total_store_writes += len(pending)
        self._truncate_wal()
        return len(pending)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._recover_wal()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self.flush()

    def _run(self) -> None:
        while not self._stop.wait(self.flush_interval):
            self.flush()

    # WAL: append every submission; replay on restart so a crash between
    # flushes loses at most the un-flushed batch.
    def _append_wal(self, query: str) -> None:
        if not self.wal_path:
            return
        try:
            with open(self.wal_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"q": query, "t": time.time()}) + "\n")
        except OSError:
            pass

    def _truncate_wal(self) -> None:
        if self.wal_path and os.path.exists(self.wal_path):
            try:
                open(self.wal_path, "w").close()
            except OSError:
                pass

    def _recover_wal(self) -> None:
        if not self.wal_path or not os.path.exists(self.wal_path):
            return
        recovered = 0
        try:
            with open(self.wal_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    self._buffer[rec["q"]] += 1
                    self._buffered_recent[rec["q"]] += 1.0
                    recovered += 1
        except (OSError, json.JSONDecodeError):
            pass
        if recovered:
            self.flush()

    def stats(self) -> dict:
        with self._lock:
            buffered = len(self._buffer)
        reduction = (round(1 - self.total_store_writes / self.total_submissions, 4)
                     if self.total_submissions else 0.0)
        return {
            "total_submissions": self.total_submissions,
            "total_store_writes": self.total_store_writes,
            "total_flushes": self.total_flushes,
            "currently_buffered": buffered,
            "write_reduction_ratio": reduction,
        }
