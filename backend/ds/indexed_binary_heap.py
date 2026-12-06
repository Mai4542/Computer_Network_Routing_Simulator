from hash_table import HashTable

class IndexedBinaryHeap:

    def __init__(self):
        self.map = HashTable()
        self.reverse_map = []
        self.keys = []
        self.pos = []
        self.array = []

    def is_empty(self):
        return len(self.array) == 0

    def get_size(self):
        return len(self.array)

    def peek(self):
        if self.is_empty():
            return None
        return self.reverse_map[self.array[0]]

    def clear(self):
        self.map = HashTable()
        self.reverse_map.clear()
        self.keys.clear()
        self.pos.clear()
        self.array.clear()

    def add(self, key, priority):
        if key is None or priority is None:
            raise ValueError("None is not allowed")
        item = self.map.get(key)
        if item is None:
            item = len(self.reverse_map)
            self.map.put(key, item)
            self.reverse_map.append(key)
            self.keys.append(priority)
            self.pos.append(-1)
        elif self.pos[item] != -1:
            raise ValueError("key already in queue, use change_key")
        else:
            self.keys[item] = priority
        self.array.append(item)
        self.pos[item] = len(self.array) - 1
        self._swin(self.pos[item])

    def poll(self):
        if not self.array:
            return None
        top = self.array[0]
        last = self.array.pop()
        self.pos[top] = -1
        if self.array:
            self.array[0] = last
            self.pos[last] = 0
            self._sink(0)
        return self.reverse_map[top]

    def contains(self, key):
        item = self.map.get(key)
        return item is not None and self.pos[item] != -1

    def change_key(self, key, priority):
        item = self.map.get(key)
        if item is None or self.pos[item] == -1:
            return False
        self.keys[item] = priority
        self._swin(self.pos[item])
        self._sink(self.pos[item])
        return True

    def _swin(self, index):
        parent_index = (index - 1) // 2
        while index > 0 and self.keys[self.array[index]].compare(self.keys[self.array[parent_index]]) < 0:
            temp = self.array[index]
            self.array[index] = self.array[parent_index]
            self.array[parent_index] = temp
            self.pos[self.array[index]] = index
            self.pos[self.array[parent_index]] = parent_index

            index = parent_index
            parent_index = (index - 1) // 2

    def _sink(self, index):
        while True:
            left = 2 * index + 1
            right = 2 * index + 2
            smallest = left

            if right < len(self.array) and self.keys[self.array[right]].compare(self.keys[self.array[left]]) <= 0:
                smallest = right

            if left >= len(self.array) or self.keys[self.array[index]].compare(self.keys[self.array[smallest]]) <= 0:
                break

            temp = self.array[index]
            self.array[index] = self.array[smallest]
            self.array[smallest] = temp
            self.pos[self.array[index]] = index
            self.pos[self.array[smallest]] = smallest
            index = smallest