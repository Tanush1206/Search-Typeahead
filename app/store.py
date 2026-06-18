import math
import time
import heapq
from typing import Dict, List, Optional, Tuple

RECENCY_WEIGHT = 50000.0
HALF_LIFE_SECONDS = 600.0



class QueryStore:
    def __init__(self, k: int = 10, half_life: float = HALF_LIFE_SECONDS,
                 recency_weight: float = RECENCY_WEIGHT):
        self.k = k
        self.half_life = half_life
        self.recency_weight = recency_weight
        self.counts: Dict[str, int] = {}
        self.recent: Dict[str, float] = {}
        self._recent_ts: Dict[str, float] = {}
        self.prefix_map: Dict[str, set[str]] = {}
        self._decay_lambda = math.log(2) / half_life
        self.write_ops = 0

    def _decayed_recent(self, query: str, now: float) -> float:
        r = self.recent.get(query, 0.0)
        if r == 0.0:
            return 0.0
        dt = now - self._recent_ts.get(query, now)
        return r * math.exp(-self._decay_lambda * dt)

    # ranking score = all-time popularity + decaying recent activity
    def score(self, query: str, now: Optional[float] = None) -> float:
        now = now if now is not None else time.time()
        return self.counts.get(query, 0) + self.recency_weight * self._decayed_recent(query, now)

    def add_query(self, query: str, count: int = 1, recent_bump: float = 0.0,
                  now: Optional[float] = None) -> None:
        now = now if now is not None else time.time()
        new = query not in self.counts
        self.counts[query] = self.counts.get(query, 0) + count
        if recent_bump:
            self.recent[query] = self._decayed_recent(query, now) + recent_bump
            self._recent_ts[query] = now
        if new:
            for i in range(1, len(query) + 1):
                prefix = query[:i]
                if prefix not in self.prefix_map:
                    self.prefix_map[prefix] = set()
                self.prefix_map[prefix].add(query)
        self.write_ops += 1

    def suggest(self, prefix: str, now: Optional[float] = None) -> List[dict]:
        now = now if now is not None else time.time()
        prefix = (prefix or "").lower().strip()
        if prefix == "":
            return []
        words = self.prefix_map.get(prefix, set())
        top = heapq.nlargest(self.k, ((self.score(w, now), w) for w in words),
                             key=lambda x: (x[0], -len(x[1])))
        return [{"query": w, "count": self.counts.get(w, 0), "score": round(s, 2)}
                for s, w in top]

    def trending(self, limit: int = 10, now: Optional[float] = None) -> List[dict]:
        now = now if now is not None else time.time()
        scored = [(self._decayed_recent(q, now), q) for q in self.recent
                  if self._decayed_recent(q, now) > 1e-6]
        top = heapq.nlargest(limit, scored, key=lambda x: x[0])
        return [{"query": q, "recent": round(r, 3), "count": self.counts.get(q, 0)}
                for r, q in top]

    def num_queries(self) -> int:
        return len(self.counts)
