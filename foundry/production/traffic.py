"""Traffic Foundry: a deterministic, fixed-timestep reference traffic simulation on the lane graph.

Model (reference implementation, not production traffic intelligence):
  * vehicles follow lane centerlines by arc length (kinematic point vehicles with a length; no lateral dynamics,
    no lane changes, no overtaking);
  * longitudinal control is the Intelligent Driver Model (IDM: desired speed, time headway, minimum gap,
    comfortable acceleration / braking) against the nearest leader on the planned lane sequence and against
    virtual stop lines;
  * intersections: fixed-time signal plans (green / yellow / red per approach edge); every junction movement is a
    connector with a conflict set; a vehicle must reserve its connector before entering (first come, first served
    in vehicle-id order), may not enter on red, re-evaluates on yellow, and does not enter when the exit lane has no
    room ("don't block the box");
  * routes come from nav.road_route between gates (degree-1 nodes); spawns are seeded Bernoulli trials per tick;
    vehicles despawn at the end of their route;
  * collision risk: gaps, time-to-collision (TTC), junction conflicts, stop-line overruns and red-light entries
    are measured every tick.
Pure Python with a portable PRNG (mulberry32) so the JavaScript runtime reproduces runs exactly.
"""
from __future__ import annotations

import hashlib
import json
import math

from ..modeling.registry import OpError, op
from .navigation import lane_graph, point_at, route

IDM_DEFAULTS = {"a": 1.4, "b": 2.5, "T": 1.3, "s0": 2.0, "length": 4.5, "b_max": 9.0}


class Mulberry32:
    """32-bit PRNG with an exact JavaScript twin (runtime/threejs/foundry-runtime.mjs)."""

    def __init__(self, seed):
        self.a = int(seed) & 0xFFFFFFFF

    def next(self):
        self.a = (self.a + 0x6D2B79F5) & 0xFFFFFFFF
        t = self.a
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t = (t ^ ((t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0


def signal_states(signals, t):
    """{node: {edge: 'green'|'yellow'|'red'}} for every signalised node at time t."""
    out = {}
    for node in sorted(signals):
        sp = signals[node]
        y = float(sp.get("yellow_s", 3.0))
        phases = sp["phases"]
        cycle = 0.0
        for ph in phases:
            cycle += float(ph["duration_s"]) + y
        tt = (t + float(sp.get("offset_s", 0.0))) % cycle
        st = {}
        for ph in phases:
            for e in ph["green"]:
                st.setdefault(e, "red")
        for ph in phases:
            d = float(ph["duration_s"])
            if tt < d:
                for e in ph["green"]:
                    st[e] = "green"
                break
            if tt < d + y:
                for e in ph["green"]:
                    st[e] = "yellow"
                break
            tt -= d + y
        out[node] = st
    return out


def idm(p, v, v0, gap, vl):
    s_star = p["s0"] + max(0.0, v * p["T"] + v * (v - vl) / (2.0 * math.sqrt(p["a"] * p["b"])))
    r = v / v0
    g = max(gap, 0.1)
    return p["a"] * (1.0 - r * r * r * r - (s_star / g) * (s_star / g))


class TrafficSim:
    def __init__(self, network, signals=None, spawns=(), initial_vehicles=(), seed=1, dt=0.05, lane_width=3.5, junction_radius=8.0,
                 driver=None, max_vehicles=40, lookahead_m=120.0, ttc_risk_s=1.5, lane_graph_data=None):
        self.net, self.sig, self.dt = network, signals or {}, float(dt)
        self.lg = lane_graph_data or lane_graph(network, lane_width, junction_radius)
        self.seg = dict(self.lg["lanes"])
        self.seg.update(self.lg["connectors"])
        self.p = dict(IDM_DEFAULTS, **(driver or {}))
        self.rng = Mulberry32(seed)
        self.spawns, self.maxv, self.look, self.ttc_risk = list(spawns), int(max_vehicles), float(lookahead_m), float(ttc_risk_s)
        self.gates = sorted(k for k, n in self.lg["nodes"].items() if n["gate"])
        for s in self.spawns:
            if s["node"] not in self.gates:
                raise OpError("E_SPAWN", f"spawn node {s['node']!r} is not a gate (degree-1 node)", f"spawn at one of {self.gates}")
        for node in self.sig:
            if node not in self.lg["nodes"]:
                raise OpError("E_SIGNAL", f"signal at unknown node {node!r}", "use node ids from the network")
        self.v, self.next_id, self.step_i, self.res = [], 1, 0, {}
        self.m = {"spawned": 0, "despawned": 0, "spawn_blocked": 0, "unroutable": 0, "collisions": 0, "junction_conflicts": 0, "risk_vehicle_steps": 0,
                  "red_entries": 0, "stop_line_overruns": 0, "min_gap_m": None, "min_ttc_s": None, "max_speed_ratio": 0.0, "speed_sum": 0.0, "speed_samples": 0}
        for iv in initial_vehicles:
            self._spawn(iv["origin"], iv["destination"], int(iv.get("lane_index", 0)), float(iv.get("factor", 1.0)), float(iv.get("s", 0.0)),
                        float(iv.get("v", 0.0)))

    # -------------------------------------------------------------------------------------- vehicles
    def _plan(self, origin, dest, lane_pref):
        r = route(self.net, origin, dest)
        path, prev = [], None
        for ed in r["edges"]:
            n = None
            for lid, L in self.lg["lanes"].items():
                if L["edge"] == ed["id"] and L["dir"] == ed["dir"]:
                    n = L["lanes"]
                    break
            i = min(lane_pref, n - 1)
            lid = f"{ed['id']}:{ed['dir']}:{i}"
            if prev is not None:
                cid = f"{self.seg[prev]['to_node']}|{prev}>{lid}"
                if cid not in self.seg:
                    raise OpError("E_ROUTE", f"no junction connector {cid}", "routes must not U-turn; check lane counts")
                path.append(cid)
            path.append(lid)
            prev = lid
        return path

    def _spawn(self, origin, dest, lane_index, factor, s=0.0, v=None):
        try:
            path = self._plan(origin, dest, lane_index)
        except OpError:
            self.m["unroutable"] += 1
            return None
        seg0 = path[0]
        for o in self.v:
            if o["path"][o["k"]] == seg0 and abs(o["s"] - s) < 25.0:
                self.m["spawn_blocked"] += 1
                return None
        v0 = self.seg[seg0]["speed_mps"] * factor
        veh = {"id": self.next_id, "origin": origin, "dest": dest, "path": path, "k": 0, "s": s, "v": 0.5 * v0 if v is None else v,
               "factor": factor, "reserved": None, "t0": self.step_i * self.dt}
        self.next_id += 1
        self.v.append(veh)
        self.m["spawned"] += 1
        return veh

    def _occupancy(self):
        occ = {}
        for o in self.v:
            occ.setdefault(o["path"][o["k"]], []).append((o["s"], o["id"]))
        for k in occ:
            occ[k].sort()
        return occ

    def _leader(self, veh, occ, by):
        base = -veh["s"]
        for j in range(veh["k"], min(len(veh["path"]), veh["k"] + 5)):
            sid = veh["path"][j]
            for s_o, oid in occ.get(sid, ()):
                if oid == veh["id"]:
                    continue
                if j == veh["k"] and (s_o < veh["s"] or (s_o == veh["s"] and oid > veh["id"])):
                    continue
                return base + s_o - self.p["length"], by[oid]["v"]
            base += self.seg[sid]["length"]
            if base > self.look:
                break
        return None, None

    def _junction(self, veh, occ, sig):
        """-> (stop_gap or None) and updates reservations for the next connector."""
        k = veh["k"]
        cur = self.seg[veh["path"][k]]
        if cur["kind"] != "road" or k + 1 >= len(veh["path"]):
            return None
        cid = veh["path"][k + 1]
        c = self.seg[cid]
        dist = cur["length"] - veh["s"]
        v, b = veh["v"], self.p["b"]
        stopd = v * v / (2.0 * b)
        state = sig.get(c["node"], {}).get(cur["edge"], "green") if c["node"] in sig else "green"
        if veh["reserved"] == cid:
            if state == "red" or (state == "yellow" and stopd <= dist - 1.0):
                if stopd <= dist - 1.0:
                    self._release(veh)
                    return dist - 1.0
            return None
        ok = state == "green" or (state == "yellow" and stopd > dist - 1.0)
        if ok:
            for x in c["conflicts"]:
                if self.res.get(x, veh["id"]) != veh["id"]:
                    ok = False
                    break
        if ok and self.res.get(cid, veh["id"]) != veh["id"]:
            ok = False
        if ok:
            ex = occ.get(c["to"], ())
            if ex and ex[0][0] < self.p["length"] + self.p["s0"] + 1.0:
                ok = False
        if ok and dist <= stopd + 6.0:
            self.res[cid] = veh["id"]
            veh["reserved"] = cid
            return None
        if ok:
            return None
        return dist - 1.0

    def _release(self, veh):
        if veh["reserved"] is not None and self.res.get(veh["reserved"]) == veh["id"]:
            del self.res[veh["reserved"]]
        veh["reserved"] = None

    # ------------------------------------------------------------------------------------------ step
    def step(self):
        dt, p = self.dt, self.p
        t = self.step_i * dt
        sig = signal_states(self.sig, t)
        for sp in self.spawns:
            u = self.rng.next()
            if u < float(sp["rate_per_min"]) / 60.0 * dt:
                others = [g for g in self.gates if g != sp["node"]]
                dest = others[int(self.rng.next() * len(others))]
                li = int(self.rng.next() * 2)
                fac = 0.85 + 0.15 * self.rng.next()
                if len(self.v) >= self.maxv:
                    self.m["spawn_blocked"] += 1
                else:
                    self._spawn(sp["node"], dest, li, fac)
        self.v.sort(key=lambda o: o["id"])
        by = {o["id"]: o for o in self.v}
        occ = self._occupancy()
        acc, stopline = {}, {}
        for veh in self.v:
            sid = veh["path"][veh["k"]]
            seg = self.seg[sid]
            v0 = seg["speed_mps"] * veh["factor"]
            r = veh["v"] / v0
            a = p["a"] * (1.0 - r * r * r * r)
            if veh["k"] + 1 < len(veh["path"]):
                vn = self.seg[veh["path"][veh["k"] + 1]]["speed_mps"] * veh["factor"]
                d = seg["length"] - veh["s"]
                if veh["v"] > vn and d > 0.0:  # brake to reach the slower next segment's speed at its start
                    need = (veh["v"] * veh["v"] - vn * vn) / (2.0 * d)
                    if need >= 0.5 * p["b"]:
                        a = min(a, -need)
            gap, vl = self._leader(veh, occ, by)
            if gap is not None:
                a = min(a, idm(p, veh["v"], v0, gap, vl))
            sg = self._junction(veh, occ, sig)
            stopline[veh["id"]] = sg
            if sg is not None:
                a = min(a, idm(p, veh["v"], v0, sg, 0.0))
            acc[veh["id"]] = max(-p["b_max"], min(p["a"], a))
        keep = []
        for veh in self.v:
            v1 = max(0.0, veh["v"] + acc[veh["id"]] * dt)
            ds = 0.5 * (veh["v"] + v1) * dt
            veh["v"] = v1
            seg = self.seg[veh["path"][veh["k"]]]
            if stopline[veh["id"]] is not None and veh["s"] + ds > seg["length"]:
                self.m["stop_line_overruns"] += 1
                ds = seg["length"] - veh["s"] - 0.01
                veh["v"] = 0.0
            veh["s"] += ds
            gone = False
            while veh["s"] > self.seg[veh["path"][veh["k"]]]["length"]:
                cur = self.seg[veh["path"][veh["k"]]]
                veh["s"] -= cur["length"]
                if cur["kind"] == "connector":
                    self._release(veh)
                veh["k"] += 1
                if veh["k"] >= len(veh["path"]):
                    gone = True
                    break
                nxt = self.seg[veh["path"][veh["k"]]]
                if nxt["kind"] == "connector":
                    if veh["reserved"] != veh["path"][veh["k"]]:
                        self.res[veh["path"][veh["k"]]] = veh["id"]
                        veh["reserved"] = veh["path"][veh["k"]]
                    if sig.get(nxt["node"], {}).get(cur["edge"]) == "red":
                        self.m["red_entries"] += 1
            if gone:
                self._release(veh)
                self.m["despawned"] += 1
            else:
                keep.append(veh)
        self.v = keep
        self.step_i += 1
        self._measure()

    def _measure(self):
        by = {o["id"]: o for o in self.v}
        occ = self._occupancy()
        m = self.m
        for veh in self.v:
            gap, vl = self._leader(veh, occ, by)
            seg = self.seg[veh["path"][veh["k"]]]
            m["max_speed_ratio"] = max(m["max_speed_ratio"], veh["v"] / seg["speed_mps"])
            m["speed_sum"] += veh["v"]
            m["speed_samples"] += 1
            if gap is None:
                continue
            if gap < 0.0:
                m["collisions"] += 1
            m["min_gap_m"] = gap if m["min_gap_m"] is None else min(m["min_gap_m"], gap)
            if veh["v"] > vl:
                ttc = max(gap, 0.0) / (veh["v"] - vl)
                m["min_ttc_s"] = ttc if m["min_ttc_s"] is None else min(m["min_ttc_s"], ttc)
                if ttc < self.ttc_risk:
                    m["risk_vehicle_steps"] += 1
        on = {}
        for veh in self.v:
            sid = veh["path"][veh["k"]]
            if self.seg[sid]["kind"] == "connector":
                on.setdefault(self.seg[sid]["node"], []).append(sid)
        for node, cs in on.items():
            for i, a in enumerate(cs):
                for b in cs[i + 1:]:
                    if b in self.seg[a]["conflicts"]:
                        m["junction_conflicts"] += 1

    def vehicles(self):
        out = []
        for o in self.v:
            sid = o["path"][o["k"]]
            x, y, z = point_at(self.seg[sid]["points"], o["s"])
            out.append({"id": o["id"], "segment": sid, "s": o["s"], "v": o["v"], "x": x, "y": y, "z": z, "dest": o["dest"]})
        return out

    def report(self):
        m = dict(self.m)
        n = m.pop("speed_samples")
        m["mean_speed_mps"] = m.pop("speed_sum") / n if n else 0.0
        m.update({"steps": self.step_i, "time_s": self.step_i * self.dt, "active": len(self.v)})
        return m


@op("traffic.simulate", "T", "Deterministic fixed-timestep traffic simulation on a road network: lane-centerline following with IDM car-following, speed limits, acceleration / braking limits, seeded spawning at gates, routed trips (nav.road_route), fixed-time traffic signals, junction connector reservations with conflict sets, exit-lane blocking, despawning, and per-tick collision-risk measurement (gaps, TTC, junction conflicts, red entries).",
    params={"network": {"type": "object"}, "signals": {"type": "object", "default": {}, "doc": "{node: {phases: [{green: [edge ids], duration_s}], yellow_s, offset_s}}"},
            "spawns": {"type": "list", "default": [], "doc": "[{node (gate), rate_per_min}]"},
            "initial_vehicles": {"type": "list", "default": [], "doc": "[{origin, destination, lane_index, s, v, factor}]"},
            "steps": {"type": "integer", "min": 0, "max": 200000}, "dt": {"type": "number", "min": 0.005, "max": 0.5, "default": 0.05},
            "seed": {"type": "integer", "default": 1}, "driver": {"type": "object", "default": None, "doc": "IDM overrides: a, b, T, s0, length, b_max"},
            "max_vehicles": {"type": "integer", "min": 1, "max": 2000, "default": 40}, "lane_width": {"type": "number", "default": 3.5},
            "junction_radius": {"type": "number", "default": 8.0}, "trace_every": {"type": "integer", "min": 0, "default": 0}},
    returns={"type": "object", "doc": "{metrics: {spawned, despawned, active, collisions, junction_conflicts, red_entries, stop_line_overruns, min_gap_m, min_ttc_s, risk_vehicle_steps, max_speed_ratio, mean_speed_mps}, vehicles, trace?, checksum}"},
    validation=["same seed and inputs give the same checksum", "collisions, junction_conflicts and red_entries are 0 on the reference fixture"],
    failure_modes=[{"code": "E_SPAWN", "when": "spawn node is not a gate", "hint": "spawn at a degree-1 node"},
                   {"code": "E_SIGNAL", "when": "signal at an unknown node", "hint": "use network node ids"}])
def simulate(network, steps, signals=None, spawns=(), initial_vehicles=(), dt=0.05, seed=1, driver=None, max_vehicles=40, lane_width=3.5,
             junction_radius=8.0, trace_every=0):
    sim = TrafficSim(network, signals, spawns, initial_vehicles, seed, dt, lane_width, junction_radius, driver, max_vehicles)
    trace = []
    h = hashlib.sha256()
    for i in range(steps):
        sim.step()
        snap = [[o["id"], o["path"][o["k"]], round(o["s"], 6), round(o["v"], 6)] for o in sim.v]
        h.update(json.dumps(snap).encode())
        if trace_every and (i + 1) % trace_every == 0:
            trace.append({"t": sim.step_i * sim.dt, "vehicles": snap})
    out = {"metrics": sim.report(), "vehicles": sim.vehicles(), "checksum": h.hexdigest()[:16], "signals": signal_states(sim.sig, sim.step_i * sim.dt)}
    if trace_every:
        out["trace"] = trace
    return out


@op("traffic.signal_plan_validate", "T", "Validate a fixed-time signal plan against the lane graph: signalised nodes exist and are junctions, every incoming approach edge receives green in some phase, conflicting movements never share a green phase, and timings are positive.",
    params={"network": {"type": "object"}, "signals": {"type": "object"}, "lane_width": {"type": "number", "default": 3.5}, "junction_radius": {"type": "number", "default": 8.0}},
    returns={"type": "object", "doc": "{valid, cycles_s: {node: s}, errors, warnings}"})
def signal_plan_validate(network, signals, lane_width=3.5, junction_radius=8.0):
    lg = lane_graph(network, lane_width, junction_radius)
    err, warn, cyc = [], [], {}
    for node, sp in sorted(signals.items()):
        if node not in lg["nodes"] or lg["nodes"][node]["gate"]:
            err.append({"code": "E_SIGNAL", "message": f"{node}: not a junction", "hint": "signalise junction nodes only"})
            continue
        if any(float(ph.get("duration_s", 0)) <= 0 for ph in sp.get("phases", [])) or not sp.get("phases"):
            err.append({"code": "E_TIMING", "message": f"{node}: phases need positive duration_s", "hint": "give every phase a duration"})
            continue
        cyc[node] = sum(float(ph["duration_s"]) + float(sp.get("yellow_s", 3.0)) for ph in sp["phases"])
        approaches = sorted({lg["lanes"][l]["edge"] for l in lg["nodes"][node]["incoming"]})
        served = {e for ph in sp["phases"] for e in ph["green"]}
        for e in approaches:
            if e not in served:
                err.append({"code": "E_UNSERVED", "message": f"{node}: approach {e} never gets green", "hint": "add it to a phase"})
        for ph in sp["phases"]:
            g = set(ph["green"])
            for cid in lg["nodes"][node]["connectors"]:
                c = lg["connectors"][cid]
                if c["edge_in"] not in g:
                    continue
                for x in c["conflicts"]:
                    cx = lg["connectors"][x]
                    if cx["edge_in"] in g and cx["edge_in"] != c["edge_in"] and c["turn"] != "left" and cx["turn"] != "left":
                        err.append({"code": "E_CONFLICTING_GREEN", "message": f"{node}: {c['edge_in']} and {cx['edge_in']} cross while both green",
                                    "hint": "split them into separate phases"})
                    elif cx["edge_in"] in g and cx["edge_in"] != c["edge_in"]:
                        warn.append({"code": "W_PERMISSIVE", "message": f"{node}: permissive turn conflict {c['edge_in']} / {cx['edge_in']} (resolved by reservations)",
                                     "hint": "add a protected turn phase if needed"})
    uniq = []
    for w in warn:
        if w not in uniq:
            uniq.append(w)
    dedup = []
    for e in err:
        if e not in dedup:
            dedup.append(e)
    return {"valid": not dedup, "cycles_s": cyc, "errors": dedup, "warnings": uniq[:20]}
