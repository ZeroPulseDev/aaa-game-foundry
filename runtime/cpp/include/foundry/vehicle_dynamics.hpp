// AAA Game Foundry — standalone C++ port of the vehicle-dynamics reference model (foundry/production/vehicle.py).
// Header-only, C++17. Operation order mirrors the Python and JavaScript implementations; compile without FMA
// contraction (MSVC /fp:precise, GCC/Clang -ffp-contract=off) to keep results within the documented 1e-6 tolerance.
// Model assumptions and limitations: see foundry/production/vehicle.py (single-track, no load transfer / suspension).
#pragma once

#include <algorithm>
#include <cmath>

#include "contracts.hpp"

namespace foundry {

constexpr double kG = 9.81;
constexpr double kPi = 3.14159265358979323846;

struct StepDiagnostics { double a_lat = 0, rpm = 0; };

inline double clampd(double v, double lo, double hi) { return std::min(std::max(v, lo), hi); }

inline StepDiagnostics vehicle_step(const VehicleParams& p, VehicleState& s, double throttle, double brake, double steer, double mu, double dt) {
    const double m = p.mass_kg, L = p.wheelbase_m, a = p.cg_to_front_m, b = L - a;
    throttle = clampd(throttle, 0.0, 1.0);
    brake = clampd(brake, 0.0, 1.0);
    steer = clampd(steer, -1.0, 1.0);
    double vx = s.vx, vy = s.vy, r = s.yaw_rate;
    double target = -steer * p.max_steer_deg * kPi / 180.0 / (1.0 + p.steer_speed_reduction * vx);  // input +1 = right
    if (p.steer_grip_assist > 0.0 && vx > 1.0) {
        const double lim = std::atan(L * p.steer_grip_assist * mu * kG / (vx * vx));
        target = std::max(-lim, std::min(lim, target));
    }
    const double dmax = p.steer_rate_deg_s * kPi / 180.0 * dt;
    const double d = s.steer + clampd(target - s.steer, -dmax, dmax);
    const double fzf = m * kG * b / L, fzr = m * kG * a / L;
    const double wheel_rpm = vx / p.wheel_radius_m * 60.0 / (2.0 * kPi);
    const auto& ratios = p.gear_ratios;
    int gear = static_cast<int>(ratios.size());
    for (size_t i = 0; i < ratios.size(); ++i) {
        if (wheel_rpm * ratios[i] * p.final_drive <= p.shift_rpm) { gear = static_cast<int>(i) + 1; break; }
    }
    const double rpm = wheel_rpm * ratios[gear - 1] * p.final_drive;
    double fdrive = 0.0;
    if (rpm <= p.shift_rpm * 1.02) {
        const double f_torque = p.max_torque_nm * ratios[gear - 1] * p.final_drive * p.drivetrain_efficiency / p.wheel_radius_m;
        const double f_power = p.max_power_kw * 1000.0 * p.drivetrain_efficiency / std::max(vx, 0.5);
        fdrive = throttle * std::min(f_torque, f_power);
    }
    double dr, df;
    if (p.drive == "rwd") { dr = fdrive; df = 0.0; }
    else if (p.drive == "fwd") { dr = 0.0; df = fdrive; }
    else { df = fdrive * p.awd_front_share; dr = fdrive - df; }
    const double fb = vx > 0.0 ? brake * m * kG * p.max_brake_decel_g : 0.0;
    const double tc = p.traction_control, ab = p.abs_fraction;
    double fxf = std::min(df, tc * mu * fzf) - std::min(fb * p.brake_bias_front, ab * mu * fzf);
    double fxr = std::min(dr, tc * mu * fzr) - std::min(fb * (1.0 - p.brake_bias_front), ab * mu * fzr);
    fxf = std::max(-mu * fzf, std::min(mu * fzf, fxf));
    fxr = std::max(-mu * fzr, std::min(mu * fzr, fxr));
    const double vxe = std::max(vx, 0.5);
    const double af = d - std::atan2(vy + a * r, vxe);
    const double ar = -std::atan2(vy - b * r, vxe);
    const double fyf_max = std::sqrt(std::max(0.0, (mu * fzf) * (mu * fzf) - fxf * fxf));
    const double fyr_max = std::sqrt(std::max(0.0, (mu * fzr) * (mu * fzr) - fxr * fxr));
    const double fyf = std::max(-fyf_max, std::min(fyf_max, p.cornering_stiffness_front * af));
    const double fyr = std::max(-fyr_max, std::min(fyr_max, p.cornering_stiffness_rear * ar));
    const double fdrag = 0.5 * p.air_density * p.cda_m2 * vx * std::fabs(vx);
    const double froll = vx > 0.0 ? p.rolling_resistance * m * kG : 0.0;
    const double cd = std::cos(d), sd = std::sin(d);
    const double ax = (fxr + fxf * cd - fyf * sd - fdrag - froll) / m + vy * r;
    const double ay = (fyr + fyf * cd + fxf * sd) / m - vx * r;
    const double rdot = (a * (fyf * cd + fxf * sd) - b * fyr) / p.yaw_inertia_kgm2;
    vx = vx + ax * dt;
    vy = vy + ay * dt;
    r = r + rdot * dt;
    if (vx < 0.0) vx = 0.0;
    const double lo = p.kinematic_blend_mps[0], hi = p.kinematic_blend_mps[1];
    const double w = clampd((vx - lo) / (hi - lo), 0.0, 1.0);
    const double rk = vx * std::tan(d) / L;
    vy = w * vy + (1.0 - w) * b * rk;
    r = w * r + (1.0 - w) * rk;
    const double yaw = s.yaw + r * dt;
    const double cy = std::cos(yaw), sy = std::sin(yaw);
    s.x += (vx * cy - vy * sy) * dt;
    s.y += (vx * sy + vy * cy) * dt;
    s.yaw = yaw; s.vx = vx; s.vy = vy; s.yaw_rate = r; s.steer = d; s.gear = gear;
    s.t += dt;
    s.odometer += std::sqrt(vx * vx + vy * vy) * dt;
    return {(fyr + fyf * cd + fxf * sd) / m, rpm};
}

inline void vehicle_step(const VehicleParams& p, VehicleState& s, const VehicleInput& in, double mu, double dt) {
    vehicle_step(p, s, in.throttle, in.brake, in.steer, mu, dt);
}

}  // namespace foundry
