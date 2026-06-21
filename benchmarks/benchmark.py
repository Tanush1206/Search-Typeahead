import time
import random
import statistics
import urllib.request
import json
import string

BASE = "http://127.0.0.1:8000"


def _get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())


def _post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * p))]


def bench_latency_cold_vs_warm():
    print("## Benchmark 1: Suggest latency (cold store vs warm cache)\n")
    prefixes = ["ip", "iph", "ja", "jav", "be", "best", "py", "sys", "mac", "and"]
    cold, warm = [], []
    for p in prefixes:
        t0 = time.perf_counter()
        r = _get(f"/suggest?q={p}")
        dt = (time.perf_counter() - t0) * 1000
        (cold if r["source"] == "store" else warm).append(dt)
    for _ in range(2000):
        p = random.choice(prefixes)
        t0 = time.perf_counter()
        _get(f"/suggest?q={p}")
        warm.append((time.perf_counter() - t0) * 1000)
    print(f"  cold (store) : n={len(cold):4d}  avg={statistics.mean(cold):.3f}ms  p95={percentile(cold,0.95):.3f}ms")
    print(f"  warm (cache) : n={len(warm):4d}  avg={statistics.mean(warm):.3f}ms  p95={percentile(warm,0.95):.3f}ms")
    print(f"  => cache ~{statistics.mean(cold)/max(0.001,statistics.mean(warm)):.1f}x faster on average\n")


def bench_cache_hit_rate():
    print("## Benchmark 2: Cache hit rate under skewed prefix workload\n")
    hot = ["ip", "iph", "ja", "be", "py", "sys", "mac"]
    cold = [a + b for a in string.ascii_lowercase for b in string.ascii_lowercase]
    workload = [random.choice(hot) if random.random() < 0.8 else random.choice(cold)
                for _ in range(3000)]
    for p in workload:
        _get(f"/suggest?q={p}")
    c = _get("/stats")["cache"]
    print(f"  requests issued : {len(workload)}")
    print(f"  cache hit rate  : {c['hit_rate']*100:.1f}%  (hits={c['total_hits']}, misses={c['total_misses']})")
    for node, s in c["per_node"].items():
        print(f"     {node}: hits={s['hits']} misses={s['misses']} keys={s['size']}")
    print()


def bench_write_reduction():
    print("## Benchmark 3: Batch write reduction\n")
    before = _get("/stats")["batch"]
    queries = ["iphone 16", "taylor swift tickets", "world cup", "iphone 16", "world cup"]
    for _ in range(1000):
        _post("/search", {"query": random.choice(queries)})
    time.sleep(1.5)
    after = _get("/stats")["batch"]
    subs = after["total_submissions"] - before["total_submissions"]
    writes = after["total_store_writes"] - before["total_store_writes"]
    print(f"  submissions sent    : {subs}")
    print(f"  actual store writes : {writes}")
    print(f"  write reduction     : {(1 - writes/max(1,subs))*100:.1f}%\n")


def bench_consistent_hashing():
    print("## Benchmark 4: Consistent hashing distribution\n")
    d = _get("/cache/distribution")
    vals = list(d["distribution"].values())
    for node, n in d["distribution"].items():
        print(f"     {node}: {n:4d} {'#' * (n // 5)}")
    spread = (max(vals) - min(vals)) / (sum(vals) / len(vals)) if vals else 0
    print(f"  load spread (max-min)/avg = {spread:.2f}\n")


if __name__ == "__main__":
    print("=" * 60)
    print("  SEARCH TYPEAHEAD - PERFORMANCE REPORT")
    print("=" * 60 + "\n")
    bench_latency_cold_vs_warm()
    bench_cache_hit_rate()
    bench_write_reduction()
    bench_consistent_hashing()
    print("Done.")
