from backend.ds.hash_table import HashTable
from backend.graph.directed_graph import DirectedWeightedGraph
from backend.graph.undirected_graph import UndirectedWeightedGraph
from backend.service.errors import UnknownDeviceError


class NetworkState:

    def __init__(self, devices, links):
        self.devices = devices
        self.links = links
        self.ids = HashTable()
        self.names = []

        for i, device in enumerate(devices):
            self.ids.put(device.name, i)
            self.names.append(device.name)

        n = len(devices)
        self.directed = DirectedWeightedGraph(n)
        self.undirected = UndirectedWeightedGraph(n)

        for link in links:
            u = self.to_id(link.source)
            v = self.to_id(link.destination)
            self.directed.add_edge(u, v, link.cost)
            if not link.directed:
                self.directed.add_edge(v, u, link.cost)
            self.undirected.add_edge(u, v, link.cost)

    def to_id(self, name):
        key = str(name).strip().upper()
        index = self.ids.get(key)
        if index is None:
            raise UnknownDeviceError(f"Unknown device: {name}")
        return index

    def to_name(self, index):
        if 0 <= index < len(self.names):
            return self.names[index]
        raise IndexError(f"Vertex out of bounds: {index}")

    def path_to_names(self, path):
        return [self.to_name(i) for i in path]

    def devices_info(self):
        return [[d.name, d.device_type] for d in self.devices]

    def links_info(self):
        return [[l.source, l.destination, l.cost, l.directed] for l in self.links]

    def next_hop(self, parent, source, destination):
        node = destination
        while parent[node] != source:
            node = parent[node]
        return node