from backend.ds.binary_heap import BinaryHeap
from backend.ds.union_find import UnionFind


class WeightedEdge:

    def __init__(self, u, v, weight):
        self.u = u
        self.v = v
        self.weight = weight

    def compare(self, other):
        return (self.weight > other.weight) - (self.weight < other.weight)

def kruskal(graph):

    num_vertices = graph.V()

    if num_vertices == 0:
        return []

    priority_queue = BinaryHeap()

    for u, v, weight in graph.edges():
        priority_queue.add(WeightedEdge(u, v, weight))

    union_find = UnionFind(num_vertices)

    mst = []

    while not priority_queue.is_empty() and len(mst) < num_vertices - 1:

        edge = priority_queue.poll()

        if not union_find.connected(edge.u, edge.v):
            mst.append([edge.u, edge.v, edge.weight])
            union_find.union(edge.u, edge.v)

    if len(mst) != num_vertices - 1:
        raise ValueError("Graph is disconnected")

    return mst