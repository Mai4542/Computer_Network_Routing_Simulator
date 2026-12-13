from backend.graph.directed_graph import DirectedWeightedGraph

class UndirectedWeightedGraph(DirectedWeightedGraph):
    def add_edge(self, u, v, weight):
        if u == v :
            raise ValueError("Self loops are not allowed")
        
        super().add_edge(u, v, weight)
        super().add_edge(v, u, weight)
        self.num_edges -=1

    def edges(self):
        all_edges = super().edges()
        undirected_edges = []
        for u,v,weight in all_edges : 
            if u < v :
                undirected_edges.append([u,v,weight])
        return undirected_edges

