from hash_table import HashTable

class UnionFind:

    def __init__(self, source):
        if isinstance(source, int):
            capacity = source
            keys = []
        else:
            keys = source
            capacity = len(keys)

        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.count = 0
        self.map = HashTable(capacity)
        self.id = list(range(capacity))
        self.group_size = [1] * capacity

        for key in keys:
            self.find(key)

    def find(self, key):
        input = self.map.get(key)
        root = input
        while root != self.id[root]:
            root = self.id[root]

        while input != root:
            next = self.id[input]
            self.id[input] = root
            input = next

        return root

    def connected(self, key1, key2):
        return self.find(self.map.get(key1)) == self.find(self.map.get(key2))

    def component_size(self, key):
        return self.group_size[self.map.get(key)]

    def union(self, key1, key2):
        value1 = self.map.get(key1)
        value2 = self.map.get(key2)
        root1 = value1
        root2 = value2\

        if root1 == root2:
            return

        if self.group_size[root1] < self.group_size[root2]:
            self.group_size[root2] += self.group_size[root1]
            self.id[root1] = root2
        else:
            self.group_size[root1] += self.group_size[root2]
            self.id[root2] = root1