class DirectedWeightedGraph:
    def __init__(self, num_vertices):
        self.num_vertices = num_vertices
        self.num_edges = 0
        self.adj_list = [[] for _ in range(num_vertices)]

    def add_edge(self, u, v, weight):
        if not (0 <= u < self.num_vertices and 0 <= v < self.num_vertices):
            raise IndexError("Vertex out of bounds")

        self.adj_list[u].append([v, weight])
        self.num_edges += 1

    def adj(self, u):
        if not (0 <= u < self.num_vertices):
            raise IndexError("Vertex out of bounds")
        return [[v, weight] for v, weight in self.adj_list[u]]

    def V(self):
        return self.num_vertices

    def E(self):
        return self.num_edges

    def edges(self):
        all_edges = []
        for u in range(self.num_vertices):
            for v, weight in self.adj_list[u]:
                all_edges.append([u, v, weight])

        return all_edges
