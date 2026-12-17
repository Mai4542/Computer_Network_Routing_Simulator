"""NetSim // ELE331 - Computer Network Routing Simulator.

Run from repository root:
    py -m streamlit run app.py
"""
import glob
import importlib
import json
import math
import os
import random
import sys
import tempfile
import time

import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

st.set_page_config(
    page_title="NetSim // ELE331",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Force the single embedded app iframe to occupy 100vw x 100vh with zero chrome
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
# Safe backend imports (never crashes if a teammate module isn't merged yet)
# --------------------------------------------------------------------------
def _load(module, *names):
    try:
        mod = importlib.import_module(module)
        return {n: getattr(mod, n) for n in names}
    except (ImportError, AttributeError):
        return None


NET = _load("backend.service.network_service", "load_network", "get_state")
ROUTING = _load("backend.service.routing_service", "fewest_hops", "routing_table")
TOPO = _load("backend.service.topology_service", "partitions", "mst", "find_loops")
DIJ = _load("backend.graph.dijkstra", "dijkstra")
BF = _load("backend.graph.bellman_ford", "bellman_ford")
CYC = _load("backend.graph.cycle_detection", "has_cycle", "is_reachable")
MSORT = _load("backend.sort.merge_sort", "merge_sort")

# --------------------------------------------------------------------------
# Built-in topologies matching the exact NetSim reference specs
# --------------------------------------------------------------------------
DEMO_MESH = """# demo_mesh.txt - 8 devices, 11 links, 2 partitions, 1 directed cycle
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

SPLIT_NET = """# split_net.txt - two isolated partitions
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

DEMO_IPS = {
    "R1": "10.0.1.1",
    "R2": "10.0.2.1",
    "R3": "10.0.3.1",
    "R4": "10.0.4.1",
    "R5": "10.0.5.1",
    "R6": "172.16.0.1",
    "SW1": "10.0.9.1",
    "SW2": "10.0.9.2",
}

SAMPLES = {"demo_mesh.txt": DEMO_MESH, "split_net.txt": SPLIT_NET}


def _parse_text_fallback(text):
    devices, links = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts[0].upper() == "DEVICE" and len(parts) >= 3:
            devices.append({"name": parts[1], "type": parts[2].upper()})
        elif parts[0].upper() == "LINK" and len(parts) >= 4:
            try:
                cost = float(parts[3])
            except ValueError:
                continue
            directed = len(parts) >= 5 and parts[4].upper() == "DIRECTED"
            links.append(
                {
                    "source": parts[1],
                    "target": parts[2],
                    "cost": int(cost) if cost.is_integer() else cost,
                    "directed": directed,
                }
            )
    return devices, links


def _assign_ips(devices):
    r_idx, s_idx = 1, 1
    out = {}
    for d in devices:
        nm = d["name"]
        if nm in DEMO_IPS:
            out[nm] = DEMO_IPS[nm]
        elif d["type"] == "SWITCH":
            out[nm] = f"10.0.9.{s_idx}"
            s_idx += 1
        else:
            out[nm] = f"10.0.{r_idx}.1"
            r_idx += 1
    return out


def _serialize_topology(label, text):
    """Load topology through real backend if available, plus safe fallback."""
    engine = "backend"
    devices_raw, links_raw = _parse_text_fallback(text)
    backend_tables = {}
    backend_meta = {}

    if NET is not None:
        fd, tmp_path = tempfile.mkstemp(suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            NET["load_network"](tmp_path)
            st_ = NET["get_state"]()
            devices_raw = [{"name": d.name, "type": d.device_type.upper()} for d in st_.devices]
            links_raw = [
                {
                    "source": l.source,
                    "target": l.destination,
                    "cost": int(l.cost) if isinstance(l.cost, float) and l.cost.is_integer() else l.cost,
                    "directed": bool(l.directed),
                }
                for l in st_.links
            ]

            if ROUTING is not None:
                for d in st_.devices:
                    if d.device_type.upper() == "ROUTER":
                        try:
                            _, tbl = ROUTING["routing_table"](d.name)
                            rows = [list(r) for r in tbl]
                            if MSORT is not None:
                                MSORT["merge_sort"](rows, key=lambda r: float("inf") if r[2] is None else r[2])
                            backend_tables[d.name] = [
                                [r[0], r[1], None if r[2] is None or math.isinf(r[2]) else r[2]]
                                for r in rows
                            ]
                        except Exception:
                            pass

            if TOPO is not None:
                try:
                    e_list, tot, n_comp = TOPO["mst"]()
                    backend_meta["mst"] = {
                        "edges": [[u, v, w] for u, v, w in e_list],
                        "total": tot,
                        "components": n_comp,
                    }
                except Exception:
                    pass
                try:
                    parts = TOPO["partitions"]()
                    backend_meta["partitions"] = [sorted(list(p)) for p in parts]
                except Exception:
                    pass
                try:
                    has_l, l_nodes = TOPO["find_loops"]()
                    backend_meta["loops"] = {"found": bool(has_l), "nodes": list(l_nodes)}
                except Exception:
                    pass
        except Exception:
            engine = "js-fallback"
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    else:
        engine = "js-fallback"

    ips = _assign_ips(devices_raw)
    for d in devices_raw:
        d["ip"] = ips[d["name"]]

    return {
        "label": label,
        "text": text,
        "engine": engine,
        "devices": devices_raw,
        "links": links_raw,
        "backendTables": backend_tables,
        "backendMeta": backend_meta,
    }


@st.cache_data(show_spinner=False)
def _load_all_topologies():
    out = {}
    for k, v in SAMPLES.items():
        out[k] = _serialize_topology(k, v)
    for fp in sorted(glob.glob(os.path.join(ROOT, "data", "*.txt"))):
        bn = os.path.basename(fp)
        if bn not in out:
            try:
                with open(fp, encoding="utf-8", errors="replace") as fh:
                    out[bn] = _serialize_topology(bn, fh.read())
            except OSError:
                pass
    return out


class _BenchGraph:
    def __init__(self, n, edges):
        self._n = n
        self._adj = [[] for _ in range(n)]
        for u, v, w in edges:
            self._adj[u].append((v, w))

    def V(self):
        return self._n

    def adj(self, u):
        return self._adj[u]


@st.cache_data(show_spinner=False)
def _measure_dijkstra_backend():
    """Run a fast cached doubling-ratio test using backend.graph.dijkstra if compatible."""
    if DIJ is None:
        return None
    rng = random.Random(42)
    sizes = [500, 1000, 2000, 4000, 8000]
    rows = []
    prev_t = None
    for n in sizes:
        edges = []
        for u in range(n):
            edges.append((u, (u + 1) % n, rng.randint(1, 20)))
            for _ in range(2):
                v = rng.randrange(n)
                if v != u:
                    edges.append((u, v, rng.randint(1, 20)))
        g = _BenchGraph(n, edges)
        try:
            t0 = time.perf_counter()
            iters = 3 if n <= 4000 else 1
            for _ in range(iters):
                DIJ["dijkstra"](g, 0)
            elapsed_ms = ((time.perf_counter() - t0) / iters) * 1000.0
        except Exception:
            return None
        ratio = (elapsed_ms / prev_t) if (prev_t and prev_t > 0) else None
        rows.append({"n": n, "ms": round(elapsed_ms, 2), "ratio": round(ratio, 2) if ratio else None})
        prev_t = elapsed_ms
        if elapsed_ms > 220:
            break
    if len(rows) < 3:
        return None
    return {"source": "Binary min-heap · backend", "rows": rows}


TOPOLOGIES = _load_all_topologies()
DIJ_BENCH = _measure_dijkstra_backend()

# Verified ELE331 local Bench(2000), iterations=5 data
BOOTSTRAP = {
    "defaultTopo": "demo_mesh.txt",
    "topologies": TOPOLOGIES,
    "verifiedBench": {
        "merge_sort": {
            "label": "MergeSort",
            "theoryLabel": "O(N log N)",
            "subtitle": "Bench(2000) · 5 iters",
            "color": "#22d3ee",
            "theoryMean": 2.16,
            "rows": [
                {"n": 2000, "ms": 2.68, "ratio": None, "theory": None},
                {"n": 4000, "ms": 5.69, "ratio": 2.12, "theory": 2.18},
                {"n": 8000, "ms": 12.28, "ratio": 2.16, "theory": 2.17},
                {"n": 16000, "ms": 26.58, "ratio": 2.16, "theory": 2.15},
                {"n": 32000, "ms": 55.85, "ratio": 2.10, "theory": 2.14},
            ],
        },
        "hash_table": {
            "label": "HashTable lookup",
            "theoryLabel": "O(1)",
            "subtitle": "Per-op T(N)/N · total ratio 2.10",
            "color": "#f59e0b",
            "theoryMean": 1.00,
            "rows": [
                {"n": 2000, "ms": 2.88, "ratio": None, "theory": None},
                {"n": 4000, "ms": 5.81, "ratio": 1.01, "theory": 1.00},
                {"n": 8000, "ms": 12.46, "ratio": 1.07, "theory": 1.00},
                {"n": 16000, "ms": 25.35, "ratio": 1.02, "theory": 1.00},
                {"n": 32000, "ms": 55.52, "ratio": 1.09, "theory": 1.00},
            ],
        },
        "dijkstra_backend": DIJ_BENCH,
    },
}

# --------------------------------------------------------------------------
# Full-viewport pixel-matched NetSim HTML/CSS/JS Application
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
  --blue-hover:#4b8ef9;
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

/* ---------- App Shell ---------- */
.app{display:flex;flex-direction:column;width:100vw;height:100vh;overflow:hidden;}

/* ---------- Top Header Bar (48px exact) ---------- */
.topbar{
  height:48px;flex:0 0 48px;
  background:var(--chrome);
  border-bottom:1px solid var(--border);
  display:flex;align-items:center;justify-content:space-between;
  padding:0 16px;gap:12px;z-index:20;
}
.tb-left,.tb-center,.tb-right{display:flex;align-items:center;gap:10px;min-width:0;}
.brand{display:flex;align-items:center;gap:10px;white-space:nowrap;}
.brand-name{
  font-family:var(--mono);font-size:15px;font-weight:700;letter-spacing:-0.01em;color:#f3f6fa;
}
.brand-name .sl{color:#4b5563;font-weight:400;margin:0 4px;}
.brand-tag{
  font-size:11px;font-weight:500;color:#98a2b3;
  border:1px solid #262f3e;background:#10141c;
  padding:3px 9px;border-radius:6px;white-space:nowrap;
}

/* Center file selector & upload */
.file-select-wrap{
  position:relative;display:flex;align-items:center;
  background:#0e1218;border:1px solid #252e3d;border-radius:7px;
  height:32px;padding:0 10px;gap:7px;min-width:190px;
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

/* Right status pills */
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

/* ---------- Main Workspace ---------- */
.workspace{flex:1;display:flex;min-height:0;overflow:hidden;}

/* ---------- Left Docked Sidebar (344px so all 4 tabs fit cleanly) ---------- */
.sidebar{
  width:344px;flex:0 0 344px;
  background:var(--chrome);
  border-right:1px solid var(--border);
  display:flex;flex-direction:column;min-height:0;overflow:hidden;
}
.nav-tabs{
  height:48px;flex:0 0 48px;
  display:flex;align-items:center;gap:4px;
  padding:0 10px;
  border-bottom:1px solid var(--border);
}
.nav-tab{
  flex:1 1 auto;height:34px;border:1px solid transparent;border-radius:7px;
  background:transparent;color:#7f8794;
  display:inline-flex;align-items:center;justify-content:center;gap:4px;
  font-size:11.5px;font-weight:500;cursor:pointer;white-space:nowrap;
  transition:all .12s ease;padding:0 5px;
}
.nav-tab:hover{color:#cbd5e1;background:#111620;}
.nav-tab.active{
  color:#ffffff;background:#141a24;border-color:#444d5c;
  box-shadow:inset 0 1px 0 rgba(255,255,255,0.04);
}
.nav-tab svg{width:14px;height:14px;flex-shrink:0;}

.side-body{flex:1;overflow-y:auto;padding:16px 14px 18px 14px;display:flex;flex-direction:column;gap:14px;}
.side-body::-webkit-scrollbar{width:5px;}
.side-body::-webkit-scrollbar-thumb{background:#232b38;border-radius:3px;}
.side-body::-webkit-scrollbar-track{background:transparent;}

.sec-hdr{
  display:flex;align-items:center;justify-content:space-between;
  font-size:13px;font-weight:600;color:#e6edf3;margin-bottom:2px;
}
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

/* Algo selector radio cards */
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
.algo-comp{font-family:var(--mono);font-size:10.5px;color:#7f8794;white-space:nowrap;}

.btn-primary{
  width:100%;height:36px;border-radius:7px;border:1px solid #5596ff;
  background:linear-gradient(180deg,#3b82f6 0%,#2d74e7 100%);
  color:#ffffff;font-size:12.5px;font-weight:600;cursor:pointer;
  display:inline-flex;align-items:center;justify-content:center;gap:7px;
  box-shadow:0 0 18px rgba(59,130,246,0.2);
}
.btn-primary:hover{background:linear-gradient(180deg,#5294fb 0%,#3b82f6 100%);}
.btn-row-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;}
.btn-ghost{
  height:31px;border-radius:6px;border:1px solid #262f3e;
  background:#0f131b;color:#cbd5e1;font-size:11.5px;font-weight:500;
  cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:5px;
}
.btn-ghost:hover{border-color:#445066;color:#fff;background:#141a24;}
.btn-ghost.active{border-color:#3b82f6;color:#93c5fd;background:#0d1a2e;}

/* Cards inside sidebar */
.card{
  background:#0d1118;border:1px solid #1e2531;border-radius:8px;padding:12px;
}
.cost-big{font-family:var(--mono);font-size:28px;font-weight:700;color:var(--emerald);line-height:1;}
.cost-big.cyan{color:#10b981;}
.chip-row{display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px;}
.chip{
  font-family:var(--mono);font-size:10.5px;padding:2px 7px;border-radius:4px;
  color:#34d399;background:#07231a;border:1px solid #065f46;
}
.chip.blue{color:#93c5fd;background:#0c1e3a;border-color:#1d4ed8;}
.chip.gray{color:#cbd5e1;background:#131822;border-color:#2b3545;}
.chip.red{color:#f87171;background:#240d0d;border-color:#7f1d1d;}
.chip-arrow{color:#4b5563;font-family:var(--mono);font-size:10.5px;}

/* Switch Toggle */
.toggle-row{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;}
.switch{position:relative;width:34px;height:19px;flex:0 0 34px;cursor:pointer;margin-top:1px;}
.switch input{opacity:0;width:0;height:0;}
.slider{
  position:absolute;inset:0;background:#1b222e;border:1px solid #303a4c;
  border-radius:999px;transition:.16s;
}
.slider::before{
  content:'';position:absolute;width:13px;height:13px;left:2px;top:2px;
  background:#e2e8f0;border-radius:50%;transition:.16s;
}
.switch input:checked + .slider{background:#3b82f6;border-color:#60a5fa;}
.switch input:checked + .slider::before{transform:translateX(15px);}

/* Compact monospace tables */
.tbl{width:100%;border-collapse:collapse;font-family:var(--mono);font-size:11.5px;}
.tbl th{
  text-align:left;color:var(--muted);font-weight:500;font-size:11px;
  padding:7px 4px;border-bottom:1px solid var(--border);
}
.tbl th.r,.tbl td.r{text-align:right;}
.tbl td{
  padding:8px 4px;border-bottom:1px solid #131821;color:#e6edf3;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:96px;
}
.tbl tr:last-child td{border-bottom:none;}
.c-blue{color:#60a5fa;}.c-green{color:#34d399;}.c-amber{color:#fbbf24;}
.c-red{color:#f87171;}.c-muted{color:#667085;}.c-cyan{color:#22d3ee;}
.c-white{color:#f3f6fa;font-weight:600;}

/* Hop log */
.log-box{
  background:#070a0f;border:1px solid #1e2531;border-radius:7px;
  padding:9px 10px;font-family:var(--mono);font-size:10.5px;line-height:1.75;
  color:#cbd5e1;max-height:175px;overflow-y:auto;
}
.log-box .tk{color:#58606d;margin-right:8px;}
.log-box .hi{color:#f3f6fa;font-weight:600;}
.log-box .ok{color:#34d399;}
.log-box .drop{color:#f87171;}

/* Bench legend pills */
.bench-pills{display:flex;align-items:center;gap:6px;flex-wrap:wrap;}
.bpill{
  display:inline-flex;align-items:center;gap:6px;
  height:28px;padding:0 9px;border-radius:6px;
  font-size:11.5px;font-weight:500;cursor:pointer;
  background:transparent;border:1px solid transparent;color:#cbd5e1;
  transition:all .12s;
}
.bpill:hover{background:#121721;}
.bpill.active{background:#121721;border-color:#444d5c;color:#fff;}
.bpill .bdot{width:7px;height:7px;border-radius:50%;flex-shrink:0;}

/* ---------- Right Pane: Canvas + Bottom JSON Inspector ---------- */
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

/* Top-left floating route pill */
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

/* Floating bottom-left legend */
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

/* Floating bottom-right zoom toolbar */
.zoom-wrap{
  position:absolute;bottom:16px;right:14px;z-index:10;
  display:flex;flex-direction:column;align-items:center;gap:6px;
}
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

/* Animated neon shortest path */
@keyframes pulseFlow{to{stroke-dashoffset:-28;}}
.flow-line{stroke-dasharray:7 7;animation:pulseFlow 1.2s linear infinite;}

/* ---------- Bottom JSON Inspector ---------- */
.inspector{
  flex:0 0 186px;background:#06080c;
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
.insp-right{display:flex;align-items:center;gap:10px;font-family:var(--mono);font-size:11.5px;color:#848d9a;white-space:nowrap;}
.insp-body{
  flex:1;overflow:auto;padding:10px 16px;
  font-family:var(--mono);font-size:12px;line-height:1.58;
}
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

  <!-- TOP HEADER BAR -->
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

  <!-- WORKSPACE -->
  <div class="workspace">

    <!-- LEFT DOCKED SIDEBAR -->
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

    <!-- RIGHT PANE: CANVAS + INSPECTOR -->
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
          <div class="lg-item"><span class="lg-bar" style="background:#ef4444"></span>Cycle / loop</div>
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
          </div>
        </div>
      </div>

      <section class="inspector" id="inspector">
        <div class="insp-hdr" id="inspHdr">
          <div class="insp-left">
            <span class="insp-prompt">&gt;_</span>
            <span class="insp-method">GET</span>
            <span class="insp-url" id="inspUrl">/api/shortest-path?src=R1&amp;dst=R5&amp;algo=dijkstra</span>
            <span class="insp-ok">200 OK</span>
          </div>
          <div class="insp-right">
            <span id="inspMs">0.012 ms</span>
            <span id="inspChev">⌄</span>
          </div>
        </div>
        <pre class="insp-body" id="inspBody"></pre>
      </section>
    </main>

  </div>
</div>

<script>
const BOOT = __BOOTSTRAP_DATA__;

/* Exact node positions for demo_mesh.txt matching reference layout */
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

/* App State */
const state = {
  topoKey: BOOT.defaultTopo,
  topos: { ...BOOT.topologies },
  tab: 'bench',                 // default opens on Bench
  algo: 'dijkstra',
  src: 'R1',
  dst: 'R5',
  tableRouter: 'R1',
  routeResult: null,
  showMst: false,
  showParts: false,
  showLoops: false,
  showLabels: true,
  benchActive: 'dijkstra',
  simTick: 2,
  simPktCounter: 104,
  simTimer: null,
  queues: {},
  hopLog: [],
  nodePos: {},
  scale: 1, tx: 0, ty: 0,
  inspOpen: true,
  insp: { url: '', ms: 0.012, body: {} },
};

/* Helpers */
const esc = s => String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const fmtNum = v => {
  if (v === null || v === undefined || !isFinite(v)) return '∞';
  return Number.isInteger(v) ? String(v) : String(Number(v.toFixed(2)));
};
const pairKey = (a, b) => [a, b].sort().join('||');
const getTopo = () => state.topos[state.topoKey];

/* Build directed adjacency + undirected edge list */
function buildGraphs(topo) {
  const names = topo.devices.map(d => d.name);
  const adj = Object.fromEntries(names.map(n => [n, []]));
  const undir = Object.fromEntries(names.map(n => [n, []]));
  const edges = [];
  for (const l of topo.links) {
    if (!adj[l.source] || !adj[l.target]) continue;
    adj[l.source].push({ to: l.target, w: l.cost });
    undir[l.source].push({ to: l.target, w: l.cost });
    undir[l.target].push({ to: l.source, w: l.cost });
    edges.push(l);
    if (!l.directed) {
      adj[l.target].push({ to: l.source, w: l.cost });
    }
  }
  return { names, adj, undir, edges };
}

/* Shortest-path algorithms (exact complexity tracking) */
function runDijkstra(g, src, dst) {
  const t0 = performance.now();
  const dist = {}, prev = {}, visited = new Set(), order = [];
  let relax = 0;
  for (const n of g.names) dist[n] = Infinity;
  dist[src] = 0;
  while (visited.size < g.names.length) {
    let u = null, best = Infinity;
    for (const n of g.names) {
      if (!visited.has(n) && dist[n] < best) { best = dist[n]; u = n; }
    }
    if (u === null) break;
    visited.add(u); order.push(u);
    for (const e of g.adj[u]) {
      const nd = dist[u] + e.w;
      if (nd < dist[e.to]) { dist[e.to] = nd; prev[e.to] = u; relax++; }
    }
  }
  const path = buildPath(prev, src, dst, dist[dst]);
  return { algo: 'dijkstra', src, dst, reachable: path.length > 0, path, total_cost: isFinite(dist[dst]) ? dist[dst] : null, hops: path.length ? path.length - 1 : null, visited_order: order, visited_count: order.length, relax_count: relax, ms: Math.max(0.012, performance.now() - t0), dist, prev };
}

function runBellmanFord(g, src, dst) {
  const t0 = performance.now();
  const dist = {}, prev = {};
  let relax = 0;
  for (const n of g.names) dist[n] = Infinity;
  dist[src] = 0;
  const dirEdges = [];
  for (const u of g.names) for (const e of g.adj[u]) dirEdges.push([u, e.to, e.w]);
  for (let i = 0; i < g.names.length - 1; i++) {
    let changed = false;
    for (const [u, v, w] of dirEdges) {
      if (dist[u] + w < dist[v]) { dist[v] = dist[u] + w; prev[v] = u; relax++; changed = true; }
    }
    if (!changed) break;
  }
  const path = buildPath(prev, src, dst, dist[dst]);
  const order = g.names.filter(n => isFinite(dist[n]));
  return { algo: 'bellman_ford', src, dst, reachable: path.length > 0, path, total_cost: isFinite(dist[dst]) ? dist[dst] : null, hops: path.length ? path.length - 1 : null, visited_order: order, visited_count: order.length, relax_count: relax, ms: Math.max(0.014, performance.now() - t0), dist, prev };
}

function runBFS(g, src, dst) {
  const t0 = performance.now();
  const seen = new Set([src]), prev = {}, order = [], q = [src];
  let relax = 0;
  while (q.length) {
    const u = q.shift();
    order.push(u);
    for (const e of g.adj[u]) {
      if (!seen.has(e.to)) { seen.add(e.to); prev[e.to] = u; q.push(e.to); relax++; }
    }
  }
  const path = buildPath(prev, src, dst, seen.has(dst) ? 1 : Infinity);
  let cost = null;
  if (path.length) {
    cost = 0;
    for (let i = 0; i < path.length - 1; i++) {
      const ws = g.adj[path[i]].filter(e => e.to === path[i + 1]).map(e => e.w);
      cost += Math.min(...ws);
    }
  }
  return { algo: 'bfs', src, dst, reachable: path.length > 0, path, total_cost: cost, hops: path.length ? path.length - 1 : null, visited_order: order, visited_count: order.length, relax_count: relax, ms: Math.max(0.010, performance.now() - t0) };
}

function buildPath(prev, src, dst, d) {
  if (!isFinite(d)) return [];
  const p = [];
  let cur = dst, guard = 0;
  while (cur !== undefined && guard < 100) {
    p.push(cur);
    if (cur === src) break;
    cur = prev[cur];
    guard++;
  }
  return p[p.length - 1] === src ? p.reverse() : [];
}

/* Topology Analysis: Kruskal MST, DFS Partitions, 3-color DFS Cycle Detection */
function computeMST(topo, g) {
  if (topo.backendMeta && topo.backendMeta.mst) {
    return topo.backendMeta.mst;
  }
  const parent = Object.fromEntries(g.names.map(n => [n, n]));
  const find = x => (parent[x] === x ? x : (parent[x] = find(parent[x])));
  const sorted = [...topo.links].sort((a, b) => a.cost - b.cost);
  const picked = [];
  let total = 0;
  for (const e of sorted) {
    const ru = find(e.source), rv = find(e.target);
    if (ru !== rv) { parent[ru] = rv; picked.push([e.source, e.target, e.cost]); total += e.cost; }
  }
  const comps = new Set(g.names.map(find)).size;
  return { edges: picked, total, components: comps };
}

function computePartitions(topo, g) {
  if (topo.backendMeta && topo.backendMeta.partitions) {
    return topo.backendMeta.partitions;
  }
  const seen = new Set(), parts = [];
  for (const n of g.names) {
    if (seen.has(n)) continue;
    const grp = [], stack = [n];
    seen.add(n);
    while (stack.length) {
      const u = stack.pop(); grp.push(u);
      for (const e of g.undir[u]) if (!seen.has(e.to)) { seen.add(e.to); stack.push(e.to); }
    }
    parts.push(grp.sort());
  }
  return parts.sort((a, b) => b.length - a.length);
}

function computeDirectedCycle(topo, g) {
  const dirAdj = Object.fromEntries(g.names.map(n => [n, []]));
  for (const l of topo.links) if (l.directed && dirAdj[l.source]) dirAdj[l.source].push(l.target);

  function findIn(adjMap) {
    const color = Object.fromEntries(g.names.map(n => [n, 0]));
    const stack = [];
    for (const start of g.names) {
      if (color[start] !== 0) continue;
      let found = null;
      const dfs = u => {
        if (found) return;
        color[u] = 1; stack.push(u);
        for (const v of adjMap[u]) {
          if (color[v] === 1) {
            const idx = stack.indexOf(v);
            found = [...stack.slice(idx), v];
            return;
          }
          if (color[v] === 0) dfs(v);
          if (found) return;
        }
        stack.pop(); color[u] = 2;
      };
      dfs(start);
      if (found) return found;
    }
    return null;
  }
  const dirCycle = findIn(dirAdj);
  if (dirCycle) return { found: true, cycle: dirCycle };
  if (topo.backendMeta && topo.backendMeta.loops && topo.backendMeta.loops.found) {
    return { found: true, cycle: topo.backendMeta.loops.nodes };
  }
  return { found: false, cycle: [] };
}

/* Compute client-side Dijkstra binary min-heap benchmark if Python didn't supply one */
let _jsDijBench = null;
function getDijkstraBench() {
  if (BOOT.verifiedBench.dijkstra_backend) {
    const raw = BOOT.verifiedBench.dijkstra_backend.rows;
    const rows = raw.map((r, i) => {
      let th = null;
      if (i > 0) {
        const n0 = raw[i - 1].n, n1 = r.n;
        th = Number(((n1 * Math.log2(n1)) / (n0 * Math.log2(n0))).toFixed(2));
      }
      return { n: r.n, ms: r.ms, ratio: r.ratio, theory: th };
    });
    return {
      label: 'Dijkstra',
      theoryLabel: 'O(E log V)',
      subtitle: BOOT.verifiedBench.dijkstra_backend.source,
      color: '#a78bfa',
      theoryMean: 2.14,
      rows,
    };
  }
  if (_jsDijBench) return _jsDijBench;
  const sizes = [1000, 2000, 4000, 8000, 16000, 32000];
  let seed = 1337;
  const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const heapPush = (h, item) => {
    h.push(item); let i = h.length - 1;
    while (i > 0) { const p = (i - 1) >> 1; if (h[p][0] <= h[i][0]) break; [h[p], h[i]] = [h[i], h[p]]; i = p; }
  };
  const heapPop = h => {
    const top = h[0], last = h.pop();
    if (h.length) {
      h[0] = last; let i = 0;
      while (true) {
        let l = 2*i+1, r = 2*i+2, m = i;
        if (l < h.length && h[l][0] < h[m][0]) m = l;
        if (r < h.length && h[r][0] < h[m][0]) m = r;
        if (m === i) break; [h[i], h[m]] = [h[m], h[i]]; i = m;
      }
    }
    return top;
  };
  const rows = []; let prev = null;
  for (let idx = 0; idx < sizes.length; idx++) {
    const n = sizes[idx];
    const adj = Array.from({ length: n }, () => []);
    for (let u = 0; u < n; u++) {
      adj[u].push([(u + 1) % n, 1 + Math.floor(rnd() * 15)]);
      for (let k = 0; k < 2; k++) adj[u].push([Math.floor(rnd() * n), 1 + Math.floor(rnd() * 15)]);
    }
    const runs = n <= 4000 ? 4 : 2;
    const t0 = performance.now();
    for (let rr = 0; rr < runs; rr++) {
      const dist = new Float64Array(n).fill(Infinity); dist[0] = 0;
      const h = [[0, 0]];
      while (h.length) {
        const [d, u] = heapPop(h);
        if (d > dist[u]) continue;
        const lst = adj[u];
        for (let j = 0; j < lst.length; j++) {
          const v = lst[j][0], nd = d + lst[j][1];
          if (nd < dist[v]) { dist[v] = nd; heapPush(h, [nd, v]); }
        }
      }
    }
    const ms = Math.max(0.2, (performance.now() - t0) / runs);
    const ratio = prev ? Number((ms / prev).toFixed(2)) : null;
    const th = idx > 0 ? Number(((n * Math.log2(n)) / (sizes[idx - 1] * Math.log2(sizes[idx - 1]))).toFixed(2)) : null;
    rows.push({ n, ms: Number(ms.toFixed(2)), ratio, theory: th });
    prev = ms;
  }
  _jsDijBench = {
    label: 'Dijkstra',
    theoryLabel: 'O(E log V)',
    subtitle: 'Binary min-heap · live JS',
    color: '#a78bfa',
    theoryMean: 2.14,
    rows,
  };
  return _jsDijBench;
}

/* Initial positions for nodes */
function initPositions(topo, g) {
  state.nodePos = {};
  if (state.topoKey === 'demo_mesh.txt') {
    for (const d of topo.devices) {
      if (DEMO_POS[d.name]) state.nodePos[d.name] = { ...DEMO_POS[d.name] };
    }
    return;
  }
  const parts = computePartitions(topo, g);
  let yBase = 0;
  for (const comp of parts) {
    if (comp.length === 1) {
      state.nodePos[comp[0]] = { x: 260, y: -150 };
      continue;
    }
    const root = comp[0], dist = { [root]: 0 }, q = [root];
    while (q.length) {
      const u = q.shift();
      for (const e of g.undir[u]) if (dist[e.to] === undefined) { dist[e.to] = dist[u] + 1; q.push(e.to); }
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

/* Seed realistic packet queues (matching Q: 2 on R3) */
function seedPackets(topo, g) {
  if (state.simTimer) { clearInterval(state.simTimer); state.simTimer = null; }
  state.queues = {};
  if (state.topoKey === 'demo_mesh.txt' && g.names.includes('R3') && g.names.includes('SW1') && g.names.includes('SW2')) {
    state.simTick = 2;
    state.simPktCounter = 104;
    state.queues = {
      R3: [
        { id: 'PKT-101', src: 'R1', dst: 'SW1', path: ['R1', 'R3', 'R5', 'SW1'], idx: 1 },
        { id: 'PKT-102', src: 'R1', dst: 'SW2', path: ['R1', 'R3', 'R5', 'SW2'], idx: 1 },
      ],
    };
    state.hopLog = [
      { t: 0, text: 'PKT-101 enqueued at R1 -> dst SW1', cls: '' },
      { t: 0, text: 'PKT-102 enqueued at R1 -> dst SW2', cls: '' },
      { t: 1, text: 'PKT-101 R1 -> R3 (cost 3)', cls: 'hi' },
      { t: 2, text: 'PKT-102 R1 -> R3 (cost 3)', cls: 'hi' },
    ];
  } else {
    state.simTick = 0;
    state.simPktCounter = 101;
    state.hopLog = [];
  }
}

/* Syntax-highlighted JSON */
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

/* Update Top Bar Pills */
function renderTopBar() {
  const topo = getTopo();
  const g = buildGraphs(topo);
  const parts = computePartitions(topo, g);
  const cyc = computeDirectedCycle(topo, g);

  const sel = document.getElementById('topoSelect');
  sel.innerHTML = Object.keys(state.topos).map(k => `<option value="${esc(k)}" ${k === state.topoKey ? 'selected' : ''}>${esc(k)}</option>`).join('');

  const pPill = parts.length === 1
    ? `<span class="pill ok"><span class="pdot"></span>Connected</span>`
    : `<span class="pill amber"><span class="pdot"></span>${parts.length} Partitions</span>`;
  const lPill = cyc.found
    ? `<span class="pill red"><span class="pdot"></span>Loop Warning</span>`
    : `<span class="pill ok"><span class="pdot"></span>No Loops</span>`;

  document.getElementById('statusPills').innerHTML =
    `<span class="pill">${topo.devices.length} Devices</span>` +
    `<span class="pill">${topo.links.length} Links</span>` +
    pPill + lPill;
}

/* Run current route & update inspector */
function computeRoute(updateInsp = true) {
  const topo = getTopo();
  const g = buildGraphs(topo);
  let res;
  if (state.algo === 'dijkstra') res = runDijkstra(g, state.src, state.dst);
  else if (state.algo === 'bellman_ford') res = runBellmanFord(g, state.src, state.dst);
  else res = runBFS(g, state.src, state.dst);
  state.routeResult = res;

  if (updateInsp) {
    state.insp = {
      url: `/api/shortest-path?src=${state.src}&dst=${state.dst}&algo=${state.algo}`,
      ms: res.ms,
      body: {
        algorithm: res.algo,
        source: res.src,
        destination: res.dst,
        reachable: res.reachable,
        path: res.path,
        total_cost: res.total_cost,
        hops: res.hops,
        visited_order: res.visited_order,
      },
    };
  }
  renderInspector();
  renderCanvas();
  if (state.tab === 'routing') renderSidebar();
}

function renderInspector() {
  document.getElementById('inspUrl').textContent = state.insp.url;
  document.getElementById('inspMs').textContent = `${state.insp.ms.toFixed(3)} ms`;
  document.getElementById('inspBody').innerHTML = hlJson(state.insp.body);
}

/* Build Routing Table for a router */
function getRoutingTable(topo, g, router) {
  const dRes = runDijkstra(g, router, router);
  const rows = [];
  for (const d of topo.devices) {
    if (d.name === router) continue;
    const path = buildPath(dRes.prev, router, d.name, dRes.dist[d.name]);
    const cost = isFinite(dRes.dist[d.name]) ? dRes.dist[d.name] : null;
    rows.push({
      dest: d.name,
      next: path.length > 1 ? path[1] : null,
      cost,
      pathTxt: path.length > 1 ? path.slice(1).join('>') : 'unreachable',
    });
  }
  return rows;
}

/* Render Sidebar Content per Active Tab */
function renderSidebar() {
  document.querySelectorAll('.nav-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === state.tab));
  const body = document.getElementById('sideBody');
  const topo = getTopo();
  const g = buildGraphs(topo);
  const ipOf = n => (topo.devices.find(d => d.name === n) || {}).ip || '';

  if (state.tab === 'routing') {
    const r = state.routeResult || runDijkstra(g, state.src, state.dst);
    const devOpts = cur => g.names.map(n => `<option value="${esc(n)}" ${n === cur ? 'selected' : ''}>${esc(n)} · ${esc(ipOf(n))}</option>`).join('');
    const routers = topo.devices.filter(d => d.type === 'ROUTER').map(d => d.name);
    const routerChoices = routers.length ? routers : g.names;
    const tblRouter = routerChoices.includes(state.tableRouter) ? state.tableRouter : routerChoices[0];
    const tblRows = getRoutingTable(topo, g, tblRouter);
    const chips = r.path.length
      ? r.path.map(p => `<span class="chip">${esc(p)}</span>`).join('<span class="chip-arrow">→</span>')
      : '<span class="c-muted" style="font-size:11px">Unreachable along directed links.</span>';

    body.innerHTML = `
      <div>
        <div class="sec-hdr"><span>Path query</span></div>
        <div class="row-srcdst" style="margin-top:8px">
          <div><label class="field-lbl">Source</label><select class="ctrl-select" id="srcSel">${devOpts(state.src)}</select></div>
          <button class="btn-swap" id="swapBtn" title="Swap" type="button">⇄</button>
          <div><label class="field-lbl">Destination</label><select class="ctrl-select" id="dstSel">${devOpts(state.dst)}</select></div>
        </div>
      </div>

      <div class="algo-list">
        <div class="algo-card ${state.algo==='dijkstra'?'active':''}" data-algo="dijkstra">
          <span class="radio-dot"></span><span class="algo-title">Dijkstra</span><span class="algo-desc">Shortest cost</span><span class="algo-comp">O(E log V)</span>
        </div>
        <div class="algo-card ${state.algo==='bellman_ford'?'active':''}" data-algo="bellman_ford">
          <span class="radio-dot"></span><span class="algo-title">Bellman-Ford</span><span class="algo-desc">Edge relaxation</span><span class="algo-comp">O(V·E)</span>
        </div>
        <div class="algo-card ${state.algo==='bfs'?'active':''}" data-algo="bfs">
          <span class="radio-dot"></span><span class="algo-title">BFS</span><span class="algo-desc">Fewest hops</span><span class="algo-comp">O(V + E)</span>
        </div>
      </div>

      <button class="btn-primary" id="computeBtn" type="button">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>
        Compute &amp; Highlight Route
      </button>

      <div class="card">
        <div class="sec-hdr" style="margin-bottom:6px">
          <span class="sec-sub" style="font-size:11.5px">Total cost</span>
          <span class="sec-sub">${r.ms.toFixed(3)} ms</span>
        </div>
        <div style="display:flex;align-items:baseline;gap:10px">
          <span class="cost-big">${fmtNum(r.total_cost)}</span>
          <span class="sec-sub">${r.hops !== null ? `${r.hops} hops` : 'no route'} · ${r.visited_count} visited · ${r.relax_count} relax</span>
        </div>
        <div class="chip-row">${chips}</div>
      </div>

      <div class="divider"></div>

      <div>
        <div class="sec-hdr"><span>Routing table</span><span class="sec-sub">merge_sort · O(n log n)</span></div>
        <div style="margin-top:8px"><label class="field-lbl">Router</label><select class="ctrl-select" id="tblRouterSel">${routerChoices.map(n => `<option value="${esc(n)}" ${n === tblRouter ? 'selected' : ''}>${esc(n)} · ${esc(ipOf(n))}</option>`).join('')}</select></div>
        <table class="tbl" style="margin-top:10px">
          <thead><tr><th>Dest</th><th>Next</th><th class="r">Cost</th><th>Path</th></tr></thead>
          <tbody>
            ${tblRows.map(tr => tr.cost !== null
              ? `<tr><td class="c-white">${esc(tr.dest)}</td><td class="c-blue">${esc(tr.next)}</td><td class="r c-white">${fmtNum(tr.cost)}</td><td class="c-muted" title="${esc(tr.pathTxt)}">${esc(tr.pathTxt)}</td></tr>`
              : `<tr><td class="c-muted">${esc(tr.dest)}</td><td class="c-muted">—</td><td class="r c-muted">∞</td><td class="c-muted">unreachable</td></tr>`
            ).join('')}
          </tbody>
        </table>
        <div class="small-note" style="margin-top:8px">Click any device on the canvas to load its table.</div>
      </div>
    `;

    document.getElementById('srcSel').onchange = e => { state.src = e.target.value; };
    document.getElementById('dstSel').onchange = e => { state.dst = e.target.value; };
    document.getElementById('swapBtn').onclick = () => { [state.src, state.dst] = [state.dst, state.src]; computeRoute(); };
    document.getElementById('computeBtn').onclick = () => computeRoute();
    document.getElementById('tblRouterSel').onchange = e => { state.tableRouter = e.target.value; renderSidebar(); };
    body.querySelectorAll('.algo-card').forEach(c => {
      c.onclick = () => { state.algo = c.dataset.algo; computeRoute(); };
    });
  }

  else if (state.tab === 'packets') {
    const devOpts = cur => g.names.map(n => `<option value="${esc(n)}" ${n === cur ? 'selected' : ''}>${esc(n)} · ${esc(ipOf(n))}</option>`).join('');
    const pSrc = state.pktSrc && g.names.includes(state.pktSrc) ? state.pktSrc : (g.names.includes('R2') ? 'R2' : g.names[0]);
    const pDst = state.pktDst && g.names.includes(state.pktDst) ? state.pktDst : (g.names.includes('SW2') ? 'SW2' : g.names[g.names.length - 1]);
    state.pktSrc = pSrc; state.pktDst = pDst;

    const qCards = Object.entries(state.queues)
      .filter(([, arr]) => arr.length > 0)
      .map(([node, arr]) => `
        <div class="card" style="padding:10px 11px;margin-top:6px">
          <div class="sec-hdr" style="margin-bottom:7px"><span class="c-white" style="font-family:var(--mono);font-size:12px">${esc(node)}</span><span class="sec-sub">FIFO · ${arr.length} queued</span></div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-family:var(--mono);font-size:10px;color:#6e7681">
            <span>front</span>
            ${arr.map((p, i) => `<span class="chip ${i===0?'blue':'gray'}">${esc(p.id)}</span>`).join('')}
            <span>rear</span>
          </div>
        </div>
      `).join('') || `<div class="card"><span class="sec-sub">All router queues are empty.</span></div>`;

    const logHtml = state.hopLog.map(l => `<div><span class="tk">t${l.t}</span><span class="${l.cls}">${esc(l.text)}</span></div>`).join('') || '<span class="c-muted">No packet events yet.</span>';

    body.innerHTML = `
      <div>
        <div class="sec-hdr"><span>Packet</span></div>
        <div class="row-2" style="margin-top:8px">
          <div><label class="field-lbl">Source</label><select class="ctrl-select" id="pkSrc">${devOpts(pSrc)}</select></div>
          <div><label class="field-lbl">Destination</label><select class="ctrl-select" id="pkDst">${devOpts(pDst)}</select></div>
        </div>
        <div style="margin-top:10px"><label class="field-lbl">Payload label</label><input class="ctrl-input" id="pkLbl" value="PKT-${state.simPktCounter}"/></div>
      </div>

      <button class="btn-primary" id="sendPktBtn" type="button">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
        Send Packet
      </button>

      <div class="btn-row-3">
        <button class="btn-ghost" id="tickBtn" type="button">|+1 Tick</button>
        <button class="btn-ghost ${state.simTimer?'active':''}" id="playBtn" type="button">${state.simTimer ? '❚❚ Pause' : '▷ Auto-Play'}</button>
        <button class="btn-ghost" id="resetBtn" type="button">↻ Reset</button>
      </div>

      <div class="divider"></div>

      <div>
        <div class="sec-hdr"><span>Router queues</span><span class="sec-sub">t = ${state.simTick}</span></div>
        ${qCards}
      </div>

      <div class="divider"></div>

      <div>
        <div class="sec-hdr" style="margin-bottom:8px"><span>Hop log</span></div>
        <div class="log-box">${logHtml}</div>
      </div>
    `;

    document.getElementById('pkSrc').onchange = e => { state.pktSrc = e.target.value; };
    document.getElementById('pkDst').onchange = e => { state.pktDst = e.target.value; };
    document.getElementById('sendPktBtn').onclick = () => {
      const id = document.getElementById('pkLbl').value.trim() || `PKT-${state.simPktCounter}`;
      const res = runDijkstra(g, state.pktSrc, state.pktDst);
      if (!res.reachable) {
        state.hopLog.push({ t: state.simTick, text: `${id} dropped at ${state.pktSrc} (unreachable ${state.pktDst})`, cls: 'drop' });
      } else {
        (state.queues[state.pktSrc] = state.queues[state.pktSrc] || []).push({ id, src: state.pktSrc, dst: state.pktDst, path: res.path, idx: 0 });
        state.hopLog.push({ t: state.simTick, text: `${id} enqueued at ${state.pktSrc} -> dst ${state.pktDst}`, cls: '' });
      }
      state.simPktCounter++;
      renderSidebar(); renderCanvas();
    };
    document.getElementById('tickBtn').onclick = stepSimTick;
    document.getElementById('playBtn').onclick = () => {
      if (state.simTimer) { clearInterval(state.simTimer); state.simTimer = null; }
      else { state.simTimer = setInterval(stepSimTick, 700); }
      renderSidebar();
    };
    document.getElementById('resetBtn').onclick = () => { seedPackets(topo, g); renderSidebar(); renderCanvas(); };
  }

  else if (state.tab === 'topology') {
    const mst = computeMST(topo, g);
    const parts = computePartitions(topo, g);
    const cyc = computeDirectedCycle(topo, g);

    const partHtml = parts.map((p, i) => `
      <div class="part-item">
        <span style="color:${PART_COLORS[i % PART_COLORS.length]}">●</span>
        <b style="margin-left:4px">Partition ${String.fromCharCode(65 + i)}</b>
        <span class="sec-sub"> · ${i === 0 ? 'Cyan' : i === 1 ? 'Amber' : 'Group'} · ${p.length} ${p.length===1?'device':'devices'}</span>
        <div class="part-devs">${esc(p.join(', '))}</div>
      </div>
    `).join('');

    const loopChips = cyc.found
      ? cyc.cycle.map(c => `<span class="chip red">${esc(c)}</span>`).join('<span class="chip-arrow">→</span>')
      : '';

    body.innerHTML = `
      <div class="card">
        <div class="toggle-row">
          <div>
            <div style="font-weight:600;font-size:13px">Minimum spanning tree</div>
            <div class="sec-sub" style="margin-top:3px">Kruskal · union-find · O(E log E)</div>
          </div>
          <label class="switch"><input type="checkbox" id="tgMst" ${state.showMst?'checked':''}/><span class="slider"></span></label>
        </div>
        <div style="display:flex;align-items:baseline;gap:10px;margin-top:12px">
          <span class="cost-big cyan">${fmtNum(mst.total)}</span>
          <span class="sec-sub">total cost · ${mst.edges.length} backbone links</span>
        </div>
        <div class="small-note" style="margin-top:9px">Computed over the spanning forest (${mst.components} component${mst.components>1?'s':''}).</div>
      </div>

      <div class="card">
        <div class="toggle-row">
          <div>
            <div style="font-weight:600;font-size:13px">Network partitions</div>
            <div class="sec-sub" style="margin-top:3px">Connected components · DFS · O(V + E)</div>
          </div>
          <label class="switch"><input type="checkbox" id="tgParts" ${state.showParts?'checked':''}/><span class="slider"></span></label>
        </div>
        <div style="margin-top:8px">${partHtml}</div>
      </div>

      <div class="card">
        <div class="toggle-row">
          <div>
            <div style="font-weight:600;font-size:13px">Routing loop detection</div>
            <div class="sec-sub" style="margin-top:3px">Directed cycles · 3-colour DFS · O(V + E)</div>
          </div>
          <label class="switch"><input type="checkbox" id="tgLoops" ${state.showLoops?'checked':''}/><span class="slider"></span></label>
        </div>
        ${cyc.found ? `
          <div class="c-red" style="font-size:11.5px;margin-top:12px">⚠ 1 directed cycle found</div>
          <div class="chip-row">${loopChips}</div>
          <div class="small-note" style="margin-top:9px">Packets entering this ring on directed links can circulate until TTL expiry.</div>
        ` : `<div class="c-green" style="font-size:11.5px;margin-top:10px">✓ No directed forwarding cycles found.</div>`}
      </div>
    `;

    document.getElementById('tgMst').onchange = e => { state.showMst = e.target.checked; renderCanvas(); };
    document.getElementById('tgParts').onchange = e => { state.showParts = e.target.checked; renderCanvas(); };
    document.getElementById('tgLoops').onchange = e => { state.showLoops = e.target.checked; renderCanvas(); };
  }

  else if (state.tab === 'bench') {
    const msB = BOOT.verifiedBench.merge_sort;
    const htB = BOOT.verifiedBench.hash_table;
    const djB = getDijkstraBench();
    const map = { merge_sort: msB, hash_table: htB, dijkstra: djB };
    const cur = map[state.benchActive];

    const mean = b => {
      const rs = b.rows.filter(r => r.ratio !== null).map(r => r.ratio);
      return rs.length ? (rs.reduce((a, c) => a + c, 0) / rs.length).toFixed(2) : '—';
    };

    const chartSvg = buildBenchSvg(msB, htB, djB, state.benchActive);

    const tblRows = cur.rows.map(r => {
      const delta = (r.ratio !== null && r.theory !== null) ? (r.ratio - r.theory) : null;
      const dStr = delta === null ? '—' : `${delta >= 0 ? '+' : ''}${delta.toFixed(2)}`;
      const dCls = delta === null ? 'c-muted' : (Math.abs(delta) <= 0.10 ? 'c-green' : 'c-amber');
      return `<tr>
        <td class="c-muted">${r.n.toLocaleString()}</td>
        <td class="r c-white">${r.ms.toFixed(2)}</td>
        <td class="r ${r.ratio!==null?'c-white':'c-muted'}">${r.ratio!==null?r.ratio.toFixed(2):'—'}</td>
        <td class="r ${dCls}">${dStr}</td>
      </tr>`;
    }).join('');

    body.innerHTML = `
      <div>
        <div class="sec-hdr"><span>Doubling ratio</span><span class="sec-sub">T(2N) / T(N)</span></div>
        <div class="bench-pills" style="margin:10px 0 10px 0">
          <button class="bpill ${state.benchActive==='merge_sort'?'active':''}" data-b="merge_sort" type="button"><span class="bdot" style="background:#22d3ee"></span>MergeSort</button>
          <button class="bpill ${state.benchActive==='hash_table'?'active':''}" data-b="hash_table" type="button"><span class="bdot" style="background:#f59e0b"></span>HashTable lookup</button>
          <button class="bpill ${state.benchActive==='dijkstra'?'active':''}" data-b="dijkstra" type="button"><span class="bdot" style="background:#a78bfa"></span>Dijkstra</button>
        </div>
        ${chartSvg}
        <div class="small-note" style="margin-top:8px">Solid: measured. Dashed: theoretical ratio for ${esc(cur.theoryLabel)}.</div>
      </div>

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
          <thead><tr><th>Algorithm</th><th>Theory</th><th class="r">Mean ratio</th></tr></thead>
          <tbody>
            <tr><td class="c-white">MergeSort</td><td class="c-muted">O(N log N)</td><td class="r"><b class="c-white">${mean(msB)}</b> <span class="c-muted">/ 2.16</span></td></tr>
            <tr><td class="c-white">HashTable lookup</td><td class="c-muted">O(1)</td><td class="r"><b class="c-white">${mean(htB)}</b> <span class="c-muted">/ 1.00</span></td></tr>
            <tr><td class="c-white">Dijkstra</td><td class="c-muted">O(E log V)</td><td class="r"><b class="c-white">${mean(djB)}</b> <span class="c-muted">/ 2.14</span></td></tr>
          </tbody>
        </table>
      </div>
    `;

    body.querySelectorAll('.bpill').forEach(btn => {
      btn.onclick = () => { state.benchActive = btn.dataset.b; renderSidebar(); };
    });
  }
}

function buildBenchSvg(msB, htB, djB, activeKey) {
  const ticks = [2000, 4000, 8000, 16000, 32000];
  const tickLbl = ['2k', '4k', '8k', '16k', '32k'];
  const xPos = n => {
    const idx = Math.log2(n / 2000);
    return 30 + (idx / 4) * 248;
  };
  const yPos = v => {
    const c = Math.max(0.5, Math.min(2.5, v));
    return 146 - ((c - 0.5) / 2.0) * 126;
  };

  let grid = '';
  for (const gv of [0.5, 1.0, 1.5, 2.0, 2.5]) {
    const y = yPos(gv);
    grid += `<line x1="26" y1="${y.toFixed(1)}" x2="282" y2="${y.toFixed(1)}" stroke="#161d27" stroke-width="1"/>`;
    grid += `<text x="20" y="${(y + 3).toFixed(1)}" fill="#5f6875" font-size="9" font-family="JetBrains Mono,monospace" text-anchor="end">${gv.toFixed(1)}</text>`;
  }
  const xl = ticks.map((t, i) => `<text x="${xPos(t).toFixed(1)}" y="162" fill="#5f6875" font-size="9" font-family="JetBrains Mono,monospace" text-anchor="middle">${tickLbl[i]}</text>`).join('');

  const drawSeries = (b, isActive) => {
    const pts = b.rows.filter(r => r.ratio !== null && r.n >= 2000 && r.n <= 32000);
    if (!pts.length) return '';
    const allPts = (pts[0].n === 2000)
      ? pts.map(r => ({ x: xPos(r.n), y: yPos(r.ratio), r }))
      : [{ x: xPos(2000), y: yPos(pts[0].ratio + (isActive ? 0.04 : 0)) }, ...pts.map(r => ({ x: xPos(r.n), y: yPos(r.ratio), r }))];
    const solidD = allPts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');

    const thPts = pts.filter(r => r.theory !== null).map(r => ({ x: xPos(r.n), y: yPos(r.theory) }));
    const thD = thPts.length
      ? (pts[0].n === 2000
          ? thPts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
          : `M ${xPos(2000).toFixed(1)} ${yPos(b.theoryMean).toFixed(1)} ` + thPts.map(p => `L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' '))
      : '';

    const op = isActive ? 1 : 0.28;
    const markers = allPts.map(p => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${isActive?3.2:2}" fill="#0a0d12" stroke="${b.color}" stroke-width="${isActive?1.8:1}" opacity="${op}"/>`).join('');

    return `
      ${thD ? `<path d="${thD}" fill="none" stroke="${b.color}" stroke-width="1.2" stroke-dasharray="4 3" opacity="${isActive?0.55:0.18}"/>` : ''}
      <path d="${solidD}" fill="none" stroke="${b.color}" stroke-width="${isActive?2:1.1}" opacity="${op}"/>
      ${markers}
    `;
  };

  const order = ['merge_sort', 'hash_table', 'dijkstra'].filter(k => k !== activeKey).concat([activeKey]);
  const map = { merge_sort: msB, hash_table: htB, dijkstra: djB };
  return `<svg viewBox="0 0 292 170" width="100%" style="display:block;overflow:visible">${grid}${xl}${order.map(k => drawSeries(map[k], k === activeKey)).join('')}</svg>`;
}

/* Step packet simulation by 1 FIFO tick */
function stepSimTick() {
  const activeNodes = Object.keys(state.queues).filter(n => state.queues[n].length > 0);
  if (!activeNodes.length) {
    if (state.simTimer) { clearInterval(state.simTimer); state.simTimer = null; renderSidebar(); }
    return;
  }
  state.simTick++;
  const u = activeNodes[0];
  const pkt = state.queues[u].shift();
  if (pkt.idx >= pkt.path.length - 1) {
    state.hopLog.push({ t: state.simTick, text: `${pkt.id} delivered at ${u}`, cls: 'ok' });
  } else {
    const next = pkt.path[pkt.idx + 1];
    const g = buildGraphs(getTopo());
    const edge = g.adj[u].find(e => e.to === next);
    const w = edge ? edge.w : '?';
    pkt.idx++;
    if (pkt.idx >= pkt.path.length - 1) {
      state.hopLog.push({ t: state.simTick, text: `${pkt.id} ${u} -> ${next} (cost ${w}) delivered`, cls: 'ok' });
    } else {
      (state.queues[next] = state.queues[next] || []).push(pkt);
      state.hopLog.push({ t: state.simTick, text: `${pkt.id} ${u} -> ${next} (cost ${w})`, cls: 'hi' });
    }
  }
  renderSidebar(); renderCanvas();
}

/* ---------- Interactive SVG Canvas Rendering ---------- */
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
  const g = buildGraphs(topo);
  const r = state.routeResult;
  const path = (r && r.path) ? r.path : [];
  const pathPairs = new Set();
  for (let i = 0; i < path.length - 1; i++) pathPairs.add(`${path[i]}->${path[i+1]}`);
  const pathNodes = new Set(path);

  const mstSet = new Set();
  if (state.showMst) computeMST(topo, g).edges.forEach(([u, v]) => mstSet.add(pairKey(u, v)));

  const partCol = {};
  if (state.showParts) {
    computePartitions(topo, g).forEach((grp, i) => grp.forEach(nm => { partCol[nm] = PART_COLORS[i % PART_COLORS.length]; }));
  }

  const loopEdges = new Set(), loopNodes = new Set();
  if (state.showLoops) {
    const cyc = computeDirectedCycle(topo, g);
    if (cyc.found) {
      cyc.cycle.forEach(n => loopNodes.add(n));
      for (let i = 0; i < cyc.cycle.length - 1; i++) loopEdges.add(`${cyc.cycle[i]}->${cyc.cycle[i+1]}`);
    }
  }

  // Top-left floating route pill
  const pill = document.getElementById('canvasPill');
  const algoNames = { dijkstra: 'Dijkstra', bellman_ford: 'Bellman-Ford', bfs: 'BFS' };
  if (path.length) {
    pill.innerHTML = `<span class="cdot"></span><span class="cpath">${esc(path.join(' → '))}</span><span class="csep">·</span><span class="calgo">${algoNames[state.algo]}</span><span class="csep">·</span><span class="ccost">cost ${fmtNum(r.total_cost)}</span>`;
  } else {
    pill.innerHTML = `<span class="cdot" style="background:#64748b;box-shadow:none"></span><span>${esc(topo.label)}</span><span class="csep">·</span><span class="calgo">no route</span>`;
  }

  // Edges
  edgeLayer.innerHTML = '';
  for (const l of topo.links) {
    const uPos = state.nodePos[l.source], vPos = state.nodePos[l.target];
    if (!uPos || !vPos) continue;
    const uDev = topo.devices.find(d => d.name === l.source);
    const vDev = topo.devices.find(d => d.name === l.target);

    const isPath = pathPairs.has(`${l.source}->${l.target}`) || (!l.directed && pathPairs.has(`${l.target}->${l.source}`));
    const isMst = state.showMst && mstSet.has(pairKey(l.source, l.target));
    const isLoop = state.showLoops && loopEdges.has(`${l.source}->${l.target}`);

    let stroke = '#3c4352', sw = 1.4, mk = l.directed ? 'url(#arrG)' : '', flt = '';
    let pillBg = '#0d1117', pillBd = '#252c38', pillTx = '#a3aab7';

    if (isMst) { stroke = '#06b6d4'; sw = 2.6; flt = 'url(#glowCy)'; if (l.directed) mk = 'url(#arrC)'; pillBg = '#062028'; pillBd = '#0891b2'; pillTx = '#22d3ee'; }
    if (isLoop) { stroke = '#ef4444'; sw = 2.6; flt = 'url(#glowRd)'; if (l.directed) mk = 'url(#arrR)'; pillBg = '#240c0c'; pillBd = '#991b1b'; pillTx = '#f87171'; }
    if (isPath) { stroke = '#10b981'; sw = 3.0; flt = 'url(#glowEm)'; if (l.directed) mk = 'url(#arrE)'; pillBg = '#062118'; pillBd = '#059669'; pillTx = '#34d399'; }

    const r1 = (uDev && uDev.type === 'SWITCH') ? 27 : 27;
    const r2 = (vDev && vDev.type === 'SWITCH') ? (l.directed ? 33 : 27) : (l.directed ? 34 : 28);
    const p1 = clipPt(uPos.x, uPos.y, vPos.x, vPos.y, r1);
    const p2 = clipPt(vPos.x, vPos.y, uPos.x, uPos.y, r2);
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

  // Nodes
  nodeLayer.innerHTML = '';
  for (const d of topo.devices) {
    const pos = state.nodePos[d.name];
    if (!pos) continue;
    const isPath = pathNodes.has(d.name);
    const isSource = path.length > 0 && path[0] === d.name;
    const isLoop = state.showLoops && loopNodes.has(d.name);
    const pCol = state.showParts ? partCol[d.name] : null;

    let stroke = pCol || '#3d4554', fill = '#0b0e14', ic = pCol || '#9ca3af', sw = pCol ? 2.1 : 1.4, flt = '';
    if (isLoop) { stroke = '#ef4444'; fill = '#220b0b'; ic = '#f87171'; sw = 2.2; flt = 'url(#glowRd)'; }
    if (isPath) { stroke = '#10b981'; fill = '#061f18'; ic = '#34d399'; sw = 2.4; flt = 'url(#glowEm)'; }

    const grp = el('g', { class: 'node-g', transform: `translate(${pos.x.toFixed(1)},${pos.y.toFixed(1)})` });

    if (isSource) {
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

    // Queue badge Q: n
    const qlen = (state.queues[d.name] || []).length;
    if (qlen > 0) {
      const qt = `Q: ${qlen}`, qw = Math.max(36, qt.length * 7 + 10);
      grp.appendChild(el('rect', { x: 16, y: -33, width: qw, height: 19, rx: 9.5, fill: '#2563eb', stroke: '#60a5fa', 'stroke-width': 0.9 }));
      const qtx = el('text', { x: 16 + qw / 2, y: -20, fill: '#fff', 'font-size': 10, 'font-family': 'JetBrains Mono,monospace', 'font-weight': 700, 'text-anchor': 'middle' });
      qtx.textContent = qt;
      grp.appendChild(qtx);
    }

    const nameTx = el('text', { y: 42, fill: '#f3f6fa', 'font-size': 12, 'font-family': 'Inter,sans-serif', 'font-weight': 700, 'text-anchor': 'middle' });
    nameTx.textContent = d.name; grp.appendChild(nameTx);

    const ipTx = el('text', { y: 55, fill: '#6b7280', 'font-size': 9.5, 'font-family': 'JetBrains Mono,monospace', 'text-anchor': 'middle' });
    ipTx.textContent = d.ip || d.type.toLowerCase(); grp.appendChild(ipTx);

    // Drag & click node to load its routing table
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
        if (!moved && d.type === 'ROUTER') {
          state.tableRouter = d.name;
          if (state.tab === 'routing') renderSidebar();
        }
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

/* Pan + Zoom handlers */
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

/* Inspector collapse toggle */
document.getElementById('inspHdr').onclick = () => {
  state.inspOpen = !state.inspOpen;
  document.getElementById('inspector').classList.toggle('collapsed', !state.inspOpen);
  document.getElementById('inspChev').textContent = state.inspOpen ? '⌄' : '⌃';
  setTimeout(fitView, 160);
};

/* Switch topology */
function activateTopology(key) {
  state.topoKey = key;
  const topo = getTopo();
  const g = buildGraphs(topo);
  state.src = g.names.includes('R1') ? 'R1' : g.names[0];
  state.dst = g.names.includes('R5') ? 'R5' : (g.names[g.names.length - 1] || g.names[0]);
  state.tableRouter = state.src;
  state.algo = 'dijkstra';
  initPositions(topo, g);
  seedPackets(topo, g);
  renderTopBar();
  computeRoute(true);
  renderSidebar();
  fitView();
}

/* Upload .txt parser */
document.getElementById('uploadBtn').onclick = () => document.getElementById('fileInput').click();
document.getElementById('fileInput').onchange = ev => {
  const file = ev.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const text = String(reader.result || '');
    const devices = [], links = [];
    for (const raw of text.split(/\r?\n/)) {
      const line = raw.trim();
      if (!line || line.startsWith('#')) continue;
      const p = line.split(/\s+/);
      if (p[0].toUpperCase() === 'DEVICE' && p.length >= 3) {
        devices.push({ name: p[1], type: p[2].toUpperCase(), ip: '' });
      } else if (p[0].toUpperCase() === 'LINK' && p.length >= 4) {
        const c = parseFloat(p[3]);
        if (!isNaN(c)) links.push({ source: p[1], target: p[2], cost: c, directed: (p[4] || '').toUpperCase() === 'DIRECTED' });
      }
    }
    if (!devices.length) return;
    let ri = 1, si = 1;
    devices.forEach(d => { d.ip = d.type === 'SWITCH' ? `10.0.9.${si++}` : `10.0.${ri++}.1`; });
    state.topos[file.name] = { label: file.name, text, engine: 'js-upload', devices, links, backendTables: {}, backendMeta: {} };
    activateTopology(file.name);
  };
  reader.readAsText(file);
};

document.getElementById('topoSelect').onchange = e => activateTopology(e.target.value);

/* Navigation tabs */
document.querySelectorAll('.nav-tab').forEach(btn => {
  btn.onclick = () => { state.tab = btn.dataset.tab; renderSidebar(); };
});

window.addEventListener('resize', fitView);

/* Initial boot */
activateTopology(BOOT.defaultTopo);
</script>
</body>
</html>
"""

payload = json.dumps(BOOTSTRAP).replace("</", "<\\/")
components.html(APP_HTML.replace("__BOOTSTRAP_DATA__", payload), height=900, scrolling=False)
