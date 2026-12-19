from backend.ds.indexed_binary_heap import IndexedBinaryHeap
from test.bench import Bench


def test_function(values):
    heap = IndexedBinaryHeap()
    for value in values:
        if not heap.contains(value):
            heap.add(value, value)

    for value in values:
        heap.contains(value)

    while not heap.is_empty():
        heap.poll()


def indexed_binary_heap_test():
    bench = Bench(2000)
    bench.bench(test_function, iterations=5)
    print(bench.get_result())
    print(bench._result_list)


indexed_binary_heap_test()