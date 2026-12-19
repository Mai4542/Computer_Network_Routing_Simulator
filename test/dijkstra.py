import random
from backend.graph.directed_graph import DirectedWeightedGraph
from backend.graph.dijkstra import dijkstra
from test.bench import Bench

EDGES_PER_VERTEX = 5


def graph_generator(count, converter=None, min_value=None, max_value=None):
    graph = DirectedWeightedGraph(count)
    for u in range(count - 1):
        graph.add_edge(u, u + 1, random.randint(1, 100))

    for _ in range(count * (EDGES_PER_VERTEX - 1)):
        graph.add_edge(random.randrange(count), random.randrange(count), random.randint(1, 100))

    return graph


def test_function(graph):
    dijkstra(graph, 0)


def dijkstra_test():
    bench = Bench(2000, generator=graph_generator)
    bench.bench(test_function, iterations=5)
    print(bench.get_result())
    print(bench._result_list)


dijkstra_test()