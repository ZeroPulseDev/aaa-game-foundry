// Standalone compile-and-run fixture: vehicle_sim <case.txt>
// Reads parameters and an input schedule (text format written by foundry/production/conformance.py), runs the C++
// vehicle model at a fixed timestep and prints JSON {state, samples, steps, serialization_roundtrip} for comparison
// with the Python reference.
#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "foundry/contracts.hpp"
#include "foundry/vehicle_dynamics.hpp"

using namespace foundry;

struct Segment { double duration, throttle, brake, steer; bool has_mu; double mu; };

int main(int argc, char** argv) {
    if (argc < 2) { std::cerr << "usage: vehicle_sim <case.txt>\n"; return 2; }
    std::ifstream f(argv[1]);
    if (!f) { std::cerr << "cannot open case\n"; return 2; }
    VehicleParams p;
    double dt = 1.0 / 120.0;
    std::vector<Segment> segs;
    std::map<std::string, double*> num = {
        {"mass_kg", &p.mass_kg}, {"wheelbase_m", &p.wheelbase_m}, {"cg_to_front_m", &p.cg_to_front_m}, {"yaw_inertia_kgm2", &p.yaw_inertia_kgm2},
        {"max_steer_deg", &p.max_steer_deg}, {"steer_rate_deg_s", &p.steer_rate_deg_s}, {"steer_speed_reduction", &p.steer_speed_reduction},
        {"cornering_stiffness_front", &p.cornering_stiffness_front}, {"cornering_stiffness_rear", &p.cornering_stiffness_rear}, {"mu", &p.mu},
        {"cda_m2", &p.cda_m2}, {"air_density", &p.air_density}, {"rolling_resistance", &p.rolling_resistance}, {"wheel_radius_m", &p.wheel_radius_m},
        {"max_torque_nm", &p.max_torque_nm}, {"max_power_kw", &p.max_power_kw}, {"final_drive", &p.final_drive},
        {"drivetrain_efficiency", &p.drivetrain_efficiency}, {"shift_rpm", &p.shift_rpm}, {"awd_front_share", &p.awd_front_share},
        {"max_brake_decel_g", &p.max_brake_decel_g}, {"brake_bias_front", &p.brake_bias_front}, {"traction_control", &p.traction_control},
        {"abs_fraction", &p.abs_fraction}, {"steer_grip_assist", &p.steer_grip_assist}, {"dt", &dt}};
    std::string line;
    while (std::getline(f, line)) {
        std::istringstream ss(line);
        std::string k;
        if (!(ss >> k)) continue;
        if (k == "gear_ratios") { p.gear_ratios.clear(); double g; while (ss >> g) p.gear_ratios.push_back(g); }
        else if (k == "kinematic_blend_mps") { ss >> p.kinematic_blend_mps[0] >> p.kinematic_blend_mps[1]; }
        else if (k == "drive") { ss >> p.drive; }
        else if (k == "segment") {
            Segment s{}; std::string mu;
            ss >> s.duration >> s.throttle >> s.brake >> s.steer >> mu;
            s.has_mu = mu != "default";
            s.mu = s.has_mu ? std::stod(mu) : 0.0;
            segs.push_back(s);
        } else if (num.count(k)) { ss >> *num[k]; }
        else { std::cerr << "unknown key " << k << "\n"; return 2; }
    }
    VehicleState s;
    int steps = 0;
    std::ostringstream samples;
    samples << "[";
    bool first = true;
    for (const auto& sg : segs) {
        const int n = static_cast<int>(std::nearbyint(sg.duration / dt));  // round-half-even, as Python round()
        for (int i = 0; i < n; ++i) {
            vehicle_step(p, s, sg.throttle, sg.brake, sg.steer, sg.has_mu ? sg.mu : p.mu, dt);
            ++steps;
            if (!std::isfinite(s.x) || !std::isfinite(s.vx)) { std::cerr << "E_UNSTABLE\n"; return 3; }
            if (steps % 60 == 0) {
                samples << (first ? "" : ",") << "[" << fmt17(s.t) << "," << fmt17(s.x) << "," << fmt17(s.y) << "," << fmt17(s.yaw) << "," << fmt17(s.vx)
                        << "," << fmt17(s.vy) << "," << fmt17(s.yaw_rate) << "," << fmt17(s.steer) << "," << s.gear << "]";
                first = false;
            }
        }
    }
    samples << "]";
    const std::string blob = serialize_state(s);
    auto back = deserialize_state(blob);
    const bool rt = back.ok() && back.value->x == s.x && back.value->vx == s.vx && back.value->yaw == s.yaw && back.value->gear == s.gear &&
                    back.value->odometer == s.odometer;
    std::size_t p0 = blob.find("\"state\":") + 8;
    std::cout << "{\"state\":" << blob.substr(p0, blob.size() - p0 - 1) << ",\"samples\":" << samples.str() << ",\"steps\":" << steps
              << ",\"serialization_roundtrip\":" << (rt ? "true" : "false") << "}";
    return 0;
}
