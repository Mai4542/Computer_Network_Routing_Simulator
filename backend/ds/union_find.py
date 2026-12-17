from backend.ds.hash_table import HashTable


class UnionFind:

    def __init__(self, source):
        keys = list(range(source)) if isinstance(source, int) else source
        capacity = len(keys)
        if capacity <= 0:
            raise ValueError("capacity must be positive")

        self.map = HashTable(capacity)
        self.id = list(range(capacity))
        self.group_size = [1] * capacity
        self.count = capacity

        for i, key in enumerate(keys):
            self.map.put(key, i)

    def _index(self, key):
        index = self.map.get(key)
        if index is None:
            raise KeyError(f"Unknown key: {key}")
        return index

    def find(self, key):
        start = self._index(key)
        root = start
        while root != self.id[root]:
            root = self.id[root]

        node = start
        while node != root:
            next_node = self.id[node]
            self.id[node] = root
            node = next_node
        return root

    def connected(self, key1, key2):
        return self.find(key1) == self.find(key2)

    def component_size(self, key):
        return self.group_size[self.find(key)]

    def union(self, key1, key2):
        root1 = self.find(key1)
        root2 = self.find(key2)
        if root1 == root2:
            return

        if self.group_size[root1] < self.group_size[root2]:
            self.id[root1] = root2
            self.group_size[root2] += self.group_size[root1]
        else:
            self.id[root2] = root1
            self.group_size[root1] += self.group_size[root2]
        self.count -= 1