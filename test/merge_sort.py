from backend.sort.merge_sort import merge_sort
from test.bench import Bench

def test_function (values):
    merge_sort(values)

def merge_sort_test():
    bench =Bench(2000)
    bench.bench(test_function,iterations=5)
    print(bench.get_result())
    print(bench._result_list)

merge_sort_test()