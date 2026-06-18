import time
import os
from typing import Optional

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .store import QueryStore
from .cache import DistributedCache
from .batch_writer import BatchWriter
from .dataset import load_dataset

DATA_DIR = os.environ.get("TYPEAHEAD_DATA", os.path.join(os.path.dirname(__file__), "..", "data"))
DATASET_PATH = os.path.join(DATA_DIR, "queries.csv")
WAL_PATH = os.path.join(DATA_DIR, "batch.wal")
CACHE_NODES = ["cache-node-1", "cache-node-2", "cache-node-3", "cache-node-4"]
CACHE_TTL = 30.0
SUGGEST_LIMIT = 10

store = QueryStore(k=SUGGEST_LIMIT)
cache = DistributedCache(CACHE_NODES, ttl_seconds=CACHE_TTL)
batch = BatchWriter(store, batch_size=100, flush_interval=1.0, wal_path=WAL_PATH)

_suggest_latencies: list = []

app = FastAPI(title="Search Typeahead System", version="1.0")


@app.on_event("startup")
def _startup():
    if os.path.exists(DATASET_PATH):
        n = load_dataset(DATASET_PATH, store)
        print(f"[startup] loaded {n} queries from {DATASET_PATH}")
    else:
        print(f"[startup] dataset not found at {DATASET_PATH}; run scripts/generate_dataset.py")
    batch.start()


@app.on_event("shutdown")
def _shutdown():
    batch.stop()


class SearchBody(BaseModel):
    query: str


@app.get("/suggest")
def suggest(q: Optional[str] = Query(default="")):
    t0 = time.perf_counter()
    prefix = (q or "").lower().strip()
    if prefix == "":
        return {"prefix": prefix, "suggestions": [], "source": "empty"}

    cache_key = f"suggest:{prefix}"
    cached, debug = cache.get(cache_key)
    if cached is not None:
        _record_latency((time.perf_counter() - t0) * 1000)
        return {"prefix": prefix, "suggestions": cached, "source": "cache",
                "cache_node": debug["node"]}

    suggestions = store.suggest(prefix)
    cache.set(cache_key, suggestions)
    _record_latency((time.perf_counter() - t0) * 1000)
    return {"prefix": prefix, "suggestions": suggestions, "source": "store",
            "cache_node": debug["node"]}


@app.post("/search")
def search(body: SearchBody):
    query = body.query.lower().strip()
    if query:
        batch.submit(query, recent_bump=1.0)
        # invalidate every prefix of this query so suggestions pick up the new count
        for i in range(1, len(query) + 1):
            cache.invalidate(f"suggest:{query[:i]}")
    return {"message": "Searched"}


@app.get("/cache/debug")
def cache_debug(prefix: str = Query(...)):
    prefix = prefix.lower().strip()
    key = f"suggest:{prefix}"
    owner = cache.ring.get_node(key)
    present = cache.nodes[owner].get(key) is not None
    return {
        "prefix": prefix,
        "cache_key": key,
        "owner_node": owner,
        "status": "HIT" if present else "MISS",
        "ring_nodes": cache.ring.nodes(),
    }


@app.get("/trending")
def trending(limit: int = 10):
    return {"trending": store.trending(limit=limit)}


@app.get("/stats")
def stats():
    lat = sorted(_suggest_latencies)
    p95 = lat[int(len(lat) * 0.95)] if lat else 0.0
    avg = sum(lat) / len(lat) if lat else 0.0
    return {
        "queries_indexed": store.num_queries(),
        "suggest_latency_ms": {"avg": round(avg, 3), "p95": round(p95, 3), "samples": len(lat)},
        "cache": cache.stats(),
        "batch": batch.stats(),
        "store_write_ops": store.write_ops,
    }


@app.get("/cache/distribution")
def cache_distribution():
    import string
    keys = [f"suggest:{a+b}" for a in string.ascii_lowercase for b in string.ascii_lowercase]
    return {"sample_size": len(keys), "distribution": cache.ring.distribution(keys)}


def _record_latency(ms: float) -> None:
    _suggest_latencies.append(ms)
    if len(_suggest_latencies) > 5000:
        del _suggest_latencies[:1000]


_static_dir = os.path.join(os.path.dirname(__file__), "..", "static")


@app.get("/")
def index():
    return FileResponse(os.path.join(_static_dir, "index.html"))


app.mount("/static", StaticFiles(directory=_static_dir), name="static")
