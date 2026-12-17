from backend.graph.connected_components import connected_components
from backend.graph.kruskal import kruskal
from backend.graph.cycle_detection import has_cycle
from backend.graph.dijkstra import dijkstra
from backend.graph.directed_graph import DirectedWeightedGraph
from backend.graph.undirected_graph import UndirectedWeightedGraph
from backend.service.network_service import get_state


def partitions():
    state = get_state()
    return [state.path_to_names(c) for c in connected_components(state.undirected)]


def mst():
    state = get_state()
    n = state.undirected.V()
    components = connected_components(state.undirected)
    edges = []
    total = 0

    for comp in components:
        local = [-1] * n                      # global index -> index inside this component
        for i, v in enumerate(comp):
            local[v] = i

        sub = UndirectedWeightedGraph(len(comp))
        for u, v, w in state.undirected.edges():
            if local[u] != -1 and local[v] != -1:
                sub.add_edge(local[u], local[v], w)

        for u, v, w in kruskal(sub):
            edges.append([state.to_name(comp[u]), state.to_name(comp[v]), w])
            total += w

    return [edges, total, len(components)]


def find_loops():
    state = get_state()
    n = state.directed.V()

    next_hop = [[-1] * n for _ in range(n)]   # next_hop[router][destination]
    for s in range(n):
        dist, parent = dijkstra(state.directed, s)
        for d in range(n):
            if d != s and dist[d] != float("inf"):
                next_hop[s][d] = state.next_hop(parent, s, d)

    looping = []
    for d in range(n):
        forwarding = DirectedWeightedGraph(n)
        for r in range(n):
            if next_hop[r][d] != -1:
                forwarding.add_edge(r, next_hop[r][d], 1)
        if has_cycle(forwarding):
            looping.append(state.to_name(d))

    return [len(looping) > 0, looping]