from backend.sort.insertion_sort import insertion_sort
from bench import Bench

def test_function(values):
    insertion_sort(values)


def insertion_sort_test():
    bench = Bench(10000)
    bench.bench(test_function)
    print(bench.get_result())


insertion_sort_test()