# Viva Cheat Sheet — Search Typeahead

Quick answers to the questions you're most likely to get. Read the code once
alongside this; the goal is to explain *your* design, not recite.

---

## 30-second overview (have this ready)

"When you type a prefix, `/suggest` returns the top 10 matching queries ranked by
popularity plus recency. It checks a distributed cache first and only falls back
to the primary store on a miss. When you submit a search, `/search` returns a
dummy response and the count update is buffered and written in batches, not
synchronously. The cache is split across 4 logical nodes with consistent hashing,
and trending uses a time-decaying recent-activity score."

Pieces: trie store (`store.py`), distributed cache (`cache.py`), consistent hash
ring (`consistent_hash.py`), batch writer (`batch_writer.py`), FastAPI glue
(`main.py`).

---

## 1. Data store / trie (`store.py`)

**Why a trie?** Prefix search is the core operation. A trie walks to the prefix
node in O(length of prefix), independent of dataset size, then collects the words
in that subtree. A flat list would be O(n) per query; a SQL `LIKE 'pre%'` scans.

**What's stored?** Three things: `counts` (query → all-time count, the source of
truth), `recent` (query → recent-activity score), and the trie for prefix lookup.

**How does suggest work?** Walk to the prefix node, collect all complete words
beneath it, score each, and take the top 10 with a heap (`heapq.nlargest`).

**Why a heap instead of full sort?** `nlargest(k, ...)` is O(m log k) for m
candidates and k=10, cheaper than sorting all m.

**Tie-breaking?** Equal scores break by shorter query first (`-len(x[1])` in the
key) so "iphone" beats "iphone case" at equal score.

**Honest limitation if pushed:** each `TrieNode` has a `top_k` field meant for
caching per-node results, but I compute top-K per request instead. At this scale
it's fine; at very high QPS I'd maintain it incrementally on writes.

---

## 2. Ranking & trending / recency (`store.py`)

**The formula:**
```
score = count + RECENCY_WEIGHT * recent_decayed
recent_decayed = r0 * exp(-ln2 * dt / half_life)
```
`RECENCY_WEIGHT = 50000`, `half_life = 600s`.

**Why this shape?** `count` carries long-term popularity (the basic ranking);
the second term is a recency boost that fades. Adding them means a query can ride
a recent spike to the top, then sink back as the boost decays.

**Why exponential decay (and what's the half-life)?** Half-life is the time for
the recent score to halve. Exponential decay is memoryless and needs one
parameter; after one half-life the boost is 50%, after ~5 it's ~3%. A sliding
window would need to store timestamps per query — more memory.

**How is "recent" updated?** On each search, `add_query(..., recent_bump=1)`
first decays the existing recent score to *now*, then adds the bump, and records
the timestamp. So decay is applied lazily at read and at update — no background
job needed.

**The key point graders look for — avoiding permanent over-ranking:** because the
boost decays, a query that was hot for an hour doesn't stay #1 forever. Demo:
`recency_demo.py` shows a spike at score ~2,000,045 when fresh, decaying to
~7,858 after ~8 half-lives, at which point the historically popular query is #1
again.

**Trending endpoint** just ranks queries by their current decayed `recent` value.

**Why RECENCY_WEIGHT = 50000?** It sets how much one unit of recent activity is
worth against raw count; tuned so a burst can outrank a popular-but-stale query.
It's a knob — say that openly, don't pretend it's derived.

---

## 3. Distributed cache (`cache.py`)

**What's cached?** Suggestion results per prefix, under key `suggest:<prefix>`.

**Cache-first flow:** `/suggest` asks the cache; on HIT return immediately, on
MISS compute from the store and populate the cache. This is read-through caching.

**TTL / expiry:** each entry stores an expiry time; `get` lazily evicts if
expired (default 30s). Stops stale suggestions living forever.

**Invalidation:** a `/search` for query *q* invalidates the cache for every
prefix of *q* (`suggest:q[:1]`, `suggest:q[:2]`, ...), so the next suggest
recomputes with the new count.

**Why per-node hits/misses?** Each `CacheNode` tracks its own counters; `/stats`
aggregates them for the hit-rate metric.

**Is it really distributed?** It's 4 in-process logical nodes, each an
independent dict — modelling 4 cache servers. The routing, TTL, and invalidation
are real; only the network boundary is simulated. Be upfront about this.

---

## 4. Consistent hashing (`consistent_hash.py`)

**Problem it solves:** with `hash(key) % N`, changing N (add/remove a cache node)
remaps almost every key → whole cache invalidated. Consistent hashing remaps only
~K/N keys.

**How the ring works:** nodes and keys are hashed onto a circular 32-bit space.
A key is owned by the first node found going clockwise from the key's hash.
In code: `bisect_right` finds the insertion point in the sorted ring positions;
if it runs off the end we wrap to index 0.

**Why `bisect`?** The ring positions are kept sorted, so lookup is O(log V) binary
search instead of scanning.

**Virtual nodes — what and why?** Each physical node is placed at 150 points on
the ring (`node#0`, `node#1`, ...). With few points the ring splits into uneven
arcs and load is lopsided; many points smooth the distribution. Trade-off: more
memory for ring entries.

**Proof it's balanced:** `/cache/distribution` hashes 676 sample prefixes; they
land 145–213 per node across 4 nodes (spread ≈ 0.40).

**What happens when a node is removed?** Only the keys in that node's arcs move to
the next clockwise node; everything else keeps its owner.

**Why MD5?** Just need a fast, well-distributed hash; not for security. First 32
bits of the digest is plenty for the ring.

---

## 5. Batch writes (`batch_writer.py`)

**Why batch?** Writing to the store on every search is wasteful and a write
bottleneck. Buffer instead, aggregate repeats, flush in groups.

**Aggregation:** the buffer is `query → pending count`. 100 searches for "iphone"
become one `+100` write, not 100 writes.

**Flush triggers (two):** size — buffer reaches 100 distinct queries; time — a
background thread flushes every 1s. Whichever fires first.

**The number:** 1000 submissions → 6 store writes = 99.4% reduction (because the
1000 hit a small set of distinct queries).

**Crash safety (they will ask):** buffered submissions live in memory, so a crash
between flushes would lose them. I append each submission to a WAL file first; on
restart `_recover_wal` replays it and flushes. So worst case we lose only what
wasn't yet in the WAL.

**The trade-off to state out loud:** smaller batch size / shorter interval = less
data at risk on a crash, but less write reduction. It's a durability-vs-throughput
(and freshness) dial.

**Threading:** a lock guards the buffer; the flusher runs on a daemon thread so it
doesn't block requests or stop the process from exiting.

---

## 6. API & app (`main.py`)

- `GET /suggest?q=` — cache-first suggestions; returns `source` (cache/store) and
  `cache_node`.
- `POST /search` — returns `{"message":"Searched"}`, buffers the update,
  invalidates prefix caches.
- `GET /cache/debug?prefix=` — which node owns the prefix and HIT/MISS.
- `GET /trending`, `GET /stats`, `GET /cache/distribution` — metrics/diagnostics.

**Edge cases handled in suggest:** empty/missing `q` → empty list with
`source: empty`; mixed case → lower-cased; prefix with no matches → empty list.

**Latency measurement:** each suggest records its elapsed ms; `/stats` reports avg
and p95 (p95 = value at the 95th-percentile index of the sorted samples).

---

## Likely "gotcha" questions

- **"Why is suggest fast but the first call slow?"** First call is a cache MISS →
  computed from the store (~17ms); subsequent calls are cache HITs (~1ms).

- **"Show me where a search affects suggestions."** `/search` → `batch.submit`
  buffers it; on flush `store.add_query` bumps count and recent; the prefix caches
  were invalidated so the next suggest recomputes.

- **"What if two searches hit the same query at once?"** The buffer is lock-guarded
  and aggregates by query, so concurrent submits just increment the pending count.

- **"Why 4 cache nodes?"** Arbitrary demo choice; consistent hashing means I can
  add/remove nodes (`add_node`/`remove_node`) with minimal remapping.

- **"Where would this break at scale?"** In-memory store (no persistence beyond the
  CSV + WAL), per-request top-K, single process. Named in README limitations.

- **"Is the dataset real?"** Synthetic, 120k queries with a Zipf-like count
  distribution generated by `scripts/generate_dataset.py`; chosen so many queries
  share prefixes.

---

## Things to say honestly (don't oversell)

- The cache and store are in-process models of distributed components — interfaces
  map to Redis/a real DB, but it's one process.
- `RECENCY_WEIGHT` and `half_life` are tuned constants, not derived.
- Top-K is recomputed per request, not incrementally maintained.

Owning these makes the rest of your answers more credible.
