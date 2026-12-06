class HashTable :
    def __init__(self,capacity=16):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self.size = 0
        self.buckets = [[] for _ in range(capacity)]

    def _hash(self,key):
        hashValue = 0
        for c in str(key):
            hashValue = (hashValue * 31 + ord(c)) % self.capacity
        return hashValue

    def resize(self):
        oldBuckets = self.buckets

        self.capacity *= 2
        self.buckets = [[] for _ in range(self.capacity)]

        for bucket in oldBuckets:
            for i in range(0, len(bucket), 2):
                index = self._hash(bucket[i])

                self.buckets[index].append(bucket[i])
                self.buckets[index].append(bucket[i + 1])

    def put(self, key, value):

        index = self._hash(key)

        for i in range(0, len(self.buckets[index]), 2):
            if self.buckets[index][i] == key:
                self.buckets[index][i + 1] = value
                return

        if (self.size + 1) * 4 >= self.capacity * 3:
            self.resize()
            index = self._hash(key)

        self.buckets[index].append(key)
        self.buckets[index].append(value)
        self.size += 1

    def get(self, key):
        index = self._hash(key)

        for i in range(0, len(self.buckets[index]), 2):
            if self.buckets[index][i] == key:
                return self.buckets[index][i + 1]

        return None

    def remove(self, key):

        index = self._hash(key)

        for i in range(0, len(self.buckets[index]), 2):
            if self.buckets[index][i] == key:
                del self.buckets[index][i:i + 2]
                self.size -= 1
                return
