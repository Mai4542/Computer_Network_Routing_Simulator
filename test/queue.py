from backend.ds.queue import Queue
from bench import Bench

def test_function (values):
    queue = Queue()
    for value in values:
        queue.enqueue(value)

def queue_test():
    bench =Bench(1_000_000)
    bench.bench(test_function)
    print(bench.get_result)
