# Computer Network Routing Simulator

**ELE331: Algorithms and Data Structures, Course Project (Project 6)**
Benha University, Faculty of Engineering at Shoubra, Fall 2026–2027
Instructor: Dr. Abdelhamid Attaby

An application that models a network of routers, switches and links. It builds routing tables, simulates packet queues, and detects network partitions. All course data structures and algorithms are implemented from scratch in Python. A Streamlit web interface (**NetSim // ELE331**) draws the network and shows the results.

## Team

| Name | Role |
|---|---|
| Mohamed Osama | Binary heap, indexed min-PQ, union-find, Dijkstra, Kruskal MST, routing table, integration |
| Mai Mohamed | Merge sort, hash table, directed graph, BFS, cycle detection, packet simulation, Streamlit app |
| Ziad Ragab | Stack, queue, insertion sort, undirected graph, DFS, connected components, network parser |

## Tech stack

- **Backend:** Python. All data structures and algorithms are written by us in `backend/`.
- **Service layer:** `backend/service/` holds the loaded network state and the functions the UI calls (routing tables, routes, partitions, MST, loops, packet simulation).
- **Frontend:** Streamlit (`app.py`). The page is a single custom Streamlit component (HTML/CSS/JS with an SVG network canvas) that talks to the Python backend directly. There is no separate API server.

## Features

- Load a network from a text file (pick one from `data/`, or upload your own `.txt` in the app)
- Show the routing table for any router (Dijkstra shortest paths, rows sorted with our merge sort)
- Compute the cheapest route (Dijkstra) or the fewest-hop route (BFS) between two devices, highlighted on the canvas
- Send packets through the network and simulate FIFO queues at routers, with TTL expiry, step-by-step or auto-play
- Detect network partitions (connected components via DFS)
- Compute the minimum spanning tree of the network (Kruskal + union-find), one tree per partition
- Detect forwarding loops (cycle detection on the next-hop graphs built from Dijkstra) and cycles among directed links
- Doubling-ratio benchmarks in the Bench tab: MergeSort, HashTable, Dijkstra, InsertionSort, Queue, Stack
- Drag nodes, pan, zoom, and a bottom panel showing the JSON result of every action

## Course topics covered

| Topic | Where it is used |
|---|---|
| Analysis of algorithms | Doubling-ratio benchmarks (`test/bench.py`, Bench tab) |
| Stacks and queues | Queue for BFS and for the packet queue at routers; stack for iterative DFS in cycle detection and reachability |
| Elementary sorts | Insertion sort, benchmarked in the Bench tab |
| Mergesort | Sorting routing-table rows by cost |
| Priority queues and heaps | Indexed min-PQ for Dijkstra; binary heap of edges for Kruskal |
| Hash tables | Device name → ID lookup, duplicate-name check in the parser, union-find key map |
| Undirected graphs (DFS, components) | Partition detection, MST input |
| Directed graphs (BFS, cycles) | Routing graph (an undirected link is stored as two directed edges), fewest-hop routes, cycle detection, reachability |
| Minimum spanning trees | Kruskal + union-find |
| Shortest paths | Dijkstra for routing tables, routes and forwarding-loop checks |

## Work distribution

| | **Ziad Ragab** | **Mai Mohamed** | **Mohamed Osama** |
|---|---|---|---|
| **Basic structures** | Stack, queue (linked list), insertion sort | Merge sort, hash table (separate chaining) | Binary heap, indexed binary heap, union-find |
| **Graphs** | Undirected weighted graph, DFS, connected components | Directed weighted graph, BFS, cycle detection and reachability (stack-based DFS) | Dijkstra, Kruskal (MST) |
| **Simulation / app** | Network file parser | Packet-queue simulation, Streamlit app (`app.py`) | Routing table, service layer, integration |
| **Benchmarks / docs** | Doubling-ratio for stack, queue and insertion sort, README | Doubling-ratio for merge sort and hash table, slides | Doubling-ratio for Dijkstra and heaps, final code review |

### Dependencies

- Ziad's queue is needed by Mai's BFS and packet simulation, so it comes first.
- Mohamed's indexed heap comes before Dijkstra; Dijkstra comes before routing tables and loop detection.
- Kruskal takes any graph object with `V()` and `edges()`, plus the heap and union-find.
- The service layer (`backend/service/`) sits on top of everyone's classes and is what `app.py` calls.

## Milestones

| Milestone | Deadline | Expected |
|---|---|---|
| M1: Proposal | Sun 29 Nov | Project selected, components assigned, repository created |
| M2: Core structures | Sun 6 Dec | Sorting, priority queue, symbol table and hash table working |
| M3: Graphs | Sun 13 Dec | Undirected and directed graphs working; MST and shortest paths started |
| Code freeze | Sat 19 Dec, 11:59 PM | Final version, README and slides |
| Presentation | Sun 20 Dec, 10:00 AM | 8 min live demo + 7 min oral exam |

## Running the app

```
pip install -r requirements.txt
streamlit run app.py
```

Run it from the repository root. `requirements.txt` contains only `streamlit`.

## Input file format

```
# routers and switches
DEVICE <name> <ROUTER|SWITCH>

# links: u v cost [DIRECTED]
LINK R1 R2 4
LINK R2 R3 2 DIRECTED
```

- Lines starting with `#` and blank lines are ignored.
- Keywords and device names are case-insensitive; names are stored in upper case.
- Declare every device before using it in a `LINK`.
- Duplicate device names, unknown devices, a cost that is not a non-negative number, and unknown keywords are errors reported with the line number.
- A `LINK` is two-way unless it ends with `DIRECTED` (one-way from the first device to the second).
- A link from a device to itself is skipped.
- Routing tables can only be requested for `ROUTER` devices.

## Project structure

```
app.py                 Streamlit app (UI component + actions that call the services)
requirements.txt       streamlit
backend/
  ds/        stack, queue, binary_heap, indexed_binary_heap, hash_table,
             union_find
  sort/      insertion_sort, merge_sort
  graph/     undirected_graph, directed_graph, dfs, bfs, connected_components,
             cycle_detection, dijkstra, kruskal
  sim/       packet_queue (FIFO packet simulation with TTL)
  io/        network_parser
  service/   network_service, network_state, routing_service,
             topology_service, simulation_service, errors
test/        bench.py (doubling-ratio helper) and one benchmark script per
             structure/algorithm
data/        demo network files (.txt)
```

### The `data/` folder

Put network files in `data/` using the input format above. At startup the app lists every `data/*.txt` file in the topology drop-down. Files that fail to parse are skipped. If `data/` is empty or missing, the app falls back to two built-in samples, `demo_mesh.txt` (8 devices, 11 links, a directed ring) and `split_net.txt` (two isolated partitions). Any other network can be loaded with the **Upload Network File** button.

## Rules we follow

- Every course component is written by us. In course components we use only plain lists as arrays, strings and I/O: no `dict`, `set`, `heapq`, `collections`, `sorted()` or `list.sort()`, and no graph packages.
- Libraries are allowed only outside the course components: Streamlit, the UI/drawing code in `app.py`, and the standard library for timing and temp files.
- Each of us commits their own work from their own account, frequently.
- No part of the code is written with AI (including autocomplete); AI is used only to understand concepts.
- Each of us can explain and modify their own code live in the oral exam.
