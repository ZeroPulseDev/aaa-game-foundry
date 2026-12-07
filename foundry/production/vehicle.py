"""Vehicle dynamics reference model (deterministic, fixed timestep).

Model: planar single-track ("bicycle") model with three degrees of freedom (body-frame vx, vy, yaw rate) plus
position / heading.
  * static axle loads from the CG position (no load transfer, no suspension, no pitch / roll);
  * linear tyre cornering stiffness per axle, saturated by a friction circle mu * Fz shared with the axle's
    longitudinal force (drive or brake);
  * drivetrain: constant peak torque through automatic speed-scheduled gears and final drive, capped by peak power
    and by axle traction; RWD / FWD / AWD split; no clutch, engine inertia or differential model;
  * brakes: total capacity as a deceleration (g) with front bias; no reverse gear (vx >= 0);
  * basic traction control / ABS: drive and brake force may use at most traction_control (default 0.8) /
    abs_fraction (default 0.9) of each axle's friction mu * Fz, which reserves lateral grip (set 1.0 to disable;
    at 1.0 a traction-limited axle has no lateral capacity left and spins / ploughs);
  * optional steering grip assist (steer_grip_assist, default 0 = off): caps the road-wheel angle at
    atan(L * assist * mu * g / vx^2), the kinematic angle for assist * mu * g lateral acceleration (arcade aid);
  * aerodynamic drag 0.5 rho CdA v^2 and rolling resistance Crr m g; no downforce;
  * steering: input steer -1 (full left) .. +1 (full right), the game input convention; the road-wheel angle is
    positive to the left (counter-clockwise, z up), so +1 gives a negative angle; rate limit and optional speed
    reduction (Ackermann geometry is collapsed into one front wheel);
  * below ~1.5-3 m/s the state is blended toward the kinematic bicycle model (slip angles are singular at rest);
  * semi-implicit Euler at a fixed timestep (default 1/120 s).
It is suitable for arcade / reference handling and as a cross-engine determinism oracle. It is NOT a
simulation-grade tyre model (no Pacejka / combined-slip curves, no relaxation length), has no suspension or load
transfer, and makes no claim of matching a commercial racing simulator.
"""
from __future__ import annotations

import hashlib
import json
import math

from ..modeling.registry import OpError, op

G = 9.81
DEFAULTS = {"mass_kg": 1400.0, "wheelbase_m": 2.6, "cg_to_front_m": 1.15, "yaw_inertia_kgm2": 2200.0, "max_steer_deg": 32.0,
            "steer_rate_deg_s": 360.0, "steer_speed_reduction": 0.0, "cornering_stiffness_front": 80000.0, "cornering_stiffness_rear": 90000.0,
            "mu": 1.0, "cda_m2": 0.68, "air_density": 1.225, "rolling_resistance": 0.012, "wheel_radius_m": 0.33,
            "max_torque_nm": 400.0, "max_power_kw": 220.0, "gear_ratios": [3.5, 2.3, 1.6, 1.25, 1.0, 0.82], "final_drive": 3.7,
            "drivetrain_efficiency": 0.9, "shift_rpm": 6500.0, "drive": "rwd", "awd_front_share": 0.4, "max_brake_decel_g": 1.2,
            "brake_bias_front": 0.65, "kinematic_blend_mps": [1.5, 3.0],
            "traction_control": 0.8, "abs_fraction": 0.9, "steer_grip_assist": 0.0}
STATE_KEYS = ("x", "y", "yaw", "vx", "vy", "yaw_rate", "steer", "gear", "t", "odometer")


def params_with_defaults(params):
    p = dict(DEFAULTS)
    p.update(params or {})
    err = []
    for k in ("mass_kg", "wheelbase_m", "yaw_inertia_kgm2", "cornering_stiffness_front", "cornering_stiffness_rear", "wheel_radius_m",
              "max_torque_nm", "max_power_kw", "final_drive", "shift_rpm"):
        if not isinstance(p[k], (int, float)) or p[k] <= 0:
            err.append({"code": "E_PARAM", "message": f"{k} must be > 0", "hint": f"set a positive {k}"})
    if not (0 < p["cg_to_front_m"] < p["wheelbase_m"]):
        err.append({"code": "E_CG", "message": "cg_to_front_m must lie inside the wheelbase", "hint": "0 < cg_to_front_m < wheelbase_m"})
    if not (0.05 <= p["mu"] <= 2.0):
        err.append({"code": "E_PARAM", "message": "mu outside [0.05, 2.0]", "hint": "dry asphalt ~1.0, wet ~0.7, snow ~0.3"})
    if p["drive"] not in ("rwd", "fwd", "awd"):
        err.append({"code": "E_PARAM", "message": "drive must be rwd, fwd or awd", "hint": "pick a drivetrain layout"})
    if not p["gear_ratios"] or any(g <= 0 for g in p["gear_ratios"]) or any(b >= a for a, b in zip(p["gear_ratios"], p["gear_ratios"][1:])):
        err.append({"code": "E_GEARS", "message": "gear_ratios must be positive and strictly decreasing", "hint": "e.g. [3.5, 2.3, 1.6, 1.25, 1.0]"})
    if not (0 < p["traction_control"] <= 1 and 0 < p["abs_fraction"] <= 1):
        err.append({"code": "E_PARAM", "message": "traction_control and abs_fraction must be in (0, 1]", "hint": "0.8 / 0.9 typical; 1.0 disables"})
    if not (0 <= p["brake_bias_front"] <= 1):
        err.append({"code": "E_PARAM", "message": "brake_bias_front outside [0, 1]", "hint": "typical 0.6-0.7"})
    return p, err


def new_state(x=0.0, y=0.0, yaw=0.0, vx=0.0):
    return {"x": float(x), "y": float(y), "yaw": float(yaw), "vx": float(vx), "vy": 0.0, "yaw_rate": 0.0, "steer": 0.0, "gear": 1, "t": 0.0, "odometer": 0.0}


def serialize_state(state):
    """Canonical, versioned state blob (schema aaa-foundry/vehicle-state/1)."""
    return json.dumps({"schema": "aaa-foundry/vehicle-state/1", "state": {k: state[k] for k in STATE_KEYS}}, sort_keys=True, separators=(",", ":"))


def deserialize_state(blob):
    d = json.loads(blob)
    if d.get("schema") != "aaa-foundry/vehicle-state/1":
        raise OpError("E_SCHEMA", f"unsupported vehicle state schema {d.get('schema')!r}", "serialise with vehicle.simulate (schema aaa-foundry/vehicle-state/1)")
    s = d["state"]
    missing = [k for k in STATE_KEYS if k not in s]
    if missing:
        raise OpError("E_SCHEMA", f"vehicle state misses {missing}", "store every state key")
    return s


def step(p, s, throttle, brake, steer, mu, dt, *, extended=None):
    """Advance state s in place by dt; returns diagnostics. Operation order is mirrored by the JS and C++ ports."""
    m, L, a = p["mass_kg"], p["wheelbase_m"], p["cg_to_front_m"]
    b = L - a
    throttle = min(max(throttle, 0.0), 1.0)
    brake = min(max(brake, 0.0), 1.0)
    steer = min(max(steer, -1.0), 1.0)
    vx, vy, r = s["vx"], s["vy"], s["yaw_rate"]
    # steering (rate limited)
    target = -steer * p["max_steer_deg"] * math.pi / 180.0 / (1.0 + p["steer_speed_reduction"] * vx)  # input +1 = right = negative (clockwise) angle
    if p["steer_grip_assist"] > 0.0 and vx > 1.0:  # optional arcade assist: cap lock at the grip-limited kinematic angle
        lim = math.atan(L * p["steer_grip_assist"] * mu * G / (vx * vx))
        target = max(-lim, min(lim, target))
    dmax = p["steer_rate_deg_s"] * math.pi / 180.0 * dt
    d = s["steer"] + min(max(target - s["steer"], -dmax), dmax)
    # loads
    fzf = m * G * b / L
    fzr = m * G * a / L
    if extended is not None:
        transfer=m*extended['acceleration']*extended['cg_height_m']/L
        fzf=max(m*G*.08,min(m*G*.92,fzf-transfer))
        fzr=m*G-fzf
    # drivetrain (speed-scheduled automatic gearbox)
    wheel_rpm = vx / p["wheel_radius_m"] * 60.0 / (2.0 * math.pi)
    ratios = p["gear_ratios"]
    gear = len(ratios)
    for i in range(len(ratios)):
        if wheel_rpm * ratios[i] * p["final_drive"] <= p["shift_rpm"]:
            gear = i + 1
            break
    rpm = wheel_rpm * ratios[gear - 1] * p["final_drive"]
    fdrive = 0.0
    if rpm <= p["shift_rpm"] * 1.02:
        f_torque = p["max_torque_nm"] * ratios[gear - 1] * p["final_drive"] * p["drivetrain_efficiency"] / p["wheel_radius_m"]
        f_power = p["max_power_kw"] * 1000.0 * p["drivetrain_efficiency"] / max(vx, 0.5)
        fdrive = throttle * min(f_torque, f_power)
    if p["drive"] == "rwd":
        dr, df = fdrive, 0.0
    elif p["drive"] == "fwd":
        dr, df = 0.0, fdrive
    else:
        df = fdrive * p["awd_front_share"]
        dr = fdrive - df
    fb = brake * m * G * p["max_brake_decel_g"] if vx > 0.0 else 0.0
    tc, ab = p["traction_control"], p["abs_fraction"]
    fxf = min(df, tc * mu * fzf) - min(fb * p["brake_bias_front"], ab * mu * fzf)
    fxr = min(dr, tc * mu * fzr) - min(fb * (1.0 - p["brake_bias_front"]), ab * mu * fzr)
    fxf = max(-mu * fzf, min(mu * fzf, fxf))
    fxr = max(-mu * fzr, min(mu * fzr, fxr))
    # tyres (linear + friction circle)
    vxe = max(vx, 0.5)
    af = d - math.atan2(vy + a * r, vxe)
    ar = -math.atan2(vy - b * r, vxe)
    fyf_max = math.sqrt(max(0.0, (mu * fzf) * (mu * fzf) - fxf * fxf))
    fyr_max = math.sqrt(max(0.0, (mu * fzr) * (mu * fzr) - fxr * fxr))
    if extended is None:
        fyf = max(-fyf_max, min(fyf_max, p["cornering_stiffness_front"] * af))
        fyr = max(-fyr_max, min(fyr_max, p["cornering_stiffness_rear"] * ar))
    else:
        fyf=fyf_max*math.tanh(p["cornering_stiffness_front"]*af/max(1.,fyf_max))
        fyr=fyr_max*math.tanh(p["cornering_stiffness_rear"]*ar/max(1.,fyr_max))
    # resistances
    fdrag = 0.5 * p["air_density"] * p["cda_m2"] * vx * abs(vx)
    froll = p["rolling_resistance"] * m * G if vx > 0.0 else 0.0
    cd, sd = math.cos(d), math.sin(d)
    ax = (fxr + fxf * cd - fyf * sd - fdrag - froll) / m + vy * r
    ay = (fyr + fyf * cd + fxf * sd) / m - vx * r
    rdot = (a * (fyf * cd + fxf * sd) - b * fyr) / p["yaw_inertia_kgm2"]
    vx = vx + ax * dt
    vy = vy + ay * dt
    r = r + rdot * dt
    if vx < 0.0:
        vx = 0.0
    lo, hi = p["kinematic_blend_mps"]
    w = min(max((vx - lo) / (hi - lo), 0.0), 1.0)
    rk = vx * math.tan(d) / L
    vy = w * vy + (1.0 - w) * b * rk
    r = w * r + (1.0 - w) * rk
    yaw = s["yaw"] + r * dt
    cy, sy = math.cos(yaw), math.sin(yaw)
    s["x"] += (vx * cy - vy * sy) * dt
    s["y"] += (vx * sy + vy * cy) * dt
    s["yaw"], s["vx"], s["vy"], s["yaw_rate"], s["steer"], s["gear"] = yaw, vx, vy, r, d, gear
    s["t"] += dt
    s["odometer"] += math.sqrt(vx * vx + vy * vy) * dt
    result={"a_lat": (fyr + fyf * cd + fxf * sd) / m, "a_long": ax - vy * r, "rpm": rpm, "slip_front": af, "slip_rear": ar}
    if extended is not None:
        result.update(axle_load_n=[fzf,fzr],long_force_n=[fxf,fxr],lateral_force_n=[fyf,fyr],
                      lateral_slip_rad=[af,ar])
    return result


def expand_segments(segments, dt):
    """[{duration_s, throttle, brake, steer, mu}] -> per-step input tuples (steps = round(duration / dt))."""
    out = []
    for sg in segments:
        n = int(round(float(sg["duration_s"]) / dt))
        out += [(float(sg.get("throttle", 0.0)), float(sg.get("brake", 0.0)), float(sg.get("steer", 0.0)), sg.get("mu"))] * n
    return out


def run(params, segments, dt=1 / 120, state=None, sample_every=0):
    p, err = params_with_defaults(params)
    if err:
        raise OpError(err[0]["code"], err[0]["message"], err[0]["hint"])
    s = dict(state) if state else new_state()
    samples, metrics = [], {"max_speed_mps": 0.0, "max_abs_lat_g": 0.0, "t_0_100_s": None, "finite": True}
    h = hashlib.sha256()
    for i, (th, br, st, mu) in enumerate(expand_segments(segments, dt)):
        diag = step(p, s, th, br, st, p["mu"] if mu is None else float(mu), dt)
        v = math.sqrt(s["vx"] * s["vx"] + s["vy"] * s["vy"])
        metrics["max_speed_mps"] = max(metrics["max_speed_mps"], v)
        metrics["max_abs_lat_g"] = max(metrics["max_abs_lat_g"], abs(diag["a_lat"]) / G)
        if metrics["t_0_100_s"] is None and v >= 100 / 3.6:
            metrics["t_0_100_s"] = s["t"]
        if not all(math.isfinite(s[k]) for k in STATE_KEYS):
            metrics["finite"] = False
            raise OpError("E_UNSTABLE", f"non-finite state at t={s['t']:.3f}", "reduce dt or check parameters")
        if sample_every and (i + 1) % sample_every == 0:
            samples.append([s["t"], s["x"], s["y"], s["yaw"], s["vx"], s["vy"], s["yaw_rate"], s["steer"], s["gear"]])
        h.update(f"{s['x']:.9e},{s['y']:.9e},{s['yaw']:.9e},{s['vx']:.9e}".encode())
    return s, samples, metrics, h.hexdigest()[:16]


@op("vehicle.validate_params", "Y", "Validate vehicle-dynamics parameters (mass, wheelbase, CG, inertia, tyre stiffness, friction, drag, rolling resistance, drivetrain, brakes) and report derived handling quantities: static axle loads, understeer gradient, characteristic / critical speed, power-limited top speed.",
    params={"params": {"type": "object", "doc": "overrides of the defaults (see foundry/production/vehicle.py DEFAULTS)"}},
    returns={"type": "object", "doc": "{valid, errors, params, derived: {front_load_fraction, understeer_gradient_rad_per_mps2, characteristic_speed_mps | critical_speed_mps, top_speed_mps}}"})
def validate_params(params):
    p, err = params_with_defaults(params)
    if err:
        return {"valid": False, "errors": err, "params": p, "derived": None}
    m, L, a = p["mass_kg"], p["wheelbase_m"], p["cg_to_front_m"]
    b = L - a
    wf, wr = m * G * b / L, m * G * a / L
    K = (wf / p["cornering_stiffness_front"] - wr / p["cornering_stiffness_rear"]) / G  # rad per (m/s^2)
    der = {"front_load_fraction": b / L, "understeer_gradient_rad_per_mps2": K}
    if K > 0:
        der["characteristic_speed_mps"] = math.sqrt(L / K)
    elif K < 0:
        der["critical_speed_mps"] = math.sqrt(-L / K)
    P = p["max_power_kw"] * 1000.0 * p["drivetrain_efficiency"]
    v = 10.0
    for _ in range(100):  # P = (0.5 rho CdA v^2 + Crr m g) v  (Newton)
        f = 0.5 * p["air_density"] * p["cda_m2"] * v ** 3 + p["rolling_resistance"] * m * G * v - P
        df = 1.5 * p["air_density"] * p["cda_m2"] * v ** 2 + p["rolling_resistance"] * m * G
        v -= f / df
    vmax_gear = p["shift_rpm"] * 1.02 / (p["gear_ratios"][-1] * p["final_drive"]) * 2 * math.pi / 60 * p["wheel_radius_m"]
    der["top_speed_mps"] = min(v, vmax_gear)
    der["top_speed_limited_by"] = "power" if v < vmax_gear else "gearing"
    warn = []
    if K < 0:
        warn.append({"code": "W_OVERSTEER", "message": f"oversteer: unstable above {der['critical_speed_mps']:.1f} m/s", "hint": "increase rear cornering stiffness or move the CG forward"})
    return {"valid": True, "errors": [], "warnings": warn, "params": p, "derived": der}


@op("vehicle.simulate", "Y", "Deterministic fixed-timestep vehicle-dynamics simulation (single-track model, friction-circle tyre saturation, drivetrain with automatic gears, brakes with bias, drag, rolling resistance, per-segment surface friction, low-speed kinematic blend) from an input schedule; returns the final serialisable state, optional samples, handling metrics and a replay checksum.",
    params={"params": {"type": "object", "default": {}}, "segments": {"type": "list", "min_items": 1, "doc": "[{duration_s, throttle 0..1, brake 0..1, steer -1 (left)..+1 (right), mu?}]"},
            "dt": {"type": "number", "min": 1e-4, "max": 0.05, "default": 1 / 120}, "state": {"type": "object", "default": None, "doc": "resume from a state (vehicle-state/1 'state' object)"},
            "sample_every": {"type": "integer", "min": 0, "default": 0, "doc": "record [t, x, y, yaw, vx, vy, yaw_rate, steer, gear] every N steps"}},
    returns={"type": "object", "doc": "{state, state_blob, samples?, metrics: {max_speed_mps, max_abs_lat_g, t_0_100_s, finite}, checksum, steps}"},
    validation=["replaying the same inputs gives the same checksum", "resuming from a serialised state reproduces an uninterrupted run"],
    failure_modes=[{"code": "E_UNSTABLE", "when": "state became non-finite", "hint": "reduce dt or check parameters"},
                   {"code": "E_CG", "when": "CG outside the wheelbase", "hint": "0 < cg_to_front_m < wheelbase_m"}])
def simulate(segments, params=None, dt=1 / 120, state=None, sample_every=0):
    s, samples, metrics, chk = run(params, segments, dt, state, sample_every)
    out = {"state": s, "state_blob": serialize_state(s), "metrics": metrics, "checksum": chk, "steps": len(expand_segments(segments, dt))}
    if sample_every:
        out["samples"] = samples
    return out
