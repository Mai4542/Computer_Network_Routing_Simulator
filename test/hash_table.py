from backend.ds.hash_table import HashTable
from test.bench import Bench

def test_function (values):
    hash_table = HashTable()
    for value in values:
        hash_table.put(value,value)

    for value in values:
        hash_table.get(value)

def hash_table_test():
    bench =Bench(2000)
    bench.bench(test_function,iterations=5)
    print(bench.get_result())
    print(bench._result_list)

hash_table_test()