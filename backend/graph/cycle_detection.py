from backend.ds.stack import Stack

unvisited = 0 
in_path = 1
done = 2
def has_cycle(graph):
    num_vertices = graph.V()
    state = [unvisited] * num_vertices
    source = 0
    while source < num_vertices : 
        if state[source] != unvisited :
            source += 1
            continue
        stack = Stack()
        stack.push((source,False))
        while not stack.is_empty() :
            current , finished = stack.pop()
            if(finished == True) : 
                state[current] = done 
                continue

            if(state[current] != unvisited):
                continue

            state[current] = in_path
            stack.push((current,True))

            for adj in graph.adj(current) : 
                neighbor = adj[0]
                if state[neighbor] == in_path :
                    return True

                if state[neighbor] == unvisited :
                    stack.push((neighbor,False))

        source += 1
    return False


def is_reachable(graph, source, destination):
    num_vertices = graph.V()
    if not (0 <= source < num_vertices and 0 <= destination < num_vertices):
        raise IndexError("Vertex out of bounds")

    visited = [False] * num_vertices
    stack = Stack()
    visited[source] = True
    stack.push(source)

    while not stack.is_empty():
        current = stack.pop()
        if(current == destination) :
            return True

        for adj in graph.adj(current):
            neighbor = adj[0]

            if not visited[neighbor] : 
                visited[neighbor] = True
                stack.push(neighbor)

    return False
