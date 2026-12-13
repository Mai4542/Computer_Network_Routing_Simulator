from backend.graph.dfs import dfs
from backend.graph.undirected_graph import UndirectedWeightedGraph
def connected_components(graph):
    visited = [False for _ in range (graph.V())]
    components = []
    for v in range(0,graph.V()):
        if not visited[v]:
            order = dfs(graph,v)
            for i in order:
                visited[i] = True
            components.append(order)
    return components

