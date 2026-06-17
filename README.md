# Search Typeahead System

A search-as-you-type service. As you type a prefix it returns up to 10 matching
queries ranked by popularity and recency; submitting a search returns a dummy
response and updates the query's popularity. Suggestions are served through a
distributed cache (consistent hashing) and writes are batched to reduce load on
the primary store.

Stack: Python + FastAPI backend, plain HTML/CSS/JS frontend. Runs locally.

## Architecture

- `app/store.py` — primary data store. A trie over query strings for prefix
  lookups, plus `query -> count` (all-time popularity) and `query -> recent`
  (decaying recent activity for trending).
- `app/cache.py` — cache split across 4 logical nodes, each a TTL key-value map.
- `app/consistent_hash.py` — hash ring (with virtual nodes) that maps a prefix
  key to a cache node.
- `app/batch_writer.py` — buffers search submissions, aggregates repeats, flushes
  on a size or time trigger, with a WAL for crash recovery.
- `app/main.py` — FastAPI endpoints.
- `static/index.html` — UI.

Suggest flow: prefix -> ring picks a cache node -> hit returns cached list, miss
computes from the store and fills the cache. Search flow: respond immediately,
buffer the count update, invalidate the affected prefix caches.

## Dataset

`data/queries.csv` holds 120,000 unique queries with skewed counts (a few very
popular, a long tail of rare ones). Regenerate with:

```
python scripts/generate_dataset.py --out data/queries.csv --n 120000
```

Format is `query,count` per line. The loader handles a header row or none.

## API

| Method & path | Behavior |
|---|---|
| `GET /suggest?q=<prefix>` | Up to 10 prefix matches sorted by score. Handles empty/missing/mixed-case/no-match. Returns `source` (cache or store) and `cache_node`. |
| `POST /search` | Body `{"query":"..."}`. Returns `{"message":"Searched"}`, buffers the count update, invalidates prefix caches. |
| `GET /cache/debug?prefix=<prefix>` | Owning cache node for the prefix and HIT/MISS. |
| `GET /trending?limit=n` | Queries by decaying recent activity. |
| `GET /stats` | Latency (avg, p95), cache hit rate, write reduction, indexed count. |
| `GET /cache/distribution` | How sample prefixes spread across nodes. |

```
curl "http://127.0.0.1:8000/suggest?q=iph"
curl -X POST "http://127.0.0.1:8000/search" -H "Content-Type: application/json" -d '{"query":"iphone 16 pro"}'
curl "http://127.0.0.1:8000/cache/debug?prefix=iph"
```

## Storage and caching

The trie gives O(prefix) lookups and avoids scanning the dataset. Suggestion
results are cached per prefix under `suggest:<prefix>` with a TTL (30s) so stale
entries expire; a `/search` also invalidates the caches for every prefix of the
submitted query. The cache is spread over 4 logical nodes; consistent hashing
(150 virtual nodes each) decides ownership, so adding/removing a node only remaps
about K/N keys instead of everything. Measured spread over 4 nodes for 676 sample
prefixes: 145-213 keys per node.

## Trending (recency-aware ranking)

Basic ranking sorts by all-time count. The enhanced ranking adds a recency term:

```
score = count + RECENCY_WEIGHT * recent          (RECENCY_WEIGHT = 50000)
recent decays: r(t) = r0 * exp(-ln2 * dt / half_life)   (half_life = 600s)
```

Each `/search` adds a bump to the query's recent score. Because the recency term
decays, a query that spiked briefly loses its boost over time and falls back to
its all-time standing, so short-lived spikes don't stay on top permanently.
`scripts/recency_demo.py` shows a spike scoring ~2,000,045 when fresh and decaying
to ~7,858 after ~8 half-lives, at which point the historically popular query is
first again. The same `/suggest` endpoint serves both rankings.

## Batch writes

Writing to the store on every search is wasteful, so submissions go into a buffer,
get aggregated by query (100 searches for "iphone" become one +100 write), and are
flushed when the buffer hits a size limit (100 distinct queries) or on a 1s timer.
A WAL records buffered submissions and is replayed on restart, so a crash between
flushes loses at most the un-flushed batch. Measured: 1000 submissions -> 6 store
writes (99.4% reduction). Trade-off: smaller batches reduce data at risk but lower
the write reduction.

## Performance

From `benchmarks/benchmark.py` (see `benchmarks/results.txt`; numbers vary by machine):

- Suggest latency: cache ~1.1ms avg / ~1.3ms p95 vs store ~17ms avg / ~61ms p95.
- Cache hit rate under a skewed (80% hot) workload of 3000 requests: ~92%.
- Write reduction from batching: 99.4% (1000 -> 6 writes).
- Consistent hashing: 676 keys spread 145-213 across 4 nodes.

## Limitations

Single process, in-memory store and cache (no real Redis/DB or networking) - the
distribution is modelled, not deployed. Top-K is computed per request rather than
maintained incrementally on the trie. No auth, rate limiting, or persistence beyond
the dataset CSV and the batch WAL. Trending uses one global half-life.

## Running

```
pip install fastapi uvicorn
python scripts/generate_dataset.py --out data/queries.csv --n 120000   # dataset already included
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# open http://127.0.0.1:8000/
```

Demos:

```
python scripts/recency_demo.py        # ranking + decay (no server needed)
python benchmarks/benchmark.py        # performance report (server must be running)
```

## Layout

```
app/    main.py, store.py, cache.py, consistent_hash.py, batch_writer.py, dataset.py
scripts/  generate_dataset.py, recency_demo.py
benchmarks/  benchmark.py, results.txt
static/  index.html
data/   queries.csv
docs/   api.md, screenshots
```
