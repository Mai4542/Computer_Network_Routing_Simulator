from backend.ds.queue import Queue

def bfs_fewest_hops(graph,source,destination):
    num_vertices = graph.V()
    if not (0 <= source < num_vertices and 0 <= destination < num_vertices):
        raise IndexError("Vertex out of bounds")

    parent = [-1] * num_vertices
    hops = [-1] * num_vertices

    hops[source] = 0

    queue = Queue()
    queue.enqueue(source)

    while not queue.is_empty() :
        u = queue.dequeue()
        if u == destination :
            break

        for adj in graph.adj(u):
            v = adj[0]
            if hops[v] == -1 :
                parent[v] = u 
                hops[v] = hops[u] + 1
                queue.enqueue(v)

    if hops[destination] == -1 :
        return [],-1

    path_len = hops[destination] + 1
    path = [-1] * path_len
    last_index = path_len - 1 
    current = destination 

    while current != -1:
        path[last_index] = current
        last_index -= 1
        current = parent[current]

    return path, hops[destination]