// AAA Game Foundry — shared C++ data contracts (header-only, C++17, no dependencies).
//
// Field names and units mirror the versioned JSON schemas in foundry/schemas/departments/ (schema id noted per type);
// tests/test_runtime_foundations.py checks the field lists against the schemas. These are data contracts and
// serialisation boundaries; the only compiled simulation in this batch is vehicle_dynamics.hpp.
#pragma once

#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace foundry {

// --------------------------------------------------------------------------------------------- identifiers
// Entity ids are 32-bit, allocated monotonically from 1 by the ECS (0 = invalid); never reused within a session.
using EntityId = std::uint32_t;
constexpr EntityId kInvalidEntity = 0;

// Structured error shared by every boundary (codes as in the Python op contracts, e.g. E_UNREACHABLE).
struct Error {
    std::string code;
    std::string message;
    std::string hint;
};

// Fixed-step simulation configuration (gameplay.fixed_step_schedule): whole steps of dt, at most max_substeps per
// frame; excess whole steps are dropped; alpha = remainder / dt for render interpolation.
struct FixedStepConfig {
    double dt = 1.0 / 120.0;
    int max_substeps = 8;
};

struct FixedStepper {
    FixedStepConfig cfg;
    double acc = 0.0;
    long long dropped = 0;
    template <class StepFn>
    double advance(double frame_dt, StepFn&& step) {
        acc += frame_dt;
        int n = 0;
        while (acc >= cfg.dt && n < cfg.max_substeps) { acc -= cfg.dt; ++n; step(cfg.dt); }
        if (acc >= cfg.dt) {
            long long k = static_cast<long long>(acc / cfg.dt);
            dropped += k;
            acc = acc - k * cfg.dt;
            if (acc < 0.0) acc = 0.0;
        }
        return acc / cfg.dt;
    }
};

// ------------------------------------------------------------------------------ vehicle (aaa-foundry/vehicle/1)
struct VehicleParams {  // $defs/params
    double mass_kg = 1400.0, wheelbase_m = 2.6, cg_to_front_m = 1.15, yaw_inertia_kgm2 = 2200.0;
    double max_steer_deg = 32.0, steer_rate_deg_s = 360.0, steer_speed_reduction = 0.0;
    double cornering_stiffness_front = 80000.0, cornering_stiffness_rear = 90000.0, mu = 1.0;
    double cda_m2 = 0.68, air_density = 1.225, rolling_resistance = 0.012, wheel_radius_m = 0.33;
    double max_torque_nm = 400.0, max_power_kw = 220.0;
    std::vector<double> gear_ratios{3.5, 2.3, 1.6, 1.25, 1.0, 0.82};
    double final_drive = 3.7, drivetrain_efficiency = 0.9, shift_rpm = 6500.0;
    std::string drive = "rwd";  // rwd | fwd | awd
    double awd_front_share = 0.4, max_brake_decel_g = 1.2, brake_bias_front = 0.65;
    std::array<double, 2> kinematic_blend_mps{1.5, 3.0};
    double traction_control = 0.8, abs_fraction = 0.9;  // basic TC / ABS: usable fraction of axle friction
    double steer_grip_assist = 0.0;                      // 0 = off; else cap lock at the grip-limited angle
};

struct VehicleState {  // $defs/state (serialised as aaa-foundry/vehicle-state/1)
    double x = 0, y = 0, yaw = 0, vx = 0, vy = 0, yaw_rate = 0, steer = 0;
    int gear = 1;
    double t = 0, odometer = 0;
};

struct VehicleInput {  // $defs/input; steer -1 = full left, +1 = full right (road-wheel angle is CCW-positive)
    double throttle = 0, brake = 0, steer = 0;
    bool handbrake = false;
};

// ------------------------------------------------------------------- road network (aaa-foundry/road_network/1)
struct RoadEdge {
    std::string id, a, b;
    std::vector<std::array<double, 3>> points;  // interior polyline points
    double speed_kph = 50.0;
    int lanes = 1;
    std::optional<int> lanes_forward, lanes_reverse;
    std::string direction = "both";  // both | forward | reverse
};

struct RoadNetwork {
    std::map<std::string, std::array<double, 3>> nodes;
    std::vector<RoadEdge> edges;
};

// ------------------------------------------------------------------------- navigation (aaa-foundry/navigation/1)
struct GridCell { int x = 0, y = 0; };

struct NavResult {  // $defs/result
    std::vector<GridCell> path;
    double cost = 0, length = 0;
    int expanded = 0;
};

struct RouteEdgeRef { std::string id; char dir = 'f'; };

struct RouteResult {  // $defs/route
    std::vector<std::string> nodes;
    std::vector<RouteEdgeRef> edges;
    double length_m = 0, time_s = 0, cost = 0;
};

// Either a value or a structured error (C++17 stand-in for std::expected).
template <class T>
struct Result {
    std::optional<T> value;
    std::optional<Error> error;
    bool ok() const { return value.has_value(); }
};

// ------------------------------------------------------------------------------------------- serialisation
inline std::string fmt17(double v) {
    char b[40];
    std::snprintf(b, sizeof b, "%.17g", v);
    return b;
}

// Canonical (sorted keys, no spaces) JSON identical in key order to the Python serialize_state.
inline std::string serialize_state(const VehicleState& s) {
    std::string o = "{\"schema\":\"aaa-foundry/vehicle-state/1\",\"state\":{";
    o += "\"gear\":" + std::to_string(s.gear);
    o += ",\"odometer\":" + fmt17(s.odometer) + ",\"steer\":" + fmt17(s.steer) + ",\"t\":" + fmt17(s.t);
    o += ",\"vx\":" + fmt17(s.vx) + ",\"vy\":" + fmt17(s.vy) + ",\"x\":" + fmt17(s.x) + ",\"y\":" + fmt17(s.y);
    o += ",\"yaw\":" + fmt17(s.yaw) + ",\"yaw_rate\":" + fmt17(s.yaw_rate) + "}}";
    return o;
}

// Minimal reader for the state blob (flat numeric object); returns an E_SCHEMA error on mismatch.
inline Result<VehicleState> deserialize_state(const std::string& j) {
    Result<VehicleState> r;
    if (j.find("\"schema\":\"aaa-foundry/vehicle-state/1\"") == std::string::npos) {
        r.error = Error{"E_SCHEMA", "unsupported vehicle state schema", "serialise with schema aaa-foundry/vehicle-state/1"};
        return r;
    }
    auto num = [&](const char* key, double& out) -> bool {
        std::string k = std::string("\"") + key + "\":";
        auto p = j.find(k);
        if (p == std::string::npos) return false;
        out = std::strtod(j.c_str() + p + k.size(), nullptr);
        return true;
    };
    VehicleState s;
    double gear = 0;
    bool ok = num("x", s.x) && num("y", s.y) && num("yaw", s.yaw) && num("vx", s.vx) && num("vy", s.vy) && num("yaw_rate", s.yaw_rate) &&
              num("steer", s.steer) && num("gear", gear) && num("t", s.t) && num("odometer", s.odometer);
    if (!ok) {
        r.error = Error{"E_SCHEMA", "vehicle state misses a key", "store every state key"};
        return r;
    }
    s.gear = static_cast<int>(gear);
    r.value = s;
    return r;
}

}  // namespace foundry
