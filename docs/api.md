# API Reference

Base URL: `http://127.0.0.1:8000`

## GET /suggest
Fetch up to 10 prefix-matching suggestions, sorted by score (descending).

Query params: `q` — the prefix (string, may be empty).

Response:
```json
{
  "prefix": "iph",
  "suggestions": [
    {"query": "iphone", "count": 178085, "score": 178085.0},
    {"query": "iphone se", "count": 76482, "score": 76482.0}
  ],
  "source": "cache",          // "cache" | "store" | "empty"
  "cache_node": "cache-node-3"
}
```
Behavior: empty/missing prefix → empty list; mixed case is lower-cased; no-match
prefix → empty list. Cache-first; on a miss the store computes the result and the
cache is populated with a TTL.

## POST /search
Submit a search. Body:
```json
{ "query": "iphone 16 pro" }
```
Response:
```json
{ "message": "Searched" }
```
Side effects: the submission is buffered (aggregated, flushed in batches); the
cache entries for every prefix of the query are invalidated so suggestions
refresh with the new count.

## GET /cache/debug
Show cache routing for a prefix.

Query params: `prefix` (string, required).

Response:
```json
{
  "prefix": "iph",
  "cache_key": "suggest:iph",
  "owner_node": "cache-node-3",
  "status": "HIT",                 // or "MISS"
  "ring_nodes": ["cache-node-1","cache-node-2","cache-node-3","cache-node-4"]
}
```

## GET /trending?limit=n
Queries ranked by decayed recent activity.
```json
{ "trending": [ {"query":"taylor swift tickets","recent":59.86,"count":60} ] }
```

## GET /stats
Non-functional metrics.
```json
{
  "queries_indexed": 120000,
  "suggest_latency_ms": { "avg": 1.18, "p95": 1.38, "samples": 2000 },
  "cache": { "total_hits": 4613, "total_misses": 403, "hit_rate": 0.92, "per_node": {} },
  "batch": { "total_submissions": 1000, "total_store_writes": 6, "write_reduction_ratio": 0.994 }
}
```

## GET /cache/distribution
Diagnostic showing how a sample of prefixes distributes across cache nodes.
