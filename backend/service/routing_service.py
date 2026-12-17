from backend.graph.bfs import bfs_fewest_hops
from backend.graph.dijkstra import dijkstra
from backend.service.network_service import get_state
from backend.service.errors import InvalidInputError


def fewest_hops(src, dst):
    state = get_state()
    u = state.to_id(src)
    v = state.to_id(dst)

    path, hops = bfs_fewest_hops(state.directed, u, v)
    if hops == -1:
        return [[], None]
    return [state.path_to_names(path), hops]


def routing_table(router):
    state = get_state()
    source = state.to_id(router)
    if state.devices[source].device_type != "ROUTER":
        raise InvalidInputError(f"{router} is not a router")

    dist, parent = dijkstra(state.directed, source)

    rows = []
    for d in range(state.directed.V()):
        if d == source:
            continue
        if dist[d] == float("inf"):
            rows.append([state.to_name(d), None, None])
            continue

        rows.append([state.to_name(d),
                     state.to_name(state.next_hop(parent, source, d)),
                     dist[d]])

    return [state.to_name(source), rows]