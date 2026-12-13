from backend.ds.stack import Stack
from bench import Bench

def test_function(values):
    stack = Stack()
    for value in values:
        stack.push(value)

def stack_test ():
    bench = Bench(1_000_000)
    bench.bench(test_function)
    print(bench.get_result())
