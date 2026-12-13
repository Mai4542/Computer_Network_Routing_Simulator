
from backend.ds.indexed_binary_heap import IndexedBinaryHeap


def dijkstra(graph, source):
    if not (0 <= source < graph.V()):
        raise IndexError("Source vertex out of bounds")

    dist = [float('inf')] * graph.V()
    parent = [None] * graph.V()

    pq = IndexedBinaryHeap()

    dist[source] = 0
    pq.add(source, 0)

    while not pq.is_empty():
        u = pq.poll()

        for v, weight in graph.adj(u):
            if weight < 0:
                raise ValueError("Negative weights are not supported")

            new_distance = dist[u] + weight

            if new_distance < dist[v]:
                dist[v] = new_distance
                parent[v] = u

                if pq.contains(v):
                    pq.change_key(v, new_distance)
                else:
                    pq.add(v, new_distance)

    return [dist, parent]
