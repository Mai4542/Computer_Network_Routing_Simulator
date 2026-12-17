from backend.ds.queue import Queue

def packet_sim(packets, max_ttl):
    if max_ttl < 0:
        raise ValueError("max_ttl must be non-negative")

    queue = Queue()
    events = []
    delivered = []
    dropped = []

    for packet_id, path in packets:
        if path is None or len(path) == 0:
            dropped.append([packet_id, "no route", None])
        else:
            queue.enqueue([packet_id, path, 0])

    while not queue.is_empty():
        packet_id, path, hop_index = queue.dequeue()
        current_router = path[hop_index]
        events.append([hop_index, packet_id, current_router, hop_index])

        if hop_index == len(path) - 1:
            delivered.append([packet_id, hop_index])
        elif hop_index >= max_ttl:
            dropped.append([packet_id, "ttl expired", current_router])
        else:
            queue.enqueue([packet_id, path, hop_index + 1])

    return events, delivered, dropped
