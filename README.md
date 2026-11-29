# Computer_Network_Routing_Simulator# Computer Network Routing Simulator

**ELE331: Algorithms and Data Structures, Course Project (Project 6)**
Benha University, Faculty of Engineering at Shoubra, Fall 2026–2027
Instructor: Dr. Abdelhamid Attaby

An application that models a network of routers, switches and links. It builds routing tables, simulates packet queues, and detects network partitions. All course data structures and algorithms are implemented from scratch in Python. A React web interface visualizes the network and the results.

## Team

| Member | Role |
|---|---|
| Member A | Heap/PQ, balanced BST, union-find, shortest paths, MST, routing table, integration |
| Member B | React frontend, FastAPI layer, mergesort, hash table, directed graph, BFS, cycle detection, packet simulation |
| Member C | Stack, queue, elementary sorts, undirected graph, DFS, connected components, parser |

## Tech stack

- **Backend:** Python (all data structures and algorithms)
- **API:** FastAPI, a thin HTTP layer that calls the backend classes and returns JSON. It contains no course algorithms.
- **Frontend:** React (network drawing, route/partition/MST highlighting, packet simulation view)

## Features

- Load a network from a text file
- Show the routing table for any router (shortest paths)
- Find the fewest-hop route between two devices
- Send a packet and simulate queues at routers
- Detect network partitions (connected components)
- Detect routing loops (cycles in the directed graph)
- Compute the minimum spanning tree of the network
- Doubling-ratio benchmarks of the main algorithms
- Web interface that draws the network and highlights routes, partitions and the MST

## Course topics covered

| Topic | Where it is used |
|---|---|
| Analysis of algorithms | Doubling-ratio benchmarks |
| Stacks and queues | Packet queues at routers |
| Elementary sorts | Sorting devices/links by name or cost (small inputs) |
| Mergesort | Sorting edges for Kruskal |
| Priority queues and heaps | Indexed min-PQ for Dijkstra |
| Symbol tables and BSTs | Device name → info |
| Balanced trees and hash tables | Routing tables (balanced BST), name → ID lookup (hash table) |
| Undirected graphs (DFS, BFS, components) | Partition detection, fewest-hop routes |
| Directed graphs | Links with direction, routing-loop detection |
| Minimum spanning trees | Loop-free spanning backbone (Kruskal + union-find) |
| Shortest paths | Dijkstra, Bellman-Ford for routing tables |

## Work distribution

| | **Member C** | **Member B** | **Member A** |
|---|---|---|---|
| **Basic structures** | Stack, queue (linked list), insertion/selection sort | Mergesort, hash table (separate chaining) | Binary heap, indexed min-PQ, balanced BST (LLRB or AVL), union-find |
| **Graphs** | Undirected graph, DFS, connected components | Directed weighted graph, BFS, cycle detection/reachability via DFS | Dijkstra, Bellman-Ford, MST (Kruskal) |
| **Simulation / app** | Plain BST (device name → info), network file parser | Packet-queue simulation | Routing-table symbol table, integration |
| **UI and API** | None | Entire React frontend and FastAPI layer: pages, network visualization, endpoints, JSON contract, demo data | None |
| **Benchmarks / docs** | Doubling-ratio for elementary sorts, README | Doubling-ratio for mergesort and hash table, slides | Doubling-ratio for Dijkstra and heap, final code review |

### Dependencies

- Member C's queue is needed by Member B's packet simulation, so it is done first.
- Member A's PQ comes before Dijkstra, and the balanced BST before routing tables.
- Kruskal takes an edge list plus Member B's mergesort, so it does not depend on any graph class.
- Member B's API calls everyone's classes. Class and method signatures are fixed on day 1, with temporary stubs until the real code lands.
- Member B builds the frontend against mock JSON until the real backend is ready, so the API contract (endpoints and JSON shapes) is also fixed on day 1.

## Milestones

| Milestone | Deadline | Expected |
|---|---|---|
| M1: Proposal | Sun 29 Nov | Project selected, components assigned, repository created |
| M2: Core structures | Sun 6 Dec | Sorting, priority queue, symbol table and hash table working |
| M3: Graphs | Sun 13 Dec | Undirected and directed graphs working; MST and shortest paths started |
| Code freeze | Sat 19 Dec, 11:59 PM | Final version, README and slides |
| Presentation | Sun 20 Dec, 10:00 AM | 8 min live demo + 7 min oral exam |

## Input file format

```
# routers and switches
DEVICE <name> <ROUTER|SWITCH>

# links: u v cost [DIRECTED]
LINK R1 R2 4
LINK R2 R3 2 DIRECTED
```

(Finalize this format on day 1, since the parser and API depend on it.)

## Project structure

```
backend/
  ds/          stack, queue, min_pq, index_min_pq, hash_table, bst, balanced_bst, union_find
  sort/        insertion_sort, selection_sort, merge_sort
  graph/       undirected_graph, directed_graph, dfs, bfs, components, cycle,
               dijkstra, bellman_ford, kruskal
  sim/         packet, router, simulator
  io/          network_parser
  api/         FastAPI app and endpoints
  bench/       doubling_test
frontend/      React app
data/          demo networks
```

## Rules we follow

- Every course component is written by us. In course components we use only plain lists as arrays, strings and I/O: no `dict`, `set`, `heapq`, `collections`, `sorted()` or `list.sort()`, and no graph packages.
- Libraries are allowed only outside the course components: FastAPI, JSON handling, React and UI/drawing libraries.
- Each member commits their own work from their own account, frequently.
- No part of the code is written with AI (including autocomplete); AI is used only to understand concepts.
- Each member can explain and modify their own code live in the oral exam.
