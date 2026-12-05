# Foundry C++ runtime contracts

| file | state |
|---|---|
| `include/foundry/contracts.hpp` | header contracts (C++17, no dependencies): ids, structured errors, fixed-step scheduler, vehicle params / state / input, road network, navigation results, state serialisation. Field names are checked against the JSON schemas by Tier-1 tests. |
| `include/foundry/vehicle_dynamics.hpp` | standalone code: port of `foundry/production/vehicle.py::step`. Compiled with MSVC and matched Python exactly (max diff 0.0) before the final steering-sign fix; the recompile + compare after that fix was deferred by the resource guard, so it is currently unverified. |
| `src/vehicle_sim_main.cpp` | compile-and-run fixture: reads a text case, prints JSON state and samples |

Verification: `python -m foundry conformance --cpp` builds the fixture with MSVC (found via vswhere, `/fp:precise`) or
g++ / clang++ (`-ffp-contract=off`) under the resource guard, runs two cases and compares them with the Python reference
(tolerance 1e-6, plus a serialisation round trip). No toolchain is installed by Foundry; if none is found the result is
`blocked`.

These are standalone builds. The Unreal plugin under `runtime/unreal/FoundryRuntime` reuses these headers but has not
been compiled inside Unreal Engine; standalone compilation is not Unreal acceptance.
