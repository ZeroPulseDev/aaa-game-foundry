// Renderer-free self-test of the character fixture: node runtime/threejs/character/sim_selftest.mjs
// Runs the same scripted session as main.mjs?selftest=1 (sim.mjs) on the generated data and prints JSON.
// WebGL rendering, glTF loading / playback and renderer skinning are covered only by the browser self-test.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createSim, runScript, checkReset } from "./sim.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const data = JSON.parse(readFileSync(join(here, "data", "character.json"), "utf8"));
const sim = createSim(data);
const out = runScript(sim);
out.checks.reset_restores_start = checkReset(sim);
out.pass = Object.values(out.checks).every(c => c.ok);
process.stdout.write(JSON.stringify(out));
