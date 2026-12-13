def dfs(graph,source):
    if not 0 <= source < graph.V():
        raise IndexError("Vertex out of bounds")
    visited = [False for _ in range(graph.V())]
    order = []

    def visit(u):
        visited[u]=True
        order.append(u)
        for v , weight in graph.adj(u):
            if not visited[v]:
                visit(v)
    visit(source)        
    return order
