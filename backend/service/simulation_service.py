from backend.graph.bfs import bfs_fewest_hops
from backend.graph.dijkstra import dijkstra
from backend.sim.packet_queue import packet_sim
from backend.service.network_service import get_state
from backend.service.errors import InvalidInputError


def simulate_packets(requests, max_ttl, mode="fewest"):
    state = get_state()

    if not isinstance(max_ttl, int) or max_ttl < 0:
        raise InvalidInputError("max_ttl must be a non-negative integer")
    if mode not in ("fewest", "cheapest"):
        raise InvalidInputError("mode must be 'fewest' or 'cheapest'")
    if len(requests) == 0:
        raise InvalidInputError("No packets to send")

    packets = []
    for packet_id, request in enumerate(requests):
        if len(request) != 2:
            raise InvalidInputError(f"Packet {packet_id}: expected [source, destination]")
        u = state.to_id(request[0])
        v = state.to_id(request[1])
        packets.append([packet_id, _find_path(state, u, v, mode)])

    events, delivered, dropped = packet_sim(packets, max_ttl)

    named_events = [[tick, pid, state.to_name(router), hop]
                    for tick, pid, router, hop in events]
    named_dropped = [[pid, reason, None if router is None else state.to_name(router)]
                     for pid, reason, router in dropped]

    return [named_events, delivered, named_dropped]


def _find_path(state, u, v, mode):
    if mode == "fewest":
        path, hops = bfs_fewest_hops(state.directed, u, v)
        return path

    dist, parent = dijkstra(state.directed, u)
    if dist[v] == float("inf"):
        return []
    path = []
    node = v
    while node is not None:
        path.append(node)
        node = parent[node]
    return path[::-1]