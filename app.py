"""NetSim // ELE331 - Computer Network Routing Simulator.

Run from repository root:
    py -m streamlit run app.py
"""
import glob
import importlib.util
import json
import math
import os
import random
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend.ds.hash_table import HashTable
from backend.ds.queue import Queue
from backend.ds.stack import Stack
from backend.graph.cycle_detection import has_cycle, is_reachable
from backend.graph.dijkstra import dijkstra
from backend.graph.directed_graph import DirectedWeightedGraph
from backend.service.errors import ServiceError
from backend.service.network_service import get_state, load_network
from backend.service.routing_service import fewest_hops, routing_table
from backend.service.simulation_service import simulate_packets
from backend.service.topology_service import find_loops, mst, partitions
from backend.sort.insertion_sort import insertion_sort
from backend.sort.merge_sort import merge_sort

st.set_page_config(
    page_title="NetSim // ELE331",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Full-viewport iframe with zero Streamlit chrome
st.markdown(
    """
    <style>
    html, body, .stApp, [data-testid="stAppViewContainer"], section.main {
      background: #05070a !important;
      margin: 0 !important;
      padding: 0 !important;
      overflow: hidden !important;
    }
    header[data-testid="stHeader"],
    [data-testid="stToolbar"],
    [data-testid="stDecoration"],
    [data-testid="stSidebar"],
    footer {
      display: none !important;
    }
    .block-container {
      padding: 0 !important;
      margin: 0 !important;
      max-width: 100vw !important;
    }
    iframe {
      position: fixed !important;
      inset: 0 !important;
      width: 100vw !important;
      height: 100vh !important;
      border: 0 !important;
      margin: 0 !important;
      padding: 0 !important;
      z-index: 999 !important;
      background: #05070a !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------
# Load test/bench.py safely without colliding with Python's stdlib `test`
# --------------------------------------------------------------------------
def _load_bench_class():
    bench_path = os.path.join(ROOT, "test", "bench.py")
    if os.path.isfile(bench_path):
        spec = importlib.util.spec_from_file_location("netsim_local_bench", bench_path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return getattr(mod, "Bench", None)
    return None


BENCH_CLS = _load_bench_class()

# Fallback sample topologies (used only if data/ is empty or as extra demos)
SAMPLE_MESH = """# demo_mesh.txt (built-in sample) - 8 devices, 11 links, 2 partitions, directed ring R3->R2->R4->R3
DEVICE R1 ROUTER
DEVICE R2 ROUTER
DEVICE R3 ROUTER
DEVICE R4 ROUTER
DEVICE R5 ROUTER
DEVICE R6 ROUTER
DEVICE SW1 SWITCH
DEVICE SW2 SWITCH
LINK R1 R2 2
LINK R1 R3 3
LINK R3 R2 4 DIRECTED
LINK R2 R4 5 DIRECTED
LINK R4 R3 6 DIRECTED
LINK R3 R5 4
LINK R4 R5 3
LINK R4 SW1 4
LINK R5 SW1 2
LINK R5 SW2 5
LINK SW1 SW2 1
"""

SAMPLE_SPLIT = """# split_net.txt (built-in sample) - two isolated partitions
DEVICE A1 ROUTER
DEVICE A2 ROUTER
DEVICE A3 ROUTER
DEVICE B1 ROUTER
DEVICE B2 SWITCH
LINK A1 A2 3
LINK A2 A3 4
LINK A1 A3 9
LINK B1 B2 2
"""

# --------------------------------------------------------------------------
# Backend helpers (serialized via threading lock because network_service
# holds module-level `_state`)
# --------------------------------------------------------------------------
_LOCK = threading.Lock()
_LOADED_KEY = None


def _ensure_loaded_unlocked(topo_key, text):
    global _LOADED_KEY
    if _LOADED_KEY == topo_key:
        return get_state()
    fd, tmp_path = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        load_network(tmp_path)
        _LOADED_KEY = topo_key
        return get_state()
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def _reconstruct_path(state, parent, src_idx, dst_idx, dist_val):
    if dist_val == float("inf"):
        return []
    path = []
    node = dst_idx
    guard = 0
    n = state.directed.V()
    while node is not None and guard <= n:
        path.append(node)
        if node == src_idx:
            break
        node = parent[node]
        guard += 1
    path.reverse()
    if not path or path[0] != src_idx:
        return []
    return state.path_to_names(path)


def _path_cost(state, path_names):
    if not path_names:
        return None
    if len(path_names) == 1:
        return 0
    total = 0.0
    for i in range(len(path_names) - 1):
        u = state.to_id(path_names[i])
        v = state.to_id(path_names[i + 1])
        weights = [w for nb, w in state.directed.adj(u) if nb == v]
        if not weights:
            return None
        total += min(weights)
    return int(total) if total.is_integer() else round(total, 4)


def _build_directed_only_graph(state):
    """Build a graph with ONLY directed links so bidirectional links don't
    create trivial 2-cycles when checking cycle_detection.has_cycle()."""
    n = state.directed.V()
    g = DirectedWeightedGraph(n)
    dir_edges = []
    for l in state.links:
        if l.directed:
            u = state.to_id(l.source)
            v = state.to_id(l.destination)
            g.add_edge(u, v, l.cost)
            dir_edges.append((u, v))
    return g, dir_edges


def _directed_cycle_overlay_edges(state):
    """Visual helper ONLY: find directed edges lying on a directed cycle
    (using Tarjan SCC) so the canvas can highlight them alongside the exact
    boolean returned by backend.graph.cycle_detection.has_cycle()."""
    dir_g, dir_edges = _build_directed_only_graph(state)
    n = dir_g.V()
    idx_counter = 0
    indices = [-1] * n
    low = [0] * n
    on_stack = [False] * n
    stack = []
    scc_id = [-1] * n
    scc_sizes = []

    def strongconnect(v):
        nonlocal idx_counter
        indices[v] = low[v] = idx_counter
        idx_counter += 1
        stack.append(v)
        on_stack[v] = True
        for w, _ in dir_g.adj(v):
            if indices[w] == -1:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif on_stack[w]:
                low[v] = min(low[v], indices[w])
        if low[v] == indices[v]:
            cid = len(scc_sizes)
            size = 0
            while True:
                w = stack.pop()
                on_stack[w] = False
                scc_id[w] = cid
                size += 1
                if w == v:
                    break
            scc_sizes.append(size)

    for v in range(n):
        if indices[v] == -1:
            strongconnect(v)

    cyclic_edges = []
    cyclic_nodes = set()
    for u, v in dir_edges:
        if scc_id[u] == scc_id[v] and scc_sizes[scc_id[u]] > 1:
            cyclic_edges.append([state.to_name(u), state.to_name(v)])
            cyclic_nodes.add(state.to_name(u))
            cyclic_nodes.add(state.to_name(v))
    return has_cycle(dir_g), sorted(cyclic_nodes), cyclic_edges


def _clean_cost(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isinf(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return round(v, 4) if isinstance(v, float) else v


def _compute_route_unlocked(state, src, dst, algo):
    t0 = time.perf_counter()
    u = state.to_id(src)
    v = state.to_id(dst)
    reachable = is_reachable(state.directed, u, v)

    if algo == "bfs":
        path_names, hops = fewest_hops(src, dst)
        cost = _path_cost(state, path_names) if hops is not None else None
        elapsed = (time.perf_counter() - t0) * 1000.0
        return {
            "algorithm": "bfs_fewest_hops",
            "source": state.to_name(u),
            "destination": state.to_name(v),
            "reachable": bool(reachable),
            "path": path_names,
            "total_cost": _clean_cost(cost),
            "hops": hops,
            "ms": round(elapsed, 4),
        }

    dist, parent = dijkstra(state.directed, u)
    path_names = _reconstruct_path(state, parent, u, v, dist[v])
    elapsed = (time.perf_counter() - t0) * 1000.0
    cost = None if dist[v] == float("inf") else dist[v]
    hops = (len(path_names) - 1) if path_names else None
    return {
        "algorithm": "dijkstra",
        "source": state.to_name(u),
        "destination": state.to_name(v),
        "reachable": bool(reachable),
        "path": path_names,
        "total_cost": _clean_cost(cost),
        "hops": hops,
        "ms": round(elapsed, 4),
    }


def _compute_sorted_routing_table_unlocked(state, router):
    t0 = time.perf_counter()
    rname, rows = routing_table(router)
    rows_copy = [list(r) for r in rows]
    # Sort routing table rows using project's own merge_sort (unreachable last)
    merge_sort(rows_copy, key=lambda r: (float("inf") if r[2] is None else r[2], r[0]))
    out_rows = [[r[0], r[1], _clean_cost(r[2])] for r in rows_copy]
    elapsed = (time.perf_counter() - t0) * 1000.0
    return {"router": rname, "sorted_by": "merge_sort", "rows": out_rows, "ms": round(elapsed, 4)}


def _serialize_topology(key, text, is_sample=False):
    global _LOADED_KEY
    with _LOCK:
        _LOADED_KEY = None  # force fresh parse through load_network
        state = _ensure_loaded_unlocked(key, text)

        devices = [{"name": name, "type": dtype} for name, dtype in state.devices_info()]
        links = [
            {
                "source": src,
                "target": dst,
                "cost": _clean_cost(cost),
                "directed": bool(directed),
            }
            for src, dst, cost, directed in state.links_info()
        ]

        # Routing tables for all ROUTER devices (sorted via merge_sort)
        tables = {}
        for d in devices:
            if d["type"] == "ROUTER":
                tables[d["name"]] = _compute_sorted_routing_table_unlocked(state, d["name"])

        # Topology services directly from backend.service.topology_service
        parts = partitions()
        mst_edges, mst_total, mst_comps = mst()
        fl_found, fl_nodes = find_loops()
        dir_has_cycle, dir_cycle_nodes, dir_cycle_edges = _directed_cycle_overlay_edges(state)

        # Precompute all-pairs routes for small topologies so UI feels instant even offline
        routes = {}
        if len(devices) <= 25:
            names = [d["name"] for d in devices]
            for s in names:
                for t in names:
                    for algo in ("dijkstra", "bfs"):
                        routes[f"{s}||{t}||{algo}"] = _compute_route_unlocked(state, s, t, algo)

        return {
            "label": key,
            "isSample": is_sample,
            "text": text,
            "devices": devices,
            "links": links,
            "tables": tables,
            "routes": routes,
            "topology": {
                "partitions": parts,
                "mst": {
                    "edges": [[u, v, _clean_cost(w)] for u, v, w in mst_edges],
                    "total": _clean_cost(mst_total),
                    "components": mst_comps,
                },
                "findLoops": {
                    "found": bool(fl_found),
                    "nodes": list(fl_nodes),
                },
                "directedCycle": {
                    "hasCycle": bool(dir_has_cycle),
                    "overlayNodes": dir_cycle_nodes,
                    "overlayEdges": dir_cycle_edges,
                },
            },
        }


# --------------------------------------------------------------------------
# Live Benchmarks using the project's own test/bench.py `Bench` class
# --------------------------------------------------------------------------
def _gen_bench_graph(count, converter=None, min_value=None, max_value=None):
    rng = random.Random(42 + count)
    g = DirectedWeightedGraph(count)
    for u in range(count):
        g.add_edge(u, (u + 1) % count, rng.randint(1, 20))
        for _ in range(2):
            v = rng.randrange(count)
            if v != u:
                g.add_edge(u, v, rng.randint(1, 20))
    return g


def _run_one_bench(key, label, theory_label, subtitle, color, start_count, iterations, fn, theory_fn, generator=None):
    sizes = [start_count * (2 ** i) for i in range(iterations)]
    if BENCH_CLS is not None:
        b = BENCH_CLS(start_count, generator=generator)
        b.bench(fn, iterations=iterations)
        times_sec = list(b._result_list)
        try:
            bench_mean = b.get_result()
        except ZeroDivisionError:
            bench_mean = None
    else:
        times_sec = []
        for n in sizes:
            data = generator(n) if generator else [random.randint(0, n) for _ in range(n)]
            t0 = time.perf_counter()
            fn(data)
            times_sec.append(time.perf_counter() - t0)
        bench_mean = None

    rows = []
    ratios = []
    theories = []
    for i, (n, sec) in enumerate(zip(sizes, times_sec)):
        ms = round(sec * 1000.0, 2)
        if i == 0:
            rows.append({"n": n, "ms": ms, "ratio": None, "theory": None})
        else:
            prev_sec = times_sec[i - 1]
            ratio = round(sec / prev_sec, 2) if prev_sec > 0 else None
            theory = round(theory_fn(sizes[i - 1], n), 2)
            rows.append({"n": n, "ms": ms, "ratio": ratio, "theory": theory})
            if ratio is not None:
                ratios.append(ratio)
            theories.append(theory)

    mean_ratio = round(bench_mean, 2) if bench_mean is not None else (
        round(sum(ratios) / len(ratios), 2) if ratios else None
    )
    theory_mean = round(sum(theories) / len(theories), 2) if theories else None

    return {
        "key": key,
        "label": label,
        "theoryLabel": theory_label,
        "subtitle": subtitle,
        "color": color,
        "sizes": sizes,
        "rows": rows,
        "meanRatio": mean_ratio,
        "theoryMean": theory_mean,
    }


def _run_all_benchmarks():
    def bench_merge_sort(values):
        merge_sort(values)

    def bench_hash_table(values):
        # Exact same workload as test/hash_table_2.py
        ht = HashTable()
        for value in values:
            ht.put(value, value)
        for value in values:
            ht.get(value)

    def bench_dijkstra(graph):
        dijkstra(graph, 0)

    def bench_insertion_sort(values):
        insertion_sort(values)

    def bench_queue(values):
        q = Queue()
        for value in values:
            q.enqueue(value)

    def bench_stack(values):
        s = Stack()
        for value in values:
            s.push(value)

    nlogn_ratio = lambda n0, n1: (n1 * math.log2(n1)) / (n0 * math.log2(n0))
    linear_ratio = lambda n0, n1: n1 / n0
    quad_ratio = lambda n0, n1: (n1 / n0) ** 2

    return {
        "source": "test/bench.py · Bench" if BENCH_CLS is not None else "time.perf_counter",
        "items": {
            "merge_sort": _run_one_bench(
                "merge_sort", "MergeSort", "O(N log N)",
                "Bench(2000) · 5 iters", "#22d3ee",
                2000, 5, bench_merge_sort, nlogn_ratio,
            ),
            "hash_table": _run_one_bench(
                "hash_table", "HashTable (put+get)", "O(N) total · O(1)/op",
                "Bench(2000) · 5 iters", "#f59e0b",
                2000, 5, bench_hash_table, linear_ratio,
            ),
            "dijkstra": _run_one_bench(
                "dijkstra", "Dijkstra", "O((V+E) log V)",
                "Bench(400) · E=3V · 5 iters", "#a78bfa",
                400, 5, bench_dijkstra, nlogn_ratio, generator=_gen_bench_graph,
            ),
            "insertion_sort": _run_one_bench(
                "insertion_sort", "InsertionSort", "O(N²)",
                "Bench(200) · 5 iters", "#f472b6",
                200, 5, bench_insertion_sort, quad_ratio,
            ),
            "queue": _run_one_bench(
                "queue", "Queue (enqueue)", "O(N) total · O(1)/op",
                "Bench(2000) · 5 iters", "#34d399",
                2000, 5, bench_queue, linear_ratio,
            ),
            "stack": _run_one_bench(
                "stack", "Stack (push)", "O(N) total · O(1)/op",
                "Bench(2000) · 5 iters", "#60a5fa",
                2000, 5, bench_stack, linear_ratio,
            ),
        },
    }


def _discover_topologies():
    """Load real data/*.txt files first; add samples only if needed / distinct."""
    raw_items = []
    data_dir = os.path.join(ROOT, "data")
    if os.path.isdir(data_dir):
        for fp in sorted(glob.glob(os.path.join(data_dir, "*.txt"))):
            bn = os.path.basename(fp)
            try:
                with open(fp, encoding="utf-8", errors="replace") as fh:
                    txt = fh.read()
                raw_items.append((bn, txt, False))
            except OSError:
                pass

    existing_names = {n for n, _, _ in raw_items}
    if not raw_items:
        raw_items.append(("demo_mesh.txt", SAMPLE_MESH, True))
        raw_items.append(("split_net.txt", SAMPLE_SPLIT, True))
    else:
        if "demo_mesh.txt" not in existing_names:
            raw_items.append(("demo_mesh.txt", SAMPLE_MESH, True))

    topos = {}
    errors = {}
    for name, txt, is_sample in raw_items:
        try:
            topos[name] = _serialize_topology(name, txt, is_sample=is_sample)
        except ServiceError as exc:
            errors[name] = str(exc)

    if not topos:
        topos["demo_mesh.txt"] = _serialize_topology("demo_mesh.txt", SAMPLE_MESH, is_sample=True)
    return topos, errors


# --------------------------------------------------------------------------
# Localhost JSON API server so Upload, Route, Table, Simulate, and Bench
# re-run live against the real Python backend.
# --------------------------------------------------------------------------
@st.cache_resource
def _start_local_api():
    store = {"topos": {}, "texts": {}, "bench": None}

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, status, payload):
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.end_headers()

        def _read_body_json(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            return json.loads(raw)

        def do_GET(self):
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            try:
                if parsed.path == "/api/route":
                    topo = qs.get("topo", [""])[0]
                    src = qs.get("src", [""])[0]
                    dst = qs.get("dst", [""])[0]
                    algo = qs.get("algo", ["dijkstra"])[0]
                    if topo not in store["texts"]:
                        return self._send_json(404, {"error": f"Unknown topology: {topo}"})
                    with _LOCK:
                        state = _ensure_loaded_unlocked(topo, store["texts"][topo])
                        res = _compute_route_unlocked(state, src, dst, algo)
                    return self._send_json(200, res)

                if parsed.path == "/api/routing-table":
                    topo = qs.get("topo", [""])[0]
                    router = qs.get("router", [""])[0]
                    if topo not in store["texts"]:
                        return self._send_json(404, {"error": f"Unknown topology: {topo}"})
                    with _LOCK:
                        state = _ensure_loaded_unlocked(topo, store["texts"][topo])
                        res = _compute_sorted_routing_table_unlocked(state, router)
                    return self._send_json(200, res)

                if parsed.path == "/api/bench":
                    rerun = qs.get("rerun", ["0"])[0] == "1"
                    if rerun or store["bench"] is None:
                        t0 = time.perf_counter()
                        bdata = _run_all_benchmarks()
                        bdata["elapsedMs"] = round((time.perf_counter() - t0) * 1000.0, 2)
                        store["bench"] = bdata
                    return self._send_json(200, store["bench"])

                return self._send_json(404, {"error": "Endpoint not found"})
            except ServiceError as exc:
                return self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                return self._send_json(500, {"error": str(exc)})

        def do_POST(self):
            parsed = urlparse(self.path)
            try:
                body = self._read_body_json()
                if parsed.path == "/api/upload":
                    filename = str(body.get("filename", "uploaded.txt")).strip() or "uploaded.txt"
                    text = str(body.get("text", ""))
                    t0 = time.perf_counter()
                    topo_obj = _serialize_topology(filename, text, is_sample=False)
                    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                    store["topos"][filename] = topo_obj
                    store["texts"][filename] = text
                    return self._send_json(200, {"topology": topo_obj, "ms": elapsed})

                if parsed.path == "/api/simulate":
                    topo = str(body.get("topo", ""))
                    requests_list = body.get("requests", [])
                    max_ttl = body.get("max_ttl", 5)
                    mode = str(body.get("mode", "cheapest"))
                    if topo not in store["texts"]:
                        return self._send_json(404, {"error": f"Unknown topology: {topo}"})
                    if isinstance(max_ttl, bool) or not isinstance(max_ttl, int):
                        try:
                            max_ttl = int(max_ttl)
                        except (TypeError, ValueError):
                            return self._send_json(400, {"error": "max_ttl must be a non-negative integer"})
                    t0 = time.perf_counter()
                    with _LOCK:
                        state = _ensure_loaded_unlocked(topo, store["texts"][topo])
                        events, delivered, dropped = simulate_packets(requests_list, max_ttl, mode=mode)
                        elapsed = round((time.perf_counter() - t0) * 1000.0, 4)
                    return self._send_json(
                        200,
                        {
                            "mode": mode,
                            "max_ttl": max_ttl,
                            "requests": requests_list,
                            "events": events,
                            "delivered": delivered,
                            "dropped": dropped,
                            "ms": elapsed,
                        },
                    )

                return self._send_json(404, {"error": "Endpoint not found"})
            except ServiceError as exc:
                return self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                return self._send_json(500, {"error": str(exc)})

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return {"port": port, "store": store}


@st.cache_data(show_spinner=False)
def _initial_benchmarks():
    t0 = time.perf_counter()
    bdata = _run_all_benchmarks()
    bdata["elapsedMs"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return bdata


API_INFO = _start_local_api()
TOPOLOGIES, LOAD_ERRORS = _discover_topologies()
for _k, _v in TOPOLOGIES.items():
    API_INFO["store"]["topos"][_k] = _v
    API_INFO["store"]["texts"][_k] = _v["text"]
if API_INFO["store"]["bench"] is None:
    API_INFO["store"]["bench"] = _initial_benchmarks()

BOOTSTRAP = {
    "apiBase": f"http://127.0.0.1:{API_INFO['port']}",
    "defaultTopo": next(iter(TOPOLOGIES.keys())),
    "topologies": TOPOLOGIES,
    "loadErrors": LOAD_ERRORS,
    "bench": API_INFO["store"]["bench"],
}

# --------------------------------------------------------------------------
# Full-viewport NetSim HTML/CSS/JS Application (no fake JS algorithms)
# --------------------------------------------------------------------------
APP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>
:root{
  --bg:#06080b;
  --chrome:#0a0d12;
  --surface:#0e1219;
  --surface2:#131822;
  --border:#1d2430;
  --border-hi:#2c3545;
  --text:#e6edf3;
  --muted:#848d9a;
  --dim:#596271;
  --blue:#3b82f6;
  --emerald:#10b981;
  --cyan:#22d3ee;
  --amber:#f59e0b;
  --red:#ef4444;
  --purple:#a78bfa;
  --mono:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --sans:'Inter',system-ui,-apple-system,Segoe UI,sans-serif;
}
*{box-sizing:border-box;margin:0;padding:0;}
html,body{
  width:100%;height:100%;overflow:hidden;
  background:var(--bg);color:var(--text);
  font-family:var(--sans);font-size:13px;
  -webkit-font-smoothing:antialiased;
}
button,input,select{font:inherit;color:inherit;}
.app{display:flex;flex-direction:column;width:100vw;height:100vh;overflow:hidden;}

/* Top bar */
.topbar{
  height:48px;flex:0 0 48px;
  background:var(--chrome);border-bottom:1px solid var(--border);
  display:flex;align-items:center;justify-content:space-between;
  padding:0 16px;gap:12px;z-index:20;
}
.tb-left,.tb-center,.tb-right{display:flex;align-items:center;gap:10px;min-width:0;}
.brand{display:flex;align-items:center;gap:10px;white-space:nowrap;}
.brand-name{font-family:var(--mono);font-size:15px;font-weight:700;letter-spacing:-0.01em;color:#f3f6fa;}
.brand-name .sl{color:#4b5563;font-weight:400;margin:0 4px;}
.brand-tag{
  font-size:11px;font-weight:500;color:#98a2b3;
  border:1px solid #262f3e;background:#10141c;
  padding:3px 9px;border-radius:6px;white-space:nowrap;
}

.file-select-wrap{
  position:relative;display:flex;align-items:center;
  background:#0e1218;border:1px solid #252e3d;border-radius:7px;
  height:32px;padding:0 10px;gap:7px;min-width:195px;
}
.file-select-wrap svg{color:#7f8794;flex-shrink:0;}
.file-select{
  background:transparent;border:none;outline:none;color:#e6edf3;
  font-family:var(--mono);font-size:12px;cursor:pointer;
  appearance:none;padding-right:20px;width:100%;
}
.file-select option{background:#0e1219;color:#e6edf3;}
.chev{position:absolute;right:9px;pointer-events:none;color:#6e7681;}
.btn-upload{
  display:inline-flex;align-items:center;gap:7px;
  height:32px;padding:0 13px;border-radius:7px;
  background:#0e1218;border:1px solid #2c3545;color:#e6edf3;
  font-size:12px;font-weight:600;cursor:pointer;white-space:nowrap;
  transition:background .12s,border-color .12s;
}
.btn-upload:hover{background:#151b26;border-color:#445066;}

.pill{
  display:inline-flex;align-items:center;gap:6px;
  height:27px;padding:0 11px;border-radius:999px;
  font-family:var(--mono);font-size:11.5px;font-weight:500;
  border:1px solid #242d3b;background:#0e1218;color:#cbd5e1;white-space:nowrap;
}
.pill .pdot{width:6px;height:6px;border-radius:50%;flex-shrink:0;}
.pill.ok{color:#34d399;border-color:#0b5d44;background:#061d16;}
.pill.ok .pdot{background:#10b981;}
.pill.amber{color:#fbbf24;border-color:#78440a;background:#1e1406;}
.pill.amber .pdot{background:#f59e0b;}
.pill.red{color:#f87171;border-color:#7f1d1d;background:#220c0c;}
.pill.red .pdot{background:#ef4444;}

/* Workspace */
.workspace{flex:1;display:flex;min-height:0;overflow:hidden;}

/* Sidebar */
.sidebar{
  width:348px;flex:0 0 348px;
  background:var(--chrome);border-right:1px solid var(--border);
  display:flex;flex-direction:column;min-height:0;overflow:hidden;
}
.nav-tabs{
  height:48px;flex:0 0 48px;
  display:flex;align-items:center;gap:4px;
  padding:0 10px;border-bottom:1px solid var(--border);
}
.nav-tab{
  flex:1 1 auto;height:34px;border:1px solid transparent;border-radius:7px;
  background:transparent;color:#7f8794;
  display:inline-flex;align-items:center;justify-content:center;gap:4px;
  font-size:11.5px;font-weight:500;cursor:pointer;white-space:nowrap;
  transition:all .12s ease;padding:0 5px;
}
.nav-tab:hover{color:#cbd5e1;background:#111620;}
.nav-tab.active{color:#ffffff;background:#141a24;border-color:#444d5c;box-shadow:inset 0 1px 0 rgba(255,255,255,0.04);}
.nav-tab svg{width:14px;height:14px;flex-shrink:0;}

.side-body{flex:1;overflow-y:auto;padding:15px 14px 18px 14px;display:flex;flex-direction:column;gap:13px;}
.side-body::-webkit-scrollbar{width:5px;}
.side-body::-webkit-scrollbar-thumb{background:#232b38;border-radius:3px;}
.side-body::-webkit-scrollbar-track{background:transparent;}

.sec-hdr{display:flex;align-items:center;justify-content:space-between;font-size:13px;font-weight:600;color:#e6edf3;gap:6px;}
.sec-sub{font-family:var(--mono);font-size:10.5px;color:var(--muted);font-weight:400;}
.divider{height:1px;background:var(--border);margin:2px -14px;}

.field-lbl{font-size:11px;color:var(--muted);margin-bottom:5px;display:block;}
.row-2{display:grid;grid-template-columns:1fr 1fr;gap:8px;}
.row-srcdst{display:grid;grid-template-columns:1fr 30px 1fr;gap:6px;align-items:end;}
.ctrl-select,.ctrl-input{
  width:100%;height:34px;border-radius:6px;
  background:#0f131b;border:1px solid #262f3e;color:#e6edf3;
  font-family:var(--mono);font-size:11.5px;padding:0 9px;outline:none;
}
.ctrl-select:focus,.ctrl-input:focus{border-color:var(--blue);}
.ctrl-select option{background:#0e1219;}
.btn-swap{
  width:30px;height:34px;border-radius:6px;
  background:#0f131b;border:1px solid #262f3e;color:#9ca3af;
  cursor:pointer;display:flex;align-items:center;justify-content:center;
}
.btn-swap:hover{border-color:#445066;color:#fff;}

.algo-list{display:flex;flex-direction:column;gap:7px;}
.algo-card{
  display:flex;align-items:center;gap:9px;
  padding:9px 11px;border-radius:7px;cursor:pointer;
  background:#0d1117;border:1px solid #1e2531;
  transition:border-color .12s,background .12s;
}
.algo-card:hover{border-color:#334054;background:#10151e;}
.algo-card.active{border-color:#3b82f6;background:#0d1a2e;}
.radio-dot{
  width:14px;height:14px;border-radius:50%;flex-shrink:0;
  border:1.5px solid #4b5563;display:flex;align-items:center;justify-content:center;
}
.algo-card.active .radio-dot{border-color:#3b82f6;}
.algo-card.active .radio-dot::after{content:'';width:6px;height:6px;border-radius:50%;background:#3b82f6;}
.algo-title{font-size:12px;font-weight:600;color:#e6edf3;white-space:nowrap;}
.algo-desc{font-size:11px;color:var(--muted);flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.algo-comp{font-family:var(--mono);font-size:10px;color:#7f8794;white-space:nowrap;}

.btn-primary{
  width:100%;height:36px;border-radius:7px;border:1px solid #5596ff;
  background:linear-gradient(180deg,#3b82f6 0%,#2d74e7 100%);
  color:#ffffff;font-size:12.5px;font-weight:600;cursor:pointer;
  display:inline-flex;align-items:center;justify-content:center;gap:7px;
  box-shadow:0 0 18px rgba(59,130,246,0.2);
}
.btn-primary:hover{background:linear-gradient(180deg,#5294fb 0%,#3b82f6 100%);}
.btn-primary:disabled{opacity:.55;cursor:not-allowed;}
.btn-row-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;}
.btn-ghost{
  height:31px;border-radius:6px;border:1px solid #262f3e;
  background:#0f131b;color:#cbd5e1;font-size:11.5px;font-weight:500;
  cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:5px;padding:0 9px;
}
.btn-ghost:hover{border-color:#445066;color:#fff;background:#141a24;}
.btn-ghost.active{border-color:#3b82f6;color:#93c5fd;background:#0d1a2e;}

.card{background:#0d1118;border:1px solid #1e2531;border-radius:8px;padding:12px;}
.cost-big{font-family:var(--mono);font-size:28px;font-weight:700;color:var(--emerald);line-height:1;}
.chip-row{display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px;}
.chip{
  font-family:var(--mono);font-size:10.5px;padding:2px 7px;border-radius:4px;
  color:#34d399;background:#07231a;border:1px solid #065f46;
}
.chip.blue{color:#93c5fd;background:#0c1e3a;border-color:#1d4ed8;}
.chip.gray{color:#cbd5e1;background:#131822;border-color:#2b3545;}
.chip.red{color:#f87171;background:#240d0d;border-color:#7f1d1d;}
.chip.amber{color:#fbbf24;background:#1f1606;border-color:#78440a;}
.chip-arrow{color:#4b5563;font-family:var(--mono);font-size:10.5px;}

.toggle-row{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;}
.switch{position:relative;width:34px;height:19px;flex:0 0 34px;cursor:pointer;margin-top:1px;}
.switch input{opacity:0;width:0;height:0;}
.slider{position:absolute;inset:0;background:#1b222e;border:1px solid #303a4c;border-radius:999px;transition:.16s;}
.slider::before{content:'';position:absolute;width:13px;height:13px;left:2px;top:2px;background:#e2e8f0;border-radius:50%;transition:.16s;}
.switch input:checked + .slider{background:#3b82f6;border-color:#60a5fa;}
.switch input:checked + .slider::before{transform:translateX(15px);}

.tbl{width:100%;border-collapse:collapse;font-family:var(--mono);font-size:11.5px;}
.tbl th{text-align:left;color:var(--muted);font-weight:500;font-size:10.5px;padding:7px 4px;border-bottom:1px solid var(--border);}
.tbl th.r,.tbl td.r{text-align:right;}
.tbl td{padding:7px 4px;border-bottom:1px solid #131821;color:#e6edf3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:118px;}
.tbl tr:last-child td{border-bottom:none;}
.c-blue{color:#60a5fa;}.c-green{color:#34d399;}.c-amber{color:#fbbf24;}
.c-red{color:#f87171;}.c-muted{color:#667085;}.c-cyan{color:#22d3ee;}
.c-white{color:#f3f6fa;font-weight:600;}

.log-box{
  background:#070a0f;border:1px solid #1e2531;border-radius:7px;
  padding:9px 10px;font-family:var(--mono);font-size:10.5px;line-height:1.75;
  color:#cbd5e1;max-height:175px;overflow-y:auto;
}
.log-box .tk{color:#58606d;margin-right:7px;}
.log-box .hi{color:#f3f6fa;font-weight:600;}
.log-box .ok{color:#34d399;}
.log-box .drop{color:#f87171;}

.batch-item{
  display:flex;align-items:center;justify-content:space-between;
  font-family:var(--mono);font-size:11px;padding:5px 8px;
  background:#0b0f16;border:1px solid #1d2430;border-radius:5px;margin-top:5px;
}
.batch-del{background:none;border:none;color:#7f8794;cursor:pointer;font-size:12px;padding:0 4px;}
.batch-del:hover{color:#f87171;}

.bench-pills{display:flex;align-items:center;gap:5px;flex-wrap:wrap;}
.bpill{
  display:inline-flex;align-items:center;gap:5px;
  height:27px;padding:0 8px;border-radius:6px;
  font-size:11px;font-weight:500;cursor:pointer;
  background:transparent;border:1px solid transparent;color:#cbd5e1;
  transition:all .12s;
}
.bpill:hover{background:#121721;}
.bpill.active{background:#121721;border-color:#444d5c;color:#fff;}
.bpill .bdot{width:7px;height:7px;border-radius:50%;flex-shrink:0;}

.err-banner{
  background:#220c0c;border:1px solid #7f1d1d;color:#fca5a5;
  border-radius:7px;padding:8px 11px;font-size:11.5px;font-family:var(--mono);
  word-break:break-word;
}
.toast{
  position:fixed;top:58px;right:16px;z-index:200;
  background:#220c0c;border:1px solid #991b1b;color:#fecaca;
  padding:9px 14px;border-radius:8px;font-family:var(--mono);font-size:11.5px;
  box-shadow:0 12px 32px rgba(0,0,0,0.6);max-width:420px;display:none;
}
.toast.ok{background:#07231a;border-color:#059669;color:#a7f3d0;}

/* Right pane */
.main-pane{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0;overflow:hidden;}
.canvas-pane{
  position:relative;flex:1;min-height:220px;overflow:hidden;
  background-color:#05070a;
  background-image:
    linear-gradient(to right, rgba(255,255,255,0.032) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(255,255,255,0.032) 1px, transparent 1px);
  background-size:28px 28px;
}
#netSvg{width:100%;height:100%;display:block;cursor:grab;}
#netSvg.panning{cursor:grabbing;}
.node-g{cursor:pointer;}

.canvas-pill{
  position:absolute;top:14px;left:14px;z-index:10;
  display:inline-flex;align-items:center;gap:9px;
  background:rgba(10,14,19,0.88);backdrop-filter:blur(6px);
  border:1px solid #25303d;border-radius:8px;padding:7px 13px;
  font-family:var(--mono);font-size:12px;color:#cbd5e1;
}
.canvas-pill .cdot{width:7px;height:7px;border-radius:50%;background:#10b981;box-shadow:0 0 8px #10b981;}
.canvas-pill .cpath{color:#e6edf3;font-weight:600;}
.canvas-pill .csep{color:#4b5563;}
.canvas-pill .calgo{color:#9ca3af;}
.canvas-pill .ccost{color:#10b981;font-weight:700;}

.legend{
  position:absolute;bottom:16px;left:14px;z-index:10;
  background:rgba(9,12,17,0.92);backdrop-filter:blur(6px);
  border:1px solid #1e2531;border-radius:9px;padding:12px 15px;
  min-width:152px;box-shadow:0 10px 30px rgba(0,0,0,0.45);
}
.lg-title{font-size:12px;font-weight:600;color:#e6edf3;margin-bottom:9px;}
.lg-item{display:flex;align-items:center;gap:9px;font-size:11.5px;color:#98a2b3;margin:6px 0;}
.lg-bar{width:18px;height:2.5px;border-radius:2px;flex-shrink:0;}
.lg-arr{width:18px;color:#6e7681;text-align:center;font-size:12px;line-height:1;}
.lg-parts{
  width:18px;height:7px;border-radius:2px;flex-shrink:0;
  background:linear-gradient(90deg,#22d3ee 0%,#22d3ee 25%,#f59e0b 25%,#f59e0b 50%,#a78bfa 50%,#a78bfa 75%,#f472b6 75%,#f472b6 100%);
}

.zoom-wrap{position:absolute;bottom:16px;right:14px;z-index:10;display:flex;flex-direction:column;align-items:center;gap:6px;}
.zoom-label{font-family:var(--mono);font-size:11px;color:#8b949e;}
.zoom-bar{
  display:flex;flex-direction:column;
  background:rgba(10,13,18,0.92);border:1px solid #1f2734;border-radius:8px;overflow:hidden;
  box-shadow:0 10px 26px rgba(0,0,0,0.45);
}
.zbtn{
  width:34px;height:33px;background:transparent;border:none;border-bottom:1px solid #1a212d;
  color:#9ca3af;cursor:pointer;display:flex;align-items:center;justify-content:center;
  font-size:15px;transition:background .12s,color .12s;
}
.zbtn:last-child{border-bottom:none;}
.zbtn:hover{background:#151c27;color:#fff;}
.zbtn.active{color:#60a5fa;background:#0e1e36;}

@keyframes pulseFlow{to{stroke-dashoffset:-28;}}
.flow-line{stroke-dasharray:7 7;animation:pulseFlow 1.2s linear infinite;}

/* Bottom JSON inspector */
.inspector{
  flex:0 0 184px;background:#06080c;
  border-top:1px solid var(--border);
  display:flex;flex-direction:column;min-height:36px;transition:flex-basis .15s ease;
}
.inspector.collapsed{flex:0 0 36px;}
.insp-hdr{
  height:36px;flex:0 0 36px;
  background:#0a0d12;border-bottom:1px solid #181e28;
  display:flex;align-items:center;justify-content:space-between;
  padding:0 14px;cursor:pointer;user-select:none;
}
.insp-left{display:flex;align-items:center;gap:10px;font-family:var(--mono);font-size:12px;overflow:hidden;}
.insp-prompt{color:#596271;font-weight:700;}
.insp-method{
  color:#60a5fa;background:#0c2038;border:1px solid #1d3c63;
  border-radius:4px;padding:1px 6px;font-size:10.5px;font-weight:700;
}
.insp-url{color:#e6edf3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.insp-ok{color:#10b981;font-weight:600;white-space:nowrap;}
.insp-ok.err{color:#f87171;}
.insp-right{display:flex;align-items:center;gap:10px;font-family:var(--mono);font-size:11.5px;color:#848d9a;white-space:nowrap;}
.insp-body{flex:1;overflow:auto;padding:10px 16px;font-family:var(--mono);font-size:12px;line-height:1.58;}
.inspector.collapsed .insp-body{display:none;}
.jk{color:#79c0ff;}.js{color:#34d399;}.jn{color:#f59e0b;}.jb{color:#c084fc;}.jp{color:#8b949e;}
.insp-body::-webkit-scrollbar{width:6px;height:6px;}
.insp-body::-webkit-scrollbar-thumb{background:#232b38;border-radius:3px;}

.hidden-input{display:none;}
.small-note{font-size:11px;color:#6e7681;line-height:1.45;}
.part-item{margin:8px 0 4px 0;font-size:11.5px;}
.part-devs{font-family:var(--mono);font-size:10.5px;color:#848d9a;margin-top:3px;padding-left:14px;}
</style>
</head>
<body>
<div class="app">

  <header class="topbar">
    <div class="tb-left">
      <div class="brand">
        <span class="brand-name">NetSim<span class="sl">//</span>ELE331</span>
        <span class="brand-tag">From-Scratch Algorithms Engine</span>
      </div>
    </div>

    <div class="tb-center">
      <div class="file-select-wrap">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>
        <select id="topoSelect" class="file-select" title="Select topology"></select>
        <svg class="chev" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6 9 12 15 18 9"/></svg>
      </div>
      <button id="uploadBtn" class="btn-upload" type="button">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
        Upload Network File (.txt)
      </button>
      <input id="fileInput" class="hidden-input" type="file" accept=".txt"/>
    </div>

    <div class="tb-right" id="statusPills"></div>
  </header>

  <div class="workspace">
    <aside class="sidebar">
      <nav class="nav-tabs" id="navTabs">
        <button class="nav-tab" data-tab="routing" type="button">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="6" cy="18" r="3"/><circle cx="18" cy="6" r="3"/><path d="M8.5 16.5L15.5 7.5"/><path d="M6 15V8a2 2 0 0 1 2-2h7"/></svg>
          Routing
        </button>
        <button class="nav-tab" data-tab="packets" type="button">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
          Packets
        </button>
        <button class="nav-tab" data-tab="topology" type="button">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>
          Topology
        </button>
        <button class="nav-tab active" data-tab="bench" type="button">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>
          Bench
        </button>
      </nav>
      <div class="side-body" id="sideBody"></div>
    </aside>

    <main class="main-pane">
      <div class="canvas-pane" id="canvasPane">
        <div class="canvas-pill" id="canvasPill"></div>
        <svg id="netSvg" xmlns="http://www.w3.org/2000/svg">
          <defs>
            <filter id="glowEm" x="-70%" y="-70%" width="240%" height="240%">
              <feGaussianBlur stdDeviation="4.5" result="b"/>
              <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
            </filter>
            <filter id="glowCy" x="-60%" y="-60%" width="220%" height="220%">
              <feGaussianBlur stdDeviation="3.2" result="b"/>
              <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
            </filter>
            <filter id="glowRd" x="-60%" y="-60%" width="220%" height="220%">
              <feGaussianBlur stdDeviation="3.4" result="b"/>
              <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
            </filter>
            <marker id="arrG" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto"><path d="M1 1.5L9 5L1 8.5z" fill="#6b7280"/></marker>
            <marker id="arrE" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto"><path d="M1 1.5L9 5L1 8.5z" fill="#10b981"/></marker>
            <marker id="arrC" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto"><path d="M1 1.5L9 5L1 8.5z" fill="#22d3ee"/></marker>
            <marker id="arrR" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto"><path d="M1 1.5L9 5L1 8.5z" fill="#ef4444"/></marker>
          </defs>
          <g id="viewport">
            <g id="edgeLayer"></g>
            <g id="nodeLayer"></g>
          </g>
        </svg>

        <div class="legend">
          <div class="lg-title">Legend</div>
          <div class="lg-item"><span class="lg-bar" style="background:#10b981;box-shadow:0 0 6px #10b981"></span>Shortest path</div>
          <div class="lg-item"><span class="lg-bar" style="background:#06b6d4"></span>MST backbone</div>
          <div class="lg-item"><span class="lg-bar" style="background:#ef4444"></span>Directed cycle</div>
          <div class="lg-item"><span class="lg-arr">→</span>Directed link</div>
          <div class="lg-item"><span class="lg-parts"></span>Partitions</div>
        </div>

        <div class="zoom-wrap">
          <div class="zoom-label" id="zoomPct">100%</div>
          <div class="zoom-bar">
            <button class="zbtn" id="zIn" title="Zoom in" type="button">+</button>
            <button class="zbtn" id="zOut" title="Zoom out" type="button">−</button>
            <button class="zbtn" id="zFit" title="Fit view" type="button">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>
            </button>
            <button class="zbtn active" id="zLbl" title="Toggle link costs" type="button">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>
            </button>
            <button class="zbtn active" id="zPath" title="Toggle shortest path" type="button">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="18" r="3"/><circle cx="18" cy="6" r="3"/><path d="M8.5 16.5L15.5 7.5"/></svg>
            </button>
          </div>
        </div>
      </div>

      <section class="inspector" id="inspector">
        <div class="insp-hdr" id="inspHdr">
          <div class="insp-left">
            <span class="insp-prompt">&gt;_</span>
            <span class="insp-method" id="inspMethod">GET</span>
            <span class="insp-url" id="inspUrl">/api/route</span>
            <span class="insp-ok" id="inspStatus">200 OK</span>
          </div>
          <div class="insp-right">
            <span id="inspMs">0.000 ms</span>
            <span id="inspChev">⌄</span>
          </div>
        </div>
        <pre class="insp-body" id="inspBody"></pre>
      </section>
    </main>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const BOOT = __BOOTSTRAP_DATA__;

const DEMO_POS = {
  R1:  { x: -330, y: -10 },
  R2:  { x: -165, y: -175 },
  R3:  { x: -135, y: 120 },
  R4:  { x: 60,   y: -140 },
  R5:  { x: 95,   y: 112 },
  R6:  { x: 315,  y: -185 },
  SW1: { x: 265,  y: -12 },
  SW2: { x: 300,  y: 170 },
};

const PART_COLORS = ['#22d3ee', '#f59e0b', '#a78bfa', '#f472b6', '#34d399', '#60a5fa'];

const state = {
  topoKey: BOOT.defaultTopo,
  topos: { ...BOOT.topologies },
  bench: BOOT.bench,
  tab: 'bench',
  algo: 'dijkstra',
  src: '',
  dst: '',
  tableRouter: '',
  tableNotice: '',
  routeResult: null,
  showMst: false,
  showParts: false,
  showDirCycles: false,
  showPath: true,
  showLabels: true,
  benchActive: 'merge_sort',
  benchRunning: false,
  // Packet simulation (100% driven by backend simulate_packets)
  pktSrc: '',
  pktDst: '',
  pktMode: 'cheapest',
  pktMaxTtl: 5,
  pktBatch: [],
  simData: null,
  simCursor: 0,
  simTimer: null,
  simError: '',
  simRunning: false,
  // Canvas
  nodePos: {},
  scale: 1, tx: 0, ty: 0,
  inspOpen: true,
  insp: { method: 'GET', url: '', ok: true, status: '200 OK', ms: 0, body: {} },
};

const esc = s => String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const fmtNum = v => {
  if (v === null || v === undefined || !isFinite(v)) return '∞';
  return Number.isInteger(v) ? String(v) : String(Number(v.toFixed(2)));
};
const pairKey = (a, b) => [a, b].sort().join('||');
const getTopo = () => state.topos[state.topoKey];

let toastTimer = null;
function showToast(msg, isOk = false) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast' + (isOk ? ' ok' : '');
  el.style.display = 'block';
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.style.display = 'none'; }, 4200);
}

function setInspector(method, url, statusCode, ms, body) {
  state.insp = {
    method,
    url,
    ok: statusCode >= 200 && statusCode < 300,
    status: statusCode >= 200 && statusCode < 300 ? `${statusCode} OK` : `${statusCode} ERR`,
    ms: Number(ms || 0),
    body,
  };
  document.getElementById('inspMethod').textContent = state.insp.method;
  document.getElementById('inspUrl').textContent = state.insp.url;
  const stEl = document.getElementById('inspStatus');
  stEl.textContent = state.insp.status;
  stEl.className = 'insp-ok' + (state.insp.ok ? '' : ' err');
  document.getElementById('inspMs').textContent = `${state.insp.ms.toFixed(3)} ms`;
  document.getElementById('inspBody').innerHTML = hlJson(state.insp.body);
}

function hlJson(val, indent = 0) {
  const pad = '  '.repeat(indent);
  if (val === null || val === undefined) return '<span class="jb">null</span>';
  if (typeof val === 'boolean') return `<span class="jb">${val}</span>`;
  if (typeof val === 'number') return `<span class="jn">${val}</span>`;
  if (typeof val === 'string') return `<span class="js">"${esc(val)}"</span>`;
  if (Array.isArray(val)) {
    if (!val.length) return '<span class="jp">[]</span>';
    return '<span class="jp">[</span>\n' + val.map(v => `${pad}  ${hlJson(v, indent + 1)}`).join('<span class="jp">,</span>\n') + `\n${pad}<span class="jp">]</span>`;
  }
  const keys = Object.keys(val);
  if (!keys.length) return '<span class="jp">{}</span>';
  return '<span class="jp">{</span>\n' + keys.map(k => `${pad}  <span class="jk">"${esc(k)}"</span><span class="jp">:</span> ${hlJson(val[k], indent + 1)}`).join('<span class="jp">,</span>\n') + `\n${pad}<span class="jp">}</span>`;
}

/* Visual-only BFS layout for topologies without hardcoded demo coordinates */
function initPositions(topo) {
  state.nodePos = {};
  if (state.topoKey === 'demo_mesh.txt' && topo.devices.every(d => DEMO_POS[d.name])) {
    for (const d of topo.devices) state.nodePos[d.name] = { ...DEMO_POS[d.name] };
    return;
  }
  const names = topo.devices.map(d => d.name);
  const adj = Object.fromEntries(names.map(n => [n, []]));
  for (const l of topo.links) {
    if (adj[l.source] && adj[l.target]) {
      adj[l.source].push(l.target);
      adj[l.target].push(l.source);
    }
  }
  const parts = (topo.topology && topo.topology.partitions) ? topo.topology.partitions : [names];
  let yBase = 0;
  for (const comp of parts) {
    if (comp.length === 1) {
      state.nodePos[comp[0]] = { x: 260, y: -160 + yBase };
      continue;
    }
    const root = comp[0], dist = { [root]: 0 }, q = [root];
    while (q.length) {
      const u = q.shift();
      for (const v of adj[u]) if (dist[v] === undefined) { dist[v] = dist[u] + 1; q.push(v); }
    }
    const layers = {};
    for (const id of comp) { const d = dist[id] || 0; (layers[d] = layers[d] || []).push(id); }
    const keys = Object.keys(layers).map(Number).sort((a, b) => a - b);
    keys.forEach((lk, li) => {
      const ids = layers[lk];
      ids.forEach((id, i) => {
        state.nodePos[id] = { x: (li - (keys.length - 1) / 2) * 180, y: yBase + (i - (ids.length - 1) / 2) * 145 };
      });
    });
    yBase += 220;
  }
}

/* Top bar */
function renderTopBar() {
  const topo = getTopo();
  const sel = document.getElementById('topoSelect');
  sel.innerHTML = Object.keys(state.topos).map(k => {
    const suffix = state.topos[k].isSample ? ' (sample)' : '';
    return `<option value="${esc(k)}" ${k === state.topoKey ? 'selected' : ''}>${esc(k)}${suffix}</option>`;
  }).join('');

  const pCount = topo.topology.partitions.length;
  const flFound = topo.topology.findLoops.found;
  const pPill = pCount === 1
    ? `<span class="pill ok"><span class="pdot"></span>Connected</span>`
    : `<span class="pill amber"><span class="pdot"></span>${pCount} Partitions</span>`;
  const lPill = flFound
    ? `<span class="pill red"><span class="pdot"></span>Forwarding Loop</span>`
    : `<span class="pill ok"><span class="pdot"></span>No Loops</span>`;

  document.getElementById('statusPills').innerHTML =
    `<span class="pill">${topo.devices.length} Devices</span>` +
    `<span class="pill">${topo.links.length} Links</span>` +
    pPill + lPill;
}

/* Compute route via real Python API (or precomputed Python bootstrap fallback) */
async function computeRoute() {
  const topo = getTopo();
  const cacheKey = `${state.src}||${state.dst}||${state.algo}`;
  const urlPath = `/api/route?topo=${encodeURIComponent(state.topoKey)}&src=${encodeURIComponent(state.src)}&dst=${encodeURIComponent(state.dst)}&algo=${encodeURIComponent(state.algo)}`;

  try {
    const resp = await fetch(`${BOOT.apiBase}${urlPath}`);
    const data = await resp.json();
    if (!resp.ok) {
      showToast(data.error || 'Route error');
      setInspector('GET', urlPath, resp.status, 0, data);
      return;
    }
    state.routeResult = data;
    setInspector('GET', urlPath, 200, data.ms, data);
  } catch (_) {
    const cached = topo.routes ? topo.routes[cacheKey] : null;
    if (cached) {
      state.routeResult = cached;
      setInspector('GET', urlPath, 200, cached.ms, cached);
    } else {
      showToast('Local Python API unreachable.');
      return;
    }
  }
  state.showPath = true;
  document.getElementById('zPath').classList.add('active');
  renderCanvas();
  if (state.tab === 'routing') renderSidebar();
}

/* Fetch routing table via real Python API */
async function loadRoutingTable(deviceName) {
  const topo = getTopo();
  const urlPath = `/api/routing-table?topo=${encodeURIComponent(state.topoKey)}&router=${encodeURIComponent(deviceName)}`;
  state.tableNotice = '';
  try {
    const resp = await fetch(`${BOOT.apiBase}${urlPath}`);
    const data = await resp.json();
    if (!resp.ok) {
      state.tableNotice = data.error || `${deviceName} is not a router`;
      setInspector('GET', urlPath, resp.status, 0, data);
      if (state.tab === 'routing') renderSidebar();
      return;
    }
    topo.tables[deviceName] = data;
    state.tableRouter = deviceName;
    setInspector('GET', urlPath, 200, data.ms, data);
  } catch (_) {
    if (topo.tables && topo.tables[deviceName]) {
      state.tableRouter = deviceName;
      setInspector('GET', urlPath, 200, topo.tables[deviceName].ms, topo.tables[deviceName]);
    } else {
      state.tableNotice = `${deviceName} is not a router`;
    }
  }
  if (state.tab === 'routing') renderSidebar();
}

/* Simulate packets strictly via backend.service.simulation_service.simulate_packets */
async function runPacketSimulation() {
  const requests = state.pktBatch.length > 0 ? state.pktBatch.map(r => [r.src, r.dst]) : [[state.pktSrc, state.pktDst]];
  const maxTtl = parseInt(state.pktMaxTtl, 10);
  if (isNaN(maxTtl) || maxTtl < 0) {
    state.simError = 'max_ttl must be a non-negative integer';
    renderSidebar();
    return;
  }
  state.simError = '';
  state.simRunning = true;
  if (state.simTimer) { clearInterval(state.simTimer); state.simTimer = null; }
  renderSidebar();

  const urlPath = '/api/simulate';
  try {
    const resp = await fetch(`${BOOT.apiBase}${urlPath}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        topo: state.topoKey,
        requests,
        max_ttl: maxTtl,
        mode: state.pktMode,
      }),
    });
    const data = await resp.json();
    state.simRunning = false;
    if (!resp.ok) {
      state.simError = data.error || 'Simulation failed';
      setInspector('POST', urlPath, resp.status, 0, data);
      renderSidebar();
      return;
    }
    state.simData = data;
    state.simCursor = data.events.length > 0 ? 1 : 0;
    setInspector('POST', urlPath, 200, data.ms, {
      mode: data.mode,
      max_ttl: data.max_ttl,
      events: data.events,
      delivered: data.delivered,
      dropped: data.dropped,
    });
    renderSidebar();
    renderCanvas();
  } catch (_) {
    state.simRunning = false;
    state.simError = 'Local Python API unreachable — make sure app.py is running locally.';
    renderSidebar();
  }
}

/* Re-run live benchmarks via test/bench.py */
async function rerunBenchmarks() {
  state.benchRunning = true;
  renderSidebar();
  const urlPath = '/api/bench?rerun=1';
  try {
    const resp = await fetch(`${BOOT.apiBase}${urlPath}`);
    const data = await resp.json();
    state.benchRunning = false;
    if (!resp.ok) {
      showToast(data.error || 'Benchmark failed');
      setInspector('GET', urlPath, resp.status, 0, data);
    } else {
      state.bench = data;
      setInspector('GET', urlPath, 200, data.elapsedMs || 0, {
        source: data.source,
        elapsedMs: data.elapsedMs,
        meanRatios: Object.fromEntries(Object.values(data.items).map(x => [x.key, x.meanRatio])),
      });
      showToast('Benchmarks re-run via Python backend', true);
    }
  } catch (_) {
    state.benchRunning = false;
    showToast('Local Python API unreachable.');
  }
  renderSidebar();
}

/* Active queue counts derived from exact revealed backend simulation events */
function getActiveQueuesFromSim() {
  const counts = {};
  const activeNodes = new Set();
  if (!state.simData || state.simCursor <= 0) return { counts, activeNodes };
  const revealed = state.simData.events.slice(0, state.simCursor);
  const latestByPid = {};
  for (const ev of revealed) {
    // [tick, pid, router, hop]
    latestByPid[ev[1]] = ev;
  }
  for (const pid of Object.keys(latestByPid)) {
    const ev = latestByPid[pid];
    counts[ev[2]] = (counts[ev[2]] || 0) + 1;
    activeNodes.add(ev[2]);
  }
  return { counts, activeNodes };
}

/* Sidebar rendering */
function renderSidebar() {
  document.querySelectorAll('.nav-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === state.tab));
  const body = document.getElementById('sideBody');
  const topo = getTopo();
  const devOpts = cur => topo.devices.map(d => `<option value="${esc(d.name)}" ${d.name === cur ? 'selected' : ''}>${esc(d.name)} · ${esc(d.type)}</option>`).join('');

  if (state.tab === 'routing') {
    const r = state.routeResult;
    const routers = topo.devices.filter(d => d.type === 'ROUTER').map(d => d.name);
    const tblData = topo.tables[state.tableRouter];
    const tblRows = tblData ? tblData.rows : [];
    const chips = (r && r.path && r.path.length)
      ? r.path.map(p => `<span class="chip">${esc(p)}</span>`).join('<span class="chip-arrow">→</span>')
      : '<span class="c-muted" style="font-size:11px">Unreachable along directed links.</span>';

    body.innerHTML = `
      <div>
        <div class="sec-hdr"><span>Path query</span><span class="sec-sub">backend API</span></div>
        <div class="row-srcdst" style="margin-top:8px">
          <div><label class="field-lbl">Source</label><select class="ctrl-select" id="srcSel">${devOpts(state.src)}</select></div>
          <button class="btn-swap" id="swapBtn" title="Swap" type="button">⇄</button>
          <div><label class="field-lbl">Destination</label><select class="ctrl-select" id="dstSel">${devOpts(state.dst)}</select></div>
        </div>
      </div>

      <div class="algo-list">
        <div class="algo-card ${state.algo==='dijkstra'?'active':''}" data-algo="dijkstra">
          <span class="radio-dot"></span><span class="algo-title">Dijkstra</span><span class="algo-desc">IndexedBinaryHeap</span><span class="algo-comp">O((V+E)logV)</span>
        </div>
        <div class="algo-card ${state.algo==='bfs'?'active':''}" data-algo="bfs">
          <span class="radio-dot"></span><span class="algo-title">BFS</span><span class="algo-desc">fewest_hops · Queue</span><span class="algo-comp">O(V + E)</span>
        </div>
      </div>

      <button class="btn-primary" id="computeBtn" type="button">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>
        Compute &amp; Highlight Route
      </button>

      ${r ? `
      <div class="card">
        <div class="sec-hdr" style="margin-bottom:6px">
          <span class="sec-sub" style="font-size:11.5px">${r.algorithm === 'dijkstra' ? 'Total cost' : 'Total hops'}</span>
          <span class="sec-sub">${Number(r.ms).toFixed(3)} ms</span>
        </div>
        <div style="display:flex;align-items:baseline;gap:10px">
          <span class="cost-big">${r.algorithm === 'dijkstra' ? fmtNum(r.total_cost) : (r.hops !== null ? r.hops : '∞')}</span>
          <span class="sec-sub">
            ${r.hops !== null ? `${r.hops} hops` : 'no route'}
            ${r.algorithm === 'bfs_fewest_hops' && r.total_cost !== null ? ` · cost ${fmtNum(r.total_cost)}` : ''}
          </span>
        </div>
        <div class="chip-row">${chips}</div>
        <div class="small-note" style="margin-top:8px">
          is_reachable(): <b class="${r.reachable ? 'c-green' : 'c-red'}">${r.reachable}</b>
        </div>
      </div>` : ''}

      <div class="divider"></div>

      <div>
        <div class="sec-hdr"><span>Routing table</span><span class="sec-sub">sorted via merge_sort</span></div>
        ${routers.length ? `
          <div style="margin-top:8px"><label class="field-lbl">Router</label><select class="ctrl-select" id="tblRouterSel">${routers.map(n => `<option value="${esc(n)}" ${n === state.tableRouter ? 'selected' : ''}>${esc(n)} · ROUTER</option>`).join('')}</select></div>
          ${state.tableNotice ? `<div class="err-banner" style="margin-top:8px">${esc(state.tableNotice)}</div>` : ''}
          <table class="tbl" style="margin-top:10px">
            <thead><tr><th>Dest</th><th>Next hop</th><th class="r">Cost</th></tr></thead>
            <tbody>
              ${tblRows.map(tr => tr[2] !== null
                ? `<tr><td class="c-white">${esc(tr[0])}</td><td class="c-blue">${esc(tr[1])}</td><td class="r c-white">${fmtNum(tr[2])}</td></tr>`
                : `<tr><td class="c-muted">${esc(tr[0])}</td><td class="c-muted">—</td><td class="r c-muted">∞</td></tr>`
              ).join('')}
            </tbody>
          </table>
        ` : `<div class="small-note" style="margin-top:8px">No ROUTER devices in this topology.</div>`}
        <div class="small-note" style="margin-top:8px">Click any device on the canvas to query <code>routing_table()</code>.</div>
      </div>
    `;

    document.getElementById('srcSel').onchange = e => { state.src = e.target.value; };
    document.getElementById('dstSel').onchange = e => { state.dst = e.target.value; };
    document.getElementById('swapBtn').onclick = () => { [state.src, state.dst] = [state.dst, state.src]; computeRoute(); };
    document.getElementById('computeBtn').onclick = computeRoute;
    const trSel = document.getElementById('tblRouterSel');
    if (trSel) trSel.onchange = e => loadRoutingTable(e.target.value);
    body.querySelectorAll('.algo-card').forEach(c => {
      c.onclick = () => { state.algo = c.dataset.algo; computeRoute(); };
    });
  }

  else if (state.tab === 'packets') {
    const batchHtml = state.pktBatch.length
      ? state.pktBatch.map((req, idx) => `
          <div class="batch-item">
            <span><b class="c-blue">P${idx}</b> ${esc(req.src)} → ${esc(req.dst)}</span>
            <button class="batch-del" data-del="${idx}" title="Remove" type="button">✕</button>
          </div>
        `).join('')
      : `<div class="small-note" style="margin-top:6px">No batch queued — clicking Run will send <b>${esc(state.pktSrc)} → ${esc(state.pktDst)}</b>.</div>`;

    const sim = state.simData;
    const shownEvents = sim ? sim.events.slice(0, state.simCursor) : [];
    const totalEvents = sim ? sim.events.length : 0;
    const finished = sim && state.simCursor >= totalEvents;

    let logLines = '';
    if (sim) {
      logLines += shownEvents.map(ev => `<div><span class="tk">h${ev[0]}</span><span class="hi">P${ev[1]}</span> @ <span class="c-blue">${esc(ev[2])}</span> <span class="c-muted">(hop ${ev[3]})</span></div>`).join('');
      if (finished) {
        logLines += sim.delivered.map(d => `<div><span class="tk">✓</span><span class="ok">P${d[0]} delivered in ${d[1]} hop(s)</span></div>`).join('');
        logLines += sim.dropped.map(dr => `<div><span class="tk">✕</span><span class="drop">P${dr[0]} dropped: ${esc(dr[1])}${dr[2] ? ' @ ' + esc(dr[2]) : ''}</span></div>`).join('');
      }
      if (!logLines) logLines = '<span class="c-muted">No hop events (check dropped list).</span>';
    } else {
      logLines = '<span class="c-muted">Run a simulation to inspect packet_sim() events.</span>';
    }

    body.innerHTML = `
      <div>
        <div class="sec-hdr"><span>Packet batch</span><span class="sec-sub">simulate_packets()</span></div>
        <div class="row-2" style="margin-top:8px">
          <div><label class="field-lbl">Source</label><select class="ctrl-select" id="pkSrc">${devOpts(state.pktSrc)}</select></div>
          <div><label class="field-lbl">Destination</label><select class="ctrl-select" id="pkDst">${devOpts(state.pktDst)}</select></div>
        </div>
        <div class="row-2" style="margin-top:9px">
          <div><label class="field-lbl">Mode</label>
            <select class="ctrl-select" id="pkMode">
              <option value="cheapest" ${state.pktMode==='cheapest'?'selected':''}>cheapest (Dijkstra)</option>
              <option value="fewest" ${state.pktMode==='fewest'?'selected':''}>fewest (BFS)</option>
            </select>
          </div>
          <div><label class="field-lbl">max_ttl</label><input class="ctrl-input" id="pkTtl" type="number" min="0" step="1" value="${esc(state.pktMaxTtl)}"/></div>
        </div>
        <div style="display:flex;gap:6px;margin-top:9px">
          <button class="btn-ghost" id="addBatchBtn" style="flex:1" type="button">+ Add to Batch</button>
          <button class="btn-ghost" id="clearBatchBtn" type="button">Clear</button>
        </div>
        <div style="margin-top:6px">${batchHtml}</div>
      </div>

      ${state.simError ? `<div class="err-banner">${esc(state.simError)}</div>` : ''}

      <button class="btn-primary" id="runSimBtn" type="button" ${state.simRunning ? 'disabled' : ''}>
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
        ${state.simRunning ? 'Running...' : 'Run Simulation'}
      </button>

      <div class="btn-row-3">
        <button class="btn-ghost" id="stepBtn" type="button" ${!sim || finished ? 'disabled' : ''}>|+1 Step</button>
        <button class="btn-ghost ${state.simTimer?'active':''}" id="playBtn" type="button" ${!sim || totalEvents===0 ? 'disabled' : ''}>${state.simTimer ? '❚❚ Pause' : '▷ Auto-Play'}</button>
        <button class="btn-ghost" id="resetSimBtn" type="button" ${!sim ? 'disabled' : ''}>↻ Reset</button>
      </div>

      ${sim ? `
      <div class="card" style="padding:10px 12px">
        <div class="sec-hdr" style="font-size:12px">
          <span>Summary</span>
          <span class="sec-sub">${state.simCursor} / ${totalEvents} events · ${Number(sim.ms).toFixed(3)} ms</span>
        </div>
        <div class="chip-row">
          <span class="chip">Delivered: ${sim.delivered.length}</span>
          <span class="chip ${sim.dropped.length ? 'red' : 'gray'}">Dropped: ${sim.dropped.length}</span>
        </div>
      </div>` : ''}

      <div class="divider"></div>

      <div>
        <div class="sec-hdr" style="margin-bottom:8px"><span>Event log</span><span class="sec-sub">FIFO packet_queue</span></div>
        <div class="log-box">${logLines}</div>
      </div>
    `;

    document.getElementById('pkSrc').onchange = e => { state.pktSrc = e.target.value; };
    document.getElementById('pkDst').onchange = e => { state.pktDst = e.target.value; };
    document.getElementById('pkMode').onchange = e => { state.pktMode = e.target.value; };
    document.getElementById('pkTtl').oninput = e => { state.pktMaxTtl = e.target.value; };
    document.getElementById('addBatchBtn').onclick = () => {
      state.pktBatch.push({ src: state.pktSrc, dst: state.pktDst });
      renderSidebar();
    };
    document.getElementById('clearBatchBtn').onclick = () => {
      state.pktBatch = [];
      renderSidebar();
    };
    body.querySelectorAll('[data-del]').forEach(btn => {
      btn.onclick = () => {
        state.pktBatch.splice(parseInt(btn.dataset.del, 10), 1);
        renderSidebar();
      };
    });
    document.getElementById('runSimBtn').onclick = runPacketSimulation;
    document.getElementById('stepBtn').onclick = () => {
      if (state.simData && state.simCursor < state.simData.events.length) {
        state.simCursor++;
        renderSidebar(); renderCanvas();
      }
    };
    document.getElementById('playBtn').onclick = () => {
      if (state.simTimer) {
        clearInterval(state.simTimer);
        state.simTimer = null;
      } else if (state.simData) {
        if (state.simCursor >= state.simData.events.length) state.simCursor = 0;
        state.simTimer = setInterval(() => {
          if (!state.simData || state.simCursor >= state.simData.events.length) {
            clearInterval(state.simTimer);
            state.simTimer = null;
            renderSidebar(); renderCanvas();
            return;
          }
          state.simCursor++;
          renderSidebar(); renderCanvas();
        }, 550);
      }
      renderSidebar();
    };
    document.getElementById('resetSimBtn').onclick = () => {
      if (state.simTimer) { clearInterval(state.simTimer); state.simTimer = null; }
      state.simCursor = 0;
      renderSidebar(); renderCanvas();
    };
  }

  else if (state.tab === 'topology') {
    const t = topo.topology;
    const partHtml = t.partitions.map((p, i) => `
      <div class="part-item">
        <span style="color:${PART_COLORS[i % PART_COLORS.length]}">●</span>
        <b style="margin-left:4px">Partition ${String.fromCharCode(65 + i)}</b>
        <span class="sec-sub"> · ${p.length} ${p.length===1?'device':'devices'}</span>
        <div class="part-devs">${esc(p.join(', '))}</div>
      </div>
    `).join('');

    body.innerHTML = `
      <div class="card">
        <div class="toggle-row">
          <div>
            <div style="font-weight:600;font-size:13px">Minimum spanning tree</div>
            <div class="sec-sub" style="margin-top:3px">mst() · Kruskal + UnionFind</div>
          </div>
          <label class="switch"><input type="checkbox" id="tgMst" ${state.showMst?'checked':''}/><span class="slider"></span></label>
        </div>
        <div style="display:flex;align-items:baseline;gap:10px;margin-top:12px">
          <span class="cost-big">${fmtNum(t.mst.total)}</span>
          <span class="sec-sub">total cost · ${t.mst.edges.length} links</span>
        </div>
        <div class="small-note" style="margin-top:8px">Spanning forest over ${t.mst.components} component${t.mst.components>1?'s':''}.</div>
      </div>

      <div class="card">
        <div class="toggle-row">
          <div>
            <div style="font-weight:600;font-size:13px">Network partitions</div>
            <div class="sec-sub" style="margin-top:3px">partitions() · DFS components</div>
          </div>
          <label class="switch"><input type="checkbox" id="tgParts" ${state.showParts?'checked':''}/><span class="slider"></span></label>
        </div>
        <div style="margin-top:8px">${partHtml}</div>
      </div>

      <div class="card">
        <div style="font-weight:600;font-size:13px">Forwarding loop detection</div>
        <div class="sec-sub" style="margin-top:3px">topology_service.find_loops()</div>
        ${t.findLoops.found
          ? `<div class="c-red" style="font-size:11.5px;margin-top:10px">⚠ Loop detected for: ${esc(t.findLoops.nodes.join(', '))}</div>`
          : `<div class="c-green" style="font-size:11.5px;margin-top:10px">✓ find_loops() → False (no forwarding loops)</div>`}
        <div class="small-note" style="margin-top:7px">Checks next-hop forwarding graphs built from Dijkstra; non-negative shortest-path trees are acyclic.</div>
      </div>

      <div class="card">
        <div class="toggle-row">
          <div>
            <div style="font-weight:600;font-size:13px">Directed-link cycles</div>
            <div class="sec-sub" style="margin-top:3px">cycle_detection.has_cycle() · Stack DFS</div>
          </div>
          <label class="switch"><input type="checkbox" id="tgDirCyc" ${state.showDirCycles?'checked':''}/><span class="slider"></span></label>
        </div>
        ${t.directedCycle.hasCycle
          ? `<div class="c-amber" style="font-size:11.5px;margin-top:10px">⚠ has_cycle(directed_only) → True</div>
             <div class="chip-row">${t.directedCycle.overlayNodes.map(n => `<span class="chip red">${esc(n)}</span>`).join('')}</div>
             <div class="small-note" style="margin-top:7px">Backend returns boolean only; canvas highlights strongly connected directed links.</div>`
          : `<div class="c-green" style="font-size:11.5px;margin-top:10px">✓ has_cycle(directed_only) → False</div>`}
      </div>
    `;

    document.getElementById('tgMst').onchange = e => { state.showMst = e.target.checked; renderCanvas(); };
    document.getElementById('tgParts').onchange = e => { state.showParts = e.target.checked; renderCanvas(); };
    document.getElementById('tgDirCyc').onchange = e => { state.showDirCycles = e.target.checked; renderCanvas(); };
  }

  else if (state.tab === 'bench') {
    const items = state.bench.items;
    const keys = Object.keys(items);
    const cur = items[state.benchActive] || items[keys[0]];
    const chartSvg = buildBenchSvg(cur);

    const tblRows = cur.rows.map(r => {
      const delta = (r.ratio !== null && r.theory !== null) ? (r.ratio - r.theory) : null;
      const dStr = delta === null ? '—' : `${delta >= 0 ? '+' : ''}${delta.toFixed(2)}`;
      const dCls = delta === null ? 'c-muted' : (Math.abs(delta) <= 0.25 ? 'c-green' : 'c-amber');
      return `<tr>
        <td class="c-muted">${r.n.toLocaleString()}</td>
        <td class="r c-white">${r.ms.toFixed(2)}</td>
        <td class="r ${r.ratio!==null?'c-white':'c-muted'}">${r.ratio!==null?r.ratio.toFixed(2):'—'}</td>
        <td class="r ${dCls}">${dStr}</td>
      </tr>`;
    }).join('');

    body.innerHTML = `
      <div>
        <div class="sec-hdr">
          <span>Doubling ratio</span>
          <span class="sec-sub">${esc(state.bench.source)}</span>
        </div>
        <div class="bench-pills" style="margin:10px 0">
          ${keys.map(k => `
            <button class="bpill ${k===cur.key?'active':''}" data-b="${esc(k)}" type="button">
              <span class="bdot" style="background:${items[k].color}"></span>${esc(items[k].label.split(' ')[0])}
            </button>
          `).join('')}
        </div>
        ${chartSvg}
        <div class="small-note" style="margin-top:8px">Solid: live Python measurement. Dashed: theoretical ratio for ${esc(cur.theoryLabel)}.</div>
      </div>

      <button class="btn-ghost" id="rerunBenchBtn" style="width:100%" type="button" ${state.benchRunning?'disabled':''}>
        ${state.benchRunning ? 'Running Python benchmarks...' : '↻ Re-run Benchmarks'}
      </button>

      <div class="divider"></div>

      <div>
        <div class="sec-hdr" style="margin-bottom:8px"><span>${esc(cur.label)}</span><span class="sec-sub">${esc(cur.subtitle)}</span></div>
        <table class="tbl">
          <thead><tr><th>N</th><th class="r">T(N) ms</th><th class="r">Ratio</th><th class="r">Δ theory</th></tr></thead>
          <tbody>${tblRows}</tbody>
        </table>
      </div>

      <div class="divider"></div>

      <div>
        <div class="sec-hdr" style="margin-bottom:8px"><span>Summary</span></div>
        <table class="tbl">
          <thead><tr><th>Structure / Algo</th><th>Theory</th><th class="r">Mean ratio</th></tr></thead>
          <tbody>
            ${keys.map(k => {
              const it = items[k];
              return `<tr>
                <td class="c-white">${esc(it.label.split(' ')[0])}</td>
                <td class="c-muted">${esc(it.theoryLabel.split(' ')[0])}</td>
                <td class="r"><b class="c-white">${it.meanRatio !== null ? it.meanRatio.toFixed(2) : '—'}</b> <span class="c-muted">/ ${it.theoryMean !== null ? it.theoryMean.toFixed(2) : '—'}</span></td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;

    body.querySelectorAll('.bpill').forEach(btn => {
      btn.onclick = () => { state.benchActive = btn.dataset.b; renderSidebar(); };
    });
    document.getElementById('rerunBenchBtn').onclick = rerunBenchmarks;
  }
}

function fmtTick(n) {
  if (n >= 1000) return (n % 1000 === 0 ? (n / 1000) + 'k' : (n / 1000).toFixed(1) + 'k');
  return String(n);
}

function buildBenchSvg(series) {
  const sizes = series.sizes;
  const maxIdx = Math.max(1, sizes.length - 1);
  const xPos = idx => 34 + (idx / maxIdx) * 242;

  const isQuad = series.theoryMean !== null && series.theoryMean > 3.0;
  const yMin = 0.5;
  const yMax = isQuad ? 4.8 : 2.8;
  const ySteps = isQuad ? [1.0, 2.0, 3.0, 4.0, 4.5] : [0.5, 1.0, 1.5, 2.0, 2.5];
  const yPos = v => {
    const c = Math.max(yMin, Math.min(yMax, v));
    return 144 - ((c - yMin) / (yMax - yMin)) * 124;
  };

  let grid = '';
  for (const gv of ySteps) {
    const y = yPos(gv);
    grid += `<line x1="30" y1="${y.toFixed(1)}" x2="280" y2="${y.toFixed(1)}" stroke="#161d27" stroke-width="1"/>`;
    grid += `<text x="24" y="${(y + 3).toFixed(1)}" fill="#5f6875" font-size="9" font-family="JetBrains Mono,monospace" text-anchor="end">${gv.toFixed(1)}</text>`;
  }
  const xl = sizes.map((sz, i) => `<text x="${xPos(i).toFixed(1)}" y="161" fill="#5f6875" font-size="9" font-family="JetBrains Mono,monospace" text-anchor="middle">${fmtTick(sz)}</text>`).join('');

  const measPts = [];
  const thPts = [];
  series.rows.forEach((r, i) => {
    if (r.ratio !== null) measPts.push({ x: xPos(i), y: yPos(r.ratio), v: r.ratio });
    if (r.theory !== null) thPts.push({ x: xPos(i), y: yPos(r.theory) });
  });

  const thD = thPts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const mD = measPts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const dots = measPts.map(p => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.4" fill="#0a0d12" stroke="${series.color}" stroke-width="1.9"><title>${p.v.toFixed(2)}</title></circle>`).join('');

  return `<svg viewBox="0 0 292 170" width="100%" style="display:block;overflow:visible">${grid}${xl}
    ${thD ? `<path d="${thD}" fill="none" stroke="${series.color}" stroke-width="1.3" stroke-dasharray="4 3" opacity="0.58"/>` : ''}
    ${mD ? `<path d="${mD}" fill="none" stroke="${series.color}" stroke-width="2.1"/>` : ''}
    ${dots}
  </svg>`;
}

/* SVG Canvas */
const svg = document.getElementById('netSvg');
const viewport = document.getElementById('viewport');
const edgeLayer = document.getElementById('edgeLayer');
const nodeLayer = document.getElementById('nodeLayer');

function el(tag, attrs = {}) {
  const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
}
function clipPt(ax, ay, bx, by, r) {
  const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1;
  return { x: ax + (dx / len) * r, y: ay + (dy / len) * r };
}
function routerSvgIcon(color) {
  return `<g stroke="${color}" fill="none" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" transform="translate(-10,-10)">
    <rect x="2" y="11" width="16" height="6" rx="1.6"/>
    <circle cx="6" cy="14" r="0.8" fill="${color}" stroke="none"/>
    <circle cx="9.2" cy="14" r="0.8" fill="${color}" stroke="none"/>
    <line x1="13.5" y1="11" x2="13.5" y2="7"/>
    <path d="M10.4 5.3A4.5 4.5 0 0 1 16.6 5.3"/>
    <path d="M8.3 3.2A7.5 7.5 0 0 1 18.7 3.2" opacity="0.72"/>
  </g>`;
}
function switchSvgIcon(color) {
  return `<g stroke="${color}" fill="none" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" transform="translate(-9.5,-9.5)">
    <rect x="7" y="2" width="5" height="4" rx="0.9"/>
    <rect x="1.5" y="13" width="5" height="4" rx="0.9"/>
    <rect x="12.5" y="13" width="5" height="4" rx="0.9"/>
    <path d="M9.5 6V9.5M4 13V9.5H15V13"/>
  </g>`;
}

function renderCanvas() {
  const topo = getTopo();
  const r = state.routeResult;
  const path = (state.showPath && r && r.path) ? r.path : [];
  const pathPairs = new Set();
  for (let i = 0; i < path.length - 1; i++) pathPairs.add(`${path[i]}->${path[i+1]}`);
  const pathNodes = new Set(path);

  const mstSet = new Set();
  if (state.showMst) topo.topology.mst.edges.forEach(([u, v]) => mstSet.add(pairKey(u, v)));

  const partCol = {};
  if (state.showParts) {
    topo.topology.partitions.forEach((grp, i) => grp.forEach(nm => { partCol[nm] = PART_COLORS[i % PART_COLORS.length]; }));
  }

  const cycEdges = new Set(), cycNodes = new Set();
  if (state.showDirCycles && topo.topology.directedCycle.hasCycle) {
    topo.topology.directedCycle.overlayEdges.forEach(([u, v]) => cycEdges.add(`${u}->${v}`));
    topo.topology.directedCycle.overlayNodes.forEach(n => cycNodes.add(n));
  }

  const { counts: qCounts, activeNodes: simActiveNodes } = getActiveQueuesFromSim();

  const pill = document.getElementById('canvasPill');
  if (path.length) {
    const algoLbl = r.algorithm === 'dijkstra' ? 'Dijkstra' : 'BFS';
    const metricLbl = r.algorithm === 'dijkstra' ? `cost ${fmtNum(r.total_cost)}` : `${r.hops} hops`;
    pill.innerHTML = `<span class="cdot"></span><span class="cpath">${esc(path.join(' → '))}</span><span class="csep">·</span><span class="calgo">${algoLbl}</span><span class="csep">·</span><span class="ccost">${metricLbl}</span>`;
  } else if (!state.showPath && r && r.path && r.path.length) {
    pill.innerHTML = `<span class="cdot" style="background:#64748b;box-shadow:none"></span><span>${esc(topo.label)}</span><span class="csep">·</span><span class="calgo">path hidden</span>`;
  } else {
    pill.innerHTML = `<span class="cdot" style="background:#64748b;box-shadow:none"></span><span>${esc(topo.label)}</span><span class="csep">·</span><span class="calgo">no route</span>`;
  }

  edgeLayer.innerHTML = '';
  for (const l of topo.links) {
    const uPos = state.nodePos[l.source], vPos = state.nodePos[l.target];
    if (!uPos || !vPos) continue;

    const isPath = pathPairs.has(`${l.source}->${l.target}`) || (!l.directed && pathPairs.has(`${l.target}->${l.source}`));
    const isMst = state.showMst && mstSet.has(pairKey(l.source, l.target));
    const isCyc = state.showDirCycles && l.directed && cycEdges.has(`${l.source}->${l.target}`);

    let stroke = '#3c4352', sw = 1.4, mk = l.directed ? 'url(#arrG)' : '', flt = '';
    let pillBg = '#0d1117', pillBd = '#252c38', pillTx = '#a3aab7';

    if (isMst) { stroke = '#06b6d4'; sw = 2.6; flt = 'url(#glowCy)'; if (l.directed) mk = 'url(#arrC)'; pillBg = '#062028'; pillBd = '#0891b2'; pillTx = '#22d3ee'; }
    if (isCyc) { stroke = '#ef4444'; sw = 2.6; flt = 'url(#glowRd)'; if (l.directed) mk = 'url(#arrR)'; pillBg = '#240c0c'; pillBd = '#991b1b'; pillTx = '#f87171'; }
    if (isPath) { stroke = '#10b981'; sw = 3.0; flt = 'url(#glowEm)'; if (l.directed) mk = 'url(#arrE)'; pillBg = '#062118'; pillBd = '#059669'; pillTx = '#34d399'; }

    const p1 = clipPt(uPos.x, uPos.y, vPos.x, vPos.y, 27);
    const p2 = clipPt(vPos.x, vPos.y, uPos.x, uPos.y, l.directed ? 33 : 27);
    const dStr = `M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} L ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;

    const line = el('path', { d: dStr, fill: 'none', stroke, 'stroke-width': sw, 'stroke-linecap': 'round' });
    if (mk) line.setAttribute('marker-end', mk);
    if (flt) line.setAttribute('filter', flt);
    edgeLayer.appendChild(line);

    if (isPath) {
      edgeLayer.appendChild(el('path', { d: dStr, fill: 'none', stroke: '#6ee7b7', 'stroke-width': 1.2, 'stroke-opacity': 0.85, class: 'flow-line' }));
    }

    if (state.showLabels) {
      const mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
      const txt = `cost: ${fmtNum(l.cost)}`;
      const w = Math.max(48, txt.length * 6.5 + 12), h = 21;
      edgeLayer.appendChild(el('rect', { x: mx - w / 2, y: my - h / 2, width: w, height: h, rx: 4, fill: pillBg, stroke: pillBd, 'stroke-width': 1 }));
      const t = el('text', { x: mx, y: my + 3.6, fill: pillTx, 'font-size': 10.5, 'font-family': 'JetBrains Mono,monospace', 'font-weight': isPath ? 600 : 500, 'text-anchor': 'middle' });
      t.textContent = txt;
      edgeLayer.appendChild(t);
    }
  }

  nodeLayer.innerHTML = '';
  for (const d of topo.devices) {
    const pos = state.nodePos[d.name];
    if (!pos) continue;
    const isPath = pathNodes.has(d.name);
    const isSource = path.length > 0 && path[0] === d.name;
    const isCyc = state.showDirCycles && cycNodes.has(d.name);
    const pCol = state.showParts ? partCol[d.name] : null;
    const isSim = simActiveNodes.has(d.name);

    let stroke = pCol || '#3d4554', fill = '#0b0e14', ic = pCol || '#9ca3af', sw = pCol ? 2.1 : 1.4, flt = '';
    if (isCyc) { stroke = '#ef4444'; fill = '#220b0b'; ic = '#f87171'; sw = 2.2; flt = 'url(#glowRd)'; }
    if (isPath) { stroke = '#10b981'; fill = '#061f18'; ic = '#34d399'; sw = 2.4; flt = 'url(#glowEm)'; }

    const grp = el('g', { class: 'node-g', transform: `translate(${pos.x.toFixed(1)},${pos.y.toFixed(1)})` });

    if (isSource || isSim) {
      grp.appendChild(el('circle', { r: 34, fill: 'none', stroke: '#3b82f6', 'stroke-width': 1.9, 'stroke-opacity': 0.95 }));
    } else if (isPath) {
      grp.appendChild(el('circle', { r: 32, fill: 'none', stroke: '#10b981', 'stroke-width': 1.0, 'stroke-opacity': 0.25 }));
    }

    if (d.type === 'SWITCH') {
      const box = el('rect', { x: -24, y: -24, width: 48, height: 48, rx: 10, fill, stroke, 'stroke-width': sw });
      if (flt) box.setAttribute('filter', flt);
      grp.appendChild(box);
      grp.insertAdjacentHTML('beforeend', switchSvgIcon(ic));
    } else {
      const cir = el('circle', { r: 25, fill, stroke, 'stroke-width': sw });
      if (flt) cir.setAttribute('filter', flt);
      grp.appendChild(cir);
      grp.insertAdjacentHTML('beforeend', routerSvgIcon(ic));
    }

    const qlen = qCounts[d.name] || 0;
    if (qlen > 0) {
      const qt = `P: ${qlen}`, qw = Math.max(36, qt.length * 7 + 10);
      grp.appendChild(el('rect', { x: 16, y: -33, width: qw, height: 19, rx: 9.5, fill: '#2563eb', stroke: '#60a5fa', 'stroke-width': 0.9 }));
      const qtx = el('text', { x: 16 + qw / 2, y: -20, fill: '#fff', 'font-size': 10, 'font-family': 'JetBrains Mono,monospace', 'font-weight': 700, 'text-anchor': 'middle' });
      qtx.textContent = qt;
      grp.appendChild(qtx);
    }

    const nameTx = el('text', { y: 42, fill: '#f3f6fa', 'font-size': 12, 'font-family': 'Inter,sans-serif', 'font-weight': 700, 'text-anchor': 'middle' });
    nameTx.textContent = d.name; grp.appendChild(nameTx);

    const typeTx = el('text', { y: 55, fill: '#6b7280', 'font-size': 9.2, 'font-family': 'JetBrains Mono,monospace', 'text-anchor': 'middle' });
    typeTx.textContent = d.type; grp.appendChild(typeTx);

    let moved = false;
    grp.addEventListener('pointerdown', ev => {
      ev.stopPropagation();
      moved = false;
      const startPt = toWorld(ev.clientX, ev.clientY);
      const offX = startPt.x - pos.x, offY = startPt.y - pos.y;
      const onMove = mv => {
        moved = true;
        const p = toWorld(mv.clientX, mv.clientY);
        state.nodePos[d.name] = { x: p.x - offX, y: p.y - offY };
        renderCanvas();
      };
      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        if (!moved) loadRoutingTable(d.name);
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
    });

    nodeLayer.appendChild(grp);
  }
}

function applyTf() {
  viewport.setAttribute('transform', `translate(${state.tx.toFixed(1)},${state.ty.toFixed(1)}) scale(${state.scale.toFixed(3)})`);
  document.getElementById('zoomPct').textContent = `${Math.round(state.scale * 100)}%`;
}
function toWorld(cx, cy) {
  const rc = svg.getBoundingClientRect();
  return { x: (cx - rc.left - state.tx) / state.scale, y: (cy - rc.top - state.ty) / state.scale };
}
function fitView() {
  const rc = svg.getBoundingClientRect();
  const W = rc.width || 900, H = rc.height || 520;
  const pts = Object.values(state.nodePos);
  if (!pts.length) return;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const p of pts) {
    minX = Math.min(minX, p.x - 58); maxX = Math.max(maxX, p.x + 58);
    minY = Math.min(minY, p.y - 58); maxY = Math.max(maxY, p.y + 72);
  }
  const bw = Math.max(maxX - minX, 200), bh = Math.max(maxY - minY, 200);
  state.scale = Math.max(0.35, Math.min((W - 140) / bw, (H - 120) / bh, 1.08));
  state.tx = W / 2 - ((minX + maxX) / 2) * state.scale + 10;
  state.ty = H / 2 - ((minY + maxY) / 2) * state.scale + 6;
  applyTf();
}

let panning = false, panX = 0, panY = 0;
svg.addEventListener('pointerdown', ev => {
  panning = true; panX = ev.clientX - state.tx; panY = ev.clientY - state.ty;
  svg.classList.add('panning');
});
window.addEventListener('pointermove', ev => {
  if (!panning) return;
  state.tx = ev.clientX - panX; state.ty = ev.clientY - panY; applyTf();
});
window.addEventListener('pointerup', () => { panning = false; svg.classList.remove('panning'); });
svg.addEventListener('wheel', ev => {
  ev.preventDefault();
  const rc = svg.getBoundingClientRect();
  const mx = ev.clientX - rc.left, my = ev.clientY - rc.top;
  const ns = Math.min(2.6, Math.max(0.32, state.scale * (ev.deltaY < 0 ? 1.12 : 0.89)));
  state.tx = mx - (mx - state.tx) * (ns / state.scale);
  state.ty = my - (my - state.ty) * (ns / state.scale);
  state.scale = ns; applyTf();
}, { passive: false });

document.getElementById('zIn').onclick = () => {
  const rc = svg.getBoundingClientRect(), mx = rc.width / 2, my = rc.height / 2;
  const ns = Math.min(2.6, state.scale * 1.18);
  state.tx = mx - (mx - state.tx) * (ns / state.scale); state.ty = my - (my - state.ty) * (ns / state.scale);
  state.scale = ns; applyTf();
};
document.getElementById('zOut').onclick = () => {
  const rc = svg.getBoundingClientRect(), mx = rc.width / 2, my = rc.height / 2;
  const ns = Math.max(0.32, state.scale * 0.84);
  state.tx = mx - (mx - state.tx) * (ns / state.scale); state.ty = my - (my - state.ty) * (ns / state.scale);
  state.scale = ns; applyTf();
};
document.getElementById('zFit').onclick = fitView;
document.getElementById('zLbl').onclick = e => {
  state.showLabels = !state.showLabels;
  e.currentTarget.classList.toggle('active', state.showLabels);
  renderCanvas();
};
document.getElementById('zPath').onclick = e => {
  state.showPath = !state.showPath;
  e.currentTarget.classList.toggle('active', state.showPath);
  renderCanvas();
};

document.getElementById('inspHdr').onclick = () => {
  state.inspOpen = !state.inspOpen;
  document.getElementById('inspector').classList.toggle('collapsed', !state.inspOpen);
  document.getElementById('inspChev').textContent = state.inspOpen ? '⌄' : '⌃';
  setTimeout(fitView, 160);
};

function activateTopology(key) {
  if (state.simTimer) { clearInterval(state.simTimer); state.simTimer = null; }
  state.topoKey = key;
  const topo = getTopo();
  const names = topo.devices.map(d => d.name);
  const routers = topo.devices.filter(d => d.type === 'ROUTER').map(d => d.name);

  state.src = names.includes('R1') ? 'R1' : names[0];
  state.dst = names.includes('R5') ? 'R5' : (names[Math.min(names.length - 1, 2)] || names[0]);
  state.pktSrc = state.src;
  state.pktDst = names[names.length - 1] || state.src;
  state.pktBatch = [];
  state.simData = null;
  state.simCursor = 0;
  state.simError = '';
  state.tableRouter = routers[0] || '';
  state.tableNotice = '';
  state.algo = 'dijkstra';
  state.routeResult = topo.routes ? topo.routes[`${state.src}||${state.dst}||dijkstra`] : null;

  initPositions(topo);
  renderTopBar();
  renderSidebar();
  renderCanvas();
  fitView();

  if (state.routeResult) {
    setInspector(
      'GET',
      `/api/route?topo=${encodeURIComponent(key)}&src=${encodeURIComponent(state.src)}&dst=${encodeURIComponent(state.dst)}&algo=dijkstra`,
      200,
      state.routeResult.ms,
      state.routeResult,
    );
  } else {
    computeRoute();
  }
}

/* Upload .txt directly through backend.service.network_service.load_network */
document.getElementById('uploadBtn').onclick = () => document.getElementById('fileInput').click();
document.getElementById('fileInput').onchange = ev => {
  const file = ev.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = async () => {
    const text = String(reader.result || '');
    const urlPath = '/api/upload';
    try {
      const resp = await fetch(`${BOOT.apiBase}${urlPath}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: file.name, text }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        showToast(data.error || 'Invalid network file');
        setInspector('POST', urlPath, resp.status, 0, data);
        return;
      }
      state.topos[file.name] = data.topology;
      activateTopology(file.name);
      setInspector('POST', urlPath, 200, data.ms, {
        filename: file.name,
        devices: data.topology.devices.length,
        links: data.topology.links.length,
      });
      showToast(`Loaded ${file.name} via load_network()`, true);
    } catch (_) {
      showToast('Local Python API unreachable.');
    }
    ev.target.value = '';
  };
  reader.readAsText(file);
};

document.getElementById('topoSelect').onchange = e => activateTopology(e.target.value);
document.querySelectorAll('.nav-tab').forEach(btn => {
  btn.onclick = () => { state.tab = btn.dataset.tab; renderSidebar(); };
});
window.addEventListener('resize', fitView);

activateTopology(BOOT.defaultTopo);
</script>
</body>
</html>
"""

payload = json.dumps(BOOTSTRAP).replace("</", "<\\/")
components.html(APP_HTML.replace("__BOOTSTRAP_DATA__", payload), height=900, scrolling=False)
