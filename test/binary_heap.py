from backend.ds.binary_heap import BinaryHeap
from test.bench import Bench


class Item:
    def __init__(self, value):
        self.value = value

    def compare(self, other):
        return (self.value > other.value) - (self.value < other.value)


def test_function(values):
    heap = BinaryHeap()
    for value in values:
        heap.add(value)

    while not heap.is_empty():
        heap.poll()


def binary_heap_test():
    bench = Bench(2000)
    bench.bench(test_function, iterations=5, converter=Item)
    print(bench.get_result())
    print(bench._result_list)


binary_heap_test()