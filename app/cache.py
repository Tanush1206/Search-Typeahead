import time
from typing import Any, Dict, Optional, Tuple, List

from .consistent_hash import ConsistentHashRing


class CacheNode:
    def __init__(self, name: str):
        self.name = name
        self._store: Dict[str, Tuple[Any, float]] = {}
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Optional[Any]:
        entry = self._store.get(key)
        if entry is None:
            self.misses += 1
            return None
        value, expires_at = entry
        if expires_at and time.time() > expires_at:
            del self._store[key]
            self.misses += 1
            return None
        self.hits += 1
        return value

    def set(self, key: str, value: Any, ttl: float) -> None:
        self._store[key] = (value, time.time() + ttl if ttl else 0)

    def delete(self, key: str) -> bool:
        return self._store.pop(key, None) is not None

    def size(self) -> int:
        return len(self._store)


class DistributedCache:
    def __init__(self, node_names: List[str], ttl_seconds: float = 30.0,
                 virtual_nodes: int = 150):
        self.ttl = ttl_seconds
        self.ring = ConsistentHashRing(node_names, virtual_nodes=virtual_nodes)
        self.nodes: Dict[str, CacheNode] = {n: CacheNode(n) for n in node_names}
        self.routing_log: List[dict] = []

    def _owner(self, key: str) -> CacheNode:
        return self.nodes[self.ring.get_node(key)]

    def get(self, key: str) -> Tuple[Optional[Any], dict]:
        node = self._owner(key)
        value = node.get(key)
        debug = {"key": key, "node": node.name, "result": "HIT" if value is not None else "MISS"}
        self._log(debug)
        return value, debug

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> str:
        node = self._owner(key)
        node.set(key, value, ttl if ttl is not None else self.ttl)
        return node.name

    def invalidate(self, key: str) -> dict:
        node = self._owner(key)
        return {"key": key, "node": node.name, "invalidated": node.delete(key)}

    def add_node(self, name: str) -> None:
        if name not in self.nodes:
            self.nodes[name] = CacheNode(name)
            self.ring.add_node(name)

    def remove_node(self, name: str) -> None:
        if name in self.nodes:
            self.ring.remove_node(name)
            del self.nodes[name]

    def _log(self, entry: dict) -> None:
        self.routing_log.append({**entry, "t": round(time.time(), 3)})
        if len(self.routing_log) > 500:
            self.routing_log = self.routing_log[-500:]

    def stats(self) -> dict:
        per_node = {n.name: {"hits": n.hits, "misses": n.misses, "size": n.size()}
                    for n in self.nodes.values()}
        total_hits = sum(n.hits for n in self.nodes.values())
        total_misses = sum(n.misses for n in self.nodes.values())
        total = total_hits + total_misses
        return {
            "per_node": per_node,
            "total_hits": total_hits,
            "total_misses": total_misses,
            "hit_rate": round(total_hits / total, 4) if total else 0.0,
        }
