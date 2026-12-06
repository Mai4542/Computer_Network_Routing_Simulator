class BinaryHeap:

    def __init__(self):
        self.array = []

    def is_empty(self):
        return len(self.array) == 0

    def get_size(self):
        return len(self.array)

    def peek(self):
        if self.is_empty():
            return None
        return self.array[0]

    def clear(self):
        self.array.clear()

    def add(self, element):
        if element is None:
            raise ValueError("None is not allowed")
        self.array.append(element)
        self._swin(len(self.array) - 1)

    def poll(self):
        if not self.array:
            return None
        target = self.array[0]
        last = self.array.pop()
        if self.array:
            self.array[0] = last
            self._sink(0)
        return target

    def contains(self, element):
        for i in range(len(self.array)):
            if element.compare(self.array[i]) == 0:
                return True
        return False

    def _swin(self, index):
        parent_index = (index - 1) // 2
        while index > 0 and self.array[index].compare(self.array[parent_index]) < 0:
            temp = self.array[index]
            self.array[index] = self.array[parent_index]
            self.array[parent_index] = temp

            index = parent_index
            parent_index = (index - 1) // 2

    def _sink(self, index):
        while True:
            left = 2 * index + 1
            right = 2 * index + 2
            smallest = left

            if right < len(self.array) and self.array[right].compare(self.array[left]) <= 0:
                smallest = right

            if left >= len(self.array) or self.array[index].compare(self.array[smallest]) <= 0:
                break

            temp = self.array[index]
            self.array[index] = self.array[smallest]
            self.array[smallest] = temp
            index = smallest