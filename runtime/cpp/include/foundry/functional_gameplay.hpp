// Stage 6 native interop. Geometry, sweep tests and persistence are owned by the caller.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <string_view>

namespace foundry {

inline constexpr std::string_view kGameplayCheckpointSchema = "aaa-foundry/gameplay-checkpoint/1";
inline constexpr std::string_view kFunctionalAssetSchema = "aaa-foundry/functional-asset/1";

struct MechanismState {
    double progress = 0;  // normalized fraction along authored delta_m
    int target = 0;       // closed/rest = 0, open/active = 1
    bool active = false;
    bool spent = false;
    int hp = 0;
};

struct MechanismTravel {
    std::array<double, 3> delta_m{};
    double speed_mps = 0;
};

// The pointer-free state maps directly to the Stage 6 checkpoint. The caller applies its
// engine's sweep or movement query to the returned proposal before committing progress.
inline double proposed_mechanism_progress(const MechanismState& state,
                                          const MechanismTravel& travel,
                                          double dt) {
    const auto& p = travel.delta_m;
    const double length = std::sqrt(p[0] * p[0] + p[1] * p[1] + p[2] * p[2]);
    if (length <= 0 || travel.speed_mps <= 0 || dt <= 0 || (state.target != 0 && state.target != 1))
        return state.progress;
    const double remaining = static_cast<double>(state.target) - state.progress;
    const double step = std::min(std::abs(remaining), travel.speed_mps * dt / length);
    return std::clamp(state.progress + std::copysign(step, remaining), 0.0, 1.0);
}

} // namespace foundry
