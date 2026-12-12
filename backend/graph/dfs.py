from backend.graph.directed_graph import DirectedWeightedGraph
from backend.graph.undirected_graph import UndirectedWeightedGraph
def dfs(graph,source):
    visited = [False for _ in range(graph.V())]
    order = []

    def visit(u):
        visited[u]=True
        order.append(u)
        for v , weight in graph.adj(u):
            if not visited[v] == True:
                visit(v)
    visit(source)        
    return order
