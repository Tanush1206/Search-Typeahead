import hashlib
import bisect
from typing import Dict, List, Optional


class ConsistentHashRing:
    def __init__(self, nodes: Optional[List[str]] = None, virtual_nodes: int = 150):
        self.virtual_nodes = virtual_nodes
        self._ring: Dict[int, str] = {}
        self._sorted_keys: List[int] = []
        self._nodes: set = set()
        for n in (nodes or []):
            self.add_node(n)

    @staticmethod
    def _hash(key: str) -> int:
        return int(hashlib.md5(key.encode()).hexdigest()[:8], 16)

    def add_node(self, node: str) -> None:
        if node in self._nodes:
            return
        self._nodes.add(node)
        for i in range(self.virtual_nodes):
            pos = self._hash(f"{node}#{i}")
            self._ring[pos] = node
            bisect.insort(self._sorted_keys, pos)

    def remove_node(self, node: str) -> None:
        if node not in self._nodes:
            return
        self._nodes.discard(node)
        for i in range(self.virtual_nodes):
            pos = self._hash(f"{node}#{i}")
            if pos in self._ring:
                del self._ring[pos]
                idx = bisect.bisect_left(self._sorted_keys, pos)
                if idx < len(self._sorted_keys) and self._sorted_keys[idx] == pos:
                    self._sorted_keys.pop(idx)

    def get_node(self, key: str) -> Optional[str]:
        if not self._ring:
            return None
        # first node clockwise from the key's hash (wrap around at the end)
        idx = bisect.bisect_right(self._sorted_keys, self._hash(key))
        if idx == len(self._sorted_keys):
            idx = 0
        return self._ring[self._sorted_keys[idx]]

    def nodes(self) -> List[str]:
        return sorted(self._nodes)

    def distribution(self, keys: List[str]) -> Dict[str, int]:
        counts = {n: 0 for n in self._nodes}
        for k in keys:
            owner = self.get_node(k)
            if owner is not None:
                counts[owner] += 1
        return counts
