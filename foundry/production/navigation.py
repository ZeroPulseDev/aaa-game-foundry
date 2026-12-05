"""Navigation Foundry: grid A* (weighted, obstacle-aware, deterministic), reachability, dynamic re-planning,
directed road-network routing, lane graphs with junction connectors, and route-progress tracking.

Pure Python (no numpy) with a fixed operation order so the JavaScript runtime (runtime/threejs/foundry-runtime.mjs)
and native ports reproduce results exactly: A* breaks ties on the key (f, h, y, x); Dijkstra on (cost, node id).
Not included (separate future capabilities): navmesh generation from geometry, hierarchical / large-world navigation,
crowd avoidance.
"""
from __future__ import annotations

import heapq
import math

from ..modeling.registry import OpError, op

SQRT2 = math.sqrt(2.0)
DEFAULT_LEGEND = {"#": None, ".": 1.0, "~": 3.0, ",": 1.5, "=": 1.0}
ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))


# ------------------------------------------------------------------------------------------------ grids
def parse_grid(grid, legend=None):
    """-> (cost rows as lists of float-or-None, width, height). Strings use the legend; numbers <= 0 or null block."""
    lg = dict(DEFAULT_LEGEND, **(legend or {}))
    if not grid or not isinstance(grid, (list, tuple)):
        raise OpError("E_SCHEMA", "grid must be a non-empty list of rows", "pass rows as strings ('..#.') or lists of costs")
    rows = []
    for r in grid:
        if isinstance(r, str):
            row = []
            for ch in r:
                if ch not in lg:
                    raise OpError("E_SCHEMA", f"grid character {ch!r} not in legend", "add it to legend, e.g. {'" + ch + "': 2.0}")
                row.append(None if lg[ch] is None else float(lg[ch]))
        else:
            row = [None if (c is None or c <= 0) else float(c) for c in r]
        rows.append(row)
    w = len(rows[0])
    if any(len(r) != w for r in rows):
        raise OpError("E_SCHEMA", "grid rows differ in length", "pad every row to the same width")
    return rows, w, len(rows)


def _check_cell(c, w, h, rows, what):
    x, y = int(c[0]), int(c[1])
    if not (0 <= x < w and 0 <= y < h):
        raise OpError("E_BOUNDS", f"{what} {[x, y]} outside the {w}x{h} grid", "use [column, row] inside the grid")
    if rows[y][x] is None:
        raise OpError("E_BLOCKED_ENDPOINT", f"{what} {[x, y]} is an obstacle", "move it to a traversable cell")
    return x, y


def _neighbors(rows, w, h, x, y, diagonal):
    for dx, dy in ORTHO:
        nx, ny = x + dx, y + dy
        if 0 <= nx < w and 0 <= ny < h and rows[ny][nx] is not None:
            yield nx, ny, 1.0
    if diagonal:
        for dx, dy in DIAG:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and rows[ny][nx] is not None and rows[y][nx] is not None and rows[ny][x] is not None:
                yield nx, ny, SQRT2  # no corner cutting


def _heur(x, y, gx, gy, diagonal, cmin):
    dx, dy = abs(x - gx), abs(y - gy)
    if diagonal:
        return ((dx + dy) + (SQRT2 - 2.0) * min(dx, dy)) * cmin
    return (dx + dy) * cmin


def _flood(rows, w, h, sx, sy, diagonal):
    """Dijkstra costs from a cell (dict (x, y) -> cost)."""
    dist, pq = {(sx, sy): 0.0}, [(0.0, sy, sx)]
    while pq:
        g, y, x = heapq.heappop(pq)
        if g > dist[(x, y)]:
            continue
        for nx, ny, step in _neighbors(rows, w, h, x, y, diagonal):
            ng = g + step * rows[ny][nx]
            if ng < dist.get((nx, ny), math.inf):
                dist[(nx, ny)] = ng
                heapq.heappush(pq, (ng, ny, nx))
    return dist


def astar(rows, w, h, start, goal, diagonal=True):
    """Deterministic weighted A*. Moving into a cell costs step_length * cell_cost. Returns dict or raises E_UNREACHABLE."""
    sx, sy = _check_cell(start, w, h, rows, "start")
    gx, gy = _check_cell(goal, w, h, rows, "goal")
    cmin = min(c for r in rows for c in r if c is not None)
    g, parent = {(sx, sy): 0.0}, {}
    h0 = _heur(sx, sy, gx, gy, diagonal, cmin)
    pq, closed, expanded = [(h0, h0, sy, sx)], set(), 0
    while pq:
        f, hh, y, x = heapq.heappop(pq)
        if (x, y) in closed:
            continue
        closed.add((x, y))
        expanded += 1
        if (x, y) == (gx, gy):
            path = [[x, y]]
            while (x, y) in parent:
                x, y = parent[(x, y)]
                path.append([x, y])
            path.reverse()
            length = 0.0
            for a, b in zip(path, path[1:]):
                length += SQRT2 if (a[0] != b[0] and a[1] != b[1]) else 1.0
            return {"path": path, "cost": g[(gx, gy)], "length": length, "expanded": expanded}
        gc = g[(x, y)]
        for nx, ny, step in _neighbors(rows, w, h, x, y, diagonal):
            if (nx, ny) in closed:
                continue
            ng = gc + step * rows[ny][nx]
            if ng < g.get((nx, ny), math.inf):
                g[(nx, ny)] = ng
                parent[(nx, ny)] = (x, y)
                nh = _heur(nx, ny, gx, gy, diagonal, cmin)
                heapq.heappush(pq, (ng + nh, nh, ny, nx))
    near = min(closed, key=lambda c: (_heur(c[0], c[1], gx, gy, True, 1.0), c[1], c[0]))
    raise OpError("E_UNREACHABLE", f"goal {[gx, gy]} is not reachable from {[sx, sy]} ({len(closed)} cells reachable; nearest reachable cell {list(near)})",
                  "remove obstacles between start and goal, enable diagonal moves, or choose a goal in the reachable region")


@op("nav.grid_path", "P", "Deterministic weighted A* on a 2D grid: per-cell traversal costs, obstacles, optional 8-connectivity without corner cutting, octile heuristic, fixed tie-breaking (f, h, y, x); structured unreachable errors name the nearest reachable cell.",
    params={"grid": {"type": "list", "min_items": 1, "doc": "rows: strings using legend characters, or lists of costs (null / <= 0 = obstacle)"},
            "start": {"type": "list", "doc": "[column, row]"}, "goal": {"type": "list", "doc": "[column, row]"},
            "diagonal": {"type": "boolean", "default": True}, "legend": {"type": "object", "default": None, "doc": "char -> cost (null = obstacle); default # . ~ , ="}},
    returns={"type": "object", "doc": "{path: [[x, y]...], cost, length, expanded}"},
    validation=["path cost equals the sum of step_length * entered-cell cost", "same inputs give the same path"],
    failure_modes=[{"code": "E_UNREACHABLE", "when": "no traversable connection", "hint": "remove obstacles or pick a reachable goal"},
                   {"code": "E_BLOCKED_ENDPOINT", "when": "start or goal is an obstacle", "hint": "move it to a traversable cell"},
                   {"code": "E_BOUNDS", "when": "start or goal outside the grid", "hint": "use [column, row] inside the grid"}])
def grid_path(grid, start, goal, diagonal=True, legend=None):
    rows, w, h = parse_grid(grid, legend)
    return astar(rows, w, h, start, goal, diagonal)


@op("nav.grid_reachability", "P", "Reachability flood (Dijkstra) from a start cell: number of reachable cells and, per goal, whether it is reachable and at what cost (no exception for unreachable goals).",
    params={"grid": {"type": "list", "min_items": 1}, "start": {"type": "list"}, "goals": {"type": "list", "default": []},
            "diagonal": {"type": "boolean", "default": True}, "legend": {"type": "object", "default": None}},
    returns={"type": "object", "doc": "{reachable_cells, traversable_cells, goals: [{goal, reachable, cost}]}"})
def grid_reachability(grid, start, goals=(), diagonal=True, legend=None):
    rows, w, h = parse_grid(grid, legend)
    sx, sy = _check_cell(start, w, h, rows, "start")
    dist = _flood(rows, w, h, sx, sy, diagonal)
    out = []
    for gl in goals:
        k = (int(gl[0]), int(gl[1]))
        out.append({"goal": list(k), "reachable": k in dist, "cost": dist.get(k)})
    return {"reachable_cells": len(dist), "traversable_cells": sum(c is not None for r in rows for c in r), "goals": out}


@op("nav.grid_replan", "P", "Dynamic obstacle update: apply cell changes (new obstacles or costs) to a grid, check whether the remaining part of a path is still valid and optimal-cost-consistent, and re-plan from the agent's current cell if it is not.",
    params={"grid": {"type": "list", "min_items": 1}, "path": {"type": "list", "min_items": 1, "doc": "current path [[x, y]...]"},
            "index": {"type": "integer", "min": 0, "default": 0, "doc": "agent's current index along path"},
            "changes": {"type": "list", "doc": "[{cell: [x, y], cost: number | null}] (null = obstacle)"},
            "diagonal": {"type": "boolean", "default": True}, "legend": {"type": "object", "default": None}},
    returns={"type": "object", "doc": "{invalidated, reason, blocked_at, path, cost, grid_changes}"},
    failure_modes=[{"code": "E_UNREACHABLE", "when": "the change cuts the agent off from its goal", "hint": "wait for the obstacle to clear or choose another goal"}])
def grid_replan(grid, path, index=0, changes=(), diagonal=True, legend=None):
    rows, w, h = parse_grid(grid, legend)
    if index >= len(path):
        raise OpError("E_PARAM", "index beyond the path", "pass the agent's current index along path")
    changed = set()
    for c in changes:
        x, y = int(c["cell"][0]), int(c["cell"][1])
        if not (0 <= x < w and 0 <= y < h):
            raise OpError("E_BOUNDS", f"change cell {[x, y]} outside the grid", "use [column, row] inside the grid")
        v = c.get("cost")
        rows[y][x] = None if (v is None or v <= 0) else float(v)
        changed.add((x, y))
    rest = [tuple(p) for p in path[index:]]
    blocked = next((list(p) for p in rest if rows[p[1]][p[0]] is None), None)
    touched = any(p in changed for p in rest)
    if blocked is None and not touched:
        cost = 0.0
        for a, b in zip(rest, rest[1:]):
            cost += (SQRT2 if (a[0] != b[0] and a[1] != b[1]) else 1.0) * rows[b[1]][b[0]]
        return {"invalidated": False, "reason": None, "blocked_at": None, "path": [list(p) for p in rest], "cost": cost, "grid_changes": len(changed)}
    r = astar(rows, w, h, rest[0], rest[-1], diagonal)
    return {"invalidated": True, "reason": "obstacle on path" if blocked else "cost change on path", "blocked_at": blocked,
            "path": r["path"], "cost": r["cost"], "grid_changes": len(changed)}


# ------------------------------------------------------------------------------------------- road graphs
def _poly(network, e):
    N = network["nodes"]
    return [list(map(float, N[e["a"]]))] + [list(map(float, p)) for p in e.get("points", [])] + [list(map(float, N[e["b"]]))]


def _dist3(a, b):
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def polyline_length(P):
    t = 0.0
    for a, b in zip(P, P[1:]):
        t += _dist3(a, b)
    return t


def _check_network(network):
    if not isinstance(network, dict) or not network.get("nodes") or network.get("edges") is None:
        raise OpError("E_SCHEMA", "network needs nodes and edges", "pass {'nodes': {id: [x, y, z]}, 'edges': [{id, a, b, ...}]}")
    for e in network["edges"]:
        if e.get("a") not in network["nodes"] or e.get("b") not in network["nodes"]:
            raise OpError("E_NODE", f"edge {e.get('id')} references an unknown node", "reference existing node ids")
        if e.get("direction", "both") not in ("both", "forward", "reverse"):
            raise OpError("E_SCHEMA", f"edge {e.get('id')}: direction must be both, forward or reverse", "forward = a->b only")


def arcs(network):
    """Directed arcs [(from, to, edge, dir 'f'|'r', length_m, speed_mps, lanes)] in edge order."""
    _check_network(network)
    out = []
    for e in network["edges"]:
        P = _poly(network, e)
        L = polyline_length(P)
        v = float(e.get("speed_kph", 50.0)) / 3.6
        d = e.get("direction", "both")
        if d in ("both", "forward"):
            out.append((e["a"], e["b"], e["id"], "f", L, v, int(e.get("lanes_forward", e.get("lanes", 1)))))
        if d in ("both", "reverse"):
            out.append((e["b"], e["a"], e["id"], "r", L, v, int(e.get("lanes_reverse", e.get("lanes", 1)))))
    return out


def route(network, start, goal, metric="distance", avoid_edges=()):
    if start not in network.get("nodes", {}) or goal not in network.get("nodes", {}):
        raise OpError("E_NODE", f"unknown start or goal node ({start!r}, {goal!r})", "use node ids from network.nodes")
    avoid = set(avoid_edges or ())
    adj = {}
    for a, b, eid, d, L, v, n in arcs(network):
        if eid in avoid or n < 1:
            continue
        adj.setdefault(a, []).append((b, eid, d, L, L / v if metric == "time" else L, v))
    dist, prev, pq = {start: 0.0}, {}, [(0.0, start)]
    while pq:
        c, u = heapq.heappop(pq)
        if c > dist[u]:
            continue
        if u == goal:
            break
        for b, eid, d, L, w, v in adj.get(u, []):
            nc = c + w
            if nc < dist.get(b, math.inf):
                dist[b] = nc
                prev[b] = (u, eid, d, L, v)
                heapq.heappush(pq, (nc, b))
    if goal not in dist:
        raise OpError("E_UNREACHABLE", f"node {goal!r} is not reachable from {start!r} along directed roads ({len(dist)} nodes reachable: {sorted(dist)[:12]})",
                      "check one-way directions, closed edges (avoid_edges) and lane counts, or pick a reachable destination")
    nodes, edges, length, time = [goal], [], 0.0, 0.0
    u = goal
    while u != start:
        p, eid, d, L, v = prev[u]
        edges.append({"id": eid, "dir": d})
        length += L
        time += L / v
        nodes.append(p)
        u = p
    nodes.reverse()
    edges.reverse()
    return {"nodes": nodes, "edges": edges, "length_m": length, "time_s": time, "cost": dist[goal]}


@op("nav.road_route", "P", "Shortest route over a directed road network (edges are two-way unless direction is forward / reverse; per-direction lane counts; closed edges via avoid_edges) by distance or travel time; deterministic Dijkstra with (cost, node id) tie-breaking.",
    params={"network": {"type": "object", "doc": "world.road_network format + optional direction, lanes_forward, lanes_reverse per edge"},
            "start": {"type": "string"}, "goal": {"type": "string"}, "metric": {"type": "string", "enum": ["distance", "time"], "default": "distance"},
            "avoid_edges": {"type": "list", "default": [], "doc": "edge ids treated as closed (dynamic closures)"},
            "return_polyline": {"type": "boolean", "default": True}},
    returns={"type": "object", "doc": "{nodes, edges: [{id, dir}], length_m, time_s, cost, polyline?}"},
    failure_modes=[{"code": "E_UNREACHABLE", "when": "no directed connection", "hint": "check one-way directions and closures"},
                   {"code": "E_NODE", "when": "unknown node id", "hint": "use node ids from network.nodes"}])
def road_route(network, start, goal, metric="distance", avoid_edges=(), return_polyline=True):
    r = route(network, start, goal, metric, avoid_edges)
    if return_polyline:
        by = {e["id"]: e for e in network["edges"]}
        pl = []
        for ed in r["edges"]:
            P = _poly(network, by[ed["id"]])
            if ed["dir"] == "r":
                P = P[::-1]
            pl += P if not pl else P[1:]
        r["polyline"] = pl
    return r


# --------------------------------------------------------------------------------------------- lane graph
def _offset(P, off):
    """Offset a polyline to the right (in xy) by off metres using averaged vertex normals."""
    out = []
    n = len(P)
    for i in range(n):
        a = P[max(i - 1, 0)]
        b = P[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.sqrt(dx * dx + dy * dy) or 1.0
        out.append([P[i][0] + dy / L * off, P[i][1] - dx / L * off, P[i][2]])
    return out


def _trim(P, d0, d1):
    """Cut d0 metres from the start and d1 from the end of a polyline (3D)."""
    L = polyline_length(P)
    if d0 + d1 >= L - 1.0:
        s = (L - 1.0) / max(d0 + d1, 1e-9)
        d0, d1 = d0 * s, d1 * s
    return _sub(P, d0, L - d1)


def point_at(P, s):
    acc = 0.0
    for a, b in zip(P, P[1:]):
        L = _dist3(a, b)
        if acc + L >= s and L > 0:
            t = (s - acc) / L
            return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]
        acc += L
    return list(P[-1])


def _sub(P, s0, s1):
    out = [point_at(P, s0)]
    acc = 0.0
    for a, b in zip(P, P[1:]):
        acc += _dist3(a, b)
        if s0 < acc < s1:
            out.append(list(b))
    out.append(point_at(P, s1))
    return out


def _seg_cross(p, q, r, s):
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2, d3, d4 = o(p, q, r), o(p, q, s), o(r, s, p), o(r, s, q)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def lane_graph(network, lane_width=3.5, junction_radius=8.0):
    A = arcs(network)
    deg = {k: 0 for k in network["nodes"]}
    for e in network["edges"]:
        deg[e["a"]] += 1
        deg[e["b"]] += 1
    by = {e["id"]: e for e in network["edges"]}
    lanes = {}
    for a, b, eid, d, L, v, n in A:
        P = _poly(network, by[eid])
        if d == "r":
            P = P[::-1]
        two_way = by[eid].get("direction", "both") == "both"
        for i in range(n):
            off = (i + 0.5) * lane_width if two_way else (i - (n - 1) / 2.0) * lane_width
            Q = _trim(_offset(P, off), junction_radius if deg[a] > 1 else 0.0, junction_radius if deg[b] > 1 else 0.0)
            lid = f"{eid}:{d}:{i}"
            lanes[lid] = {"kind": "road", "edge": eid, "dir": d, "index": i, "from_node": a, "to_node": b, "lanes": n,
                          "speed_mps": v, "points": Q, "length": polyline_length(Q)}
    connectors, nodes = {}, {}
    for k in sorted(network["nodes"]):
        inc = sorted(l for l, x in lanes.items() if x["to_node"] == k)
        out = sorted(l for l, x in lanes.items() if x["from_node"] == k)
        nodes[k] = {"incoming": inc, "outgoing": out, "gate": deg[k] == 1, "connectors": []}
        if deg[k] == 1:
            continue
        for li in inc:
            L = lanes[li]
            for lo in out:
                M = lanes[lo]
                if M["edge"] == L["edge"] or not (M["index"] == min(L["index"], M["lanes"] - 1) or (L["index"] == L["lanes"] - 1 and M["index"] > L["index"])):
                    continue
                p, q = L["points"][-1], M["points"][0]
                a0, a1 = L["points"][-2], M["points"][1]
                h0 = math.atan2(p[1] - a0[1], p[0] - a0[0])
                h1 = math.atan2(a1[1] - q[1], a1[0] - q[0])
                turn = (h1 - h0 + math.pi) % (2 * math.pi) - math.pi
                cid = f"{k}|{li}>{lo}"
                connectors[cid] = {"kind": "connector", "node": k, "from": li, "to": lo, "edge_in": L["edge"], "edge_out": M["edge"],
                                   "turn": "straight" if abs(turn) < 0.5 else ("left" if turn > 0 else "right"),
                                   "speed_mps": min(L["speed_mps"], M["speed_mps"], 8.0 if abs(turn) >= 0.5 else 1e9),
                                   "points": [list(p), list(q)], "length": polyline_length([p, q]), "conflicts": []}
                nodes[k]["connectors"].append(cid)
        cs = nodes[k]["connectors"]
        for i, c1 in enumerate(cs):
            for c2 in cs[i + 1:]:
                A1, A2 = connectors[c1], connectors[c2]
                if A1["from"] == A2["from"]:
                    continue  # diverging from the same lane: sequential, not a conflict
                p1, q1, p2, q2 = A1["points"][0], A1["points"][1], A2["points"][0], A2["points"][1]
                if A1["to"] == A2["to"] or _seg_cross(p1, q1, p2, q2):
                    A1["conflicts"].append(c2)
                    A2["conflicts"].append(c1)
    nxt = {}
    for cid, c in connectors.items():
        nxt.setdefault(c["from"], []).append(cid)
        nxt.setdefault(cid, []).append(c["to"])
    sources = sorted(l for l, x in lanes.items() if deg[x["from_node"]] == 1)
    sinks = sorted(l for l, x in lanes.items() if deg[x["to_node"]] == 1)
    seen, st = set(), list(sources)
    while st:
        u = st.pop()
        if u in seen:
            continue
        seen.add(u)
        st += nxt.get(u, [])
    warnings = []
    unreach = sorted(l for l in lanes if l not in seen)
    if sources and unreach:
        warnings.append({"code": "W_UNREACHABLE_LANES", "message": f"{len(unreach)} lanes not reachable from any gate: {unreach[:6]}", "hint": "check one-way directions"})
    dead = sorted(l for l in lanes if not nxt.get(l) and l not in sinks)
    if dead:
        warnings.append({"code": "W_DEAD_END", "message": f"{len(dead)} lanes end at a junction without an exit: {dead[:6]}", "hint": "add an outgoing road or allow the turn"})
    return {"schema": "aaa-foundry/lane-graph/1", "lane_width": lane_width, "junction_radius": junction_radius, "lanes": lanes,
            "connectors": connectors, "nodes": nodes, "sources": sources, "sinks": sinks, "warnings": warnings,
            "summary": {"lanes": len(lanes), "connectors": len(connectors), "conflict_pairs": sum(len(c["conflicts"]) for c in connectors.values()) // 2}}


@op("nav.lane_graph", "P", "Build a lane-level graph from a road network: right-hand lane centerlines offset from each directed edge, trimmed at junctions, straight junction connectors (lane-index preserving; the outermost lane fans out to extra exit lanes; no U-turns) classified as straight / left / right, connector conflict sets (crossing or merging), gates (degree-1 nodes) as sources / sinks, and connectivity warnings.",
    params={"network": {"type": "object"}, "lane_width": {"type": "number", "min": 2.0, "max": 6.0, "default": 3.5},
            "junction_radius": {"type": "number", "min": 0.0, "max": 50.0, "default": 8.0},
            "compact": {"type": "boolean", "default": False, "doc": "return only summary, sources, sinks and warnings"}},
    returns={"type": "object", "doc": "{lanes: {id: {edge, dir, index, from_node, to_node, speed_mps, points, length}}, connectors: {id: {node, from, to, turn, conflicts}}, nodes, sources, sinks, warnings, summary}"},
    failure_modes=[{"code": "E_SCHEMA", "when": "network malformed", "hint": "pass {'nodes': {...}, 'edges': [...]}"}])
def lane_graph_op(network, lane_width=3.5, junction_radius=8.0, compact=False):
    g = lane_graph(network, lane_width, junction_radius)
    if compact:
        return {k: g[k] for k in ("schema", "summary", "sources", "sinks", "warnings")}
    return g


def progress(points, position, hint_s=None, window_m=None, off_route_m=5.0):
    best = None
    acc = 0.0
    px, py = float(position[0]), float(position[1])
    for i, (a, b) in enumerate(zip(points, points[1:])):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        L = math.sqrt(L2)
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / L2))
        qx, qy = a[0] + dx * t, a[1] + dy * t
        d = math.sqrt((px - qx) * (px - qx) + (py - qy) * (py - qy))
        s = acc + t * L
        if hint_s is not None and window_m is not None and abs(s - hint_s) > window_m:
            acc += L
            continue
        lat = 0.0 if L == 0 else (dx * (py - a[1]) - dy * (px - a[0])) / L
        if best is None or d < best[0] - 1e-12:
            best = (d, s, i, lat)
        acc += L
    if best is None:
        raise OpError("E_PARAM", "no route segment inside the search window", "widen window_m or drop hint_s")
    d, s, i, lat = best
    return {"s": s, "total": acc, "remaining": acc - s, "fraction": s / acc if acc else 1.0, "segment": i, "lateral_m": lat,
            "distance_m": d, "off_route": d > off_route_m}


@op("nav.route_progress", "P", "Route-progress tracking: project a position onto a route polyline (optionally within a window around the previous arc length, so loops do not jump), returning arc length, remaining distance, fraction, segment, signed lateral offset (+ left) and an off-route flag.",
    params={"points": {"type": "polyline3", "doc": "route polyline (e.g. nav.road_route polyline)"}, "position": {"type": "list", "doc": "[x, y] or [x, y, z]"},
            "hint_s": {"type": "number", "default": None}, "window_m": {"type": "number", "default": None}, "off_route_m": {"type": "number", "min": 0.0, "default": 5.0}},
    returns={"type": "object", "doc": "{s, total, remaining, fraction, segment, lateral_m, distance_m, off_route}"})
def route_progress(points, position, hint_s=None, window_m=None, off_route_m=5.0):
    if len(points) < 2:
        raise OpError("E_PARAM", "route needs >= 2 points", "pass a polyline")
    return progress([list(map(float, p)) + [0.0] * (3 - len(p)) for p in points], position, hint_s, window_m, off_route_m)
