"""Generate a portable Three.js and Vite playtest with v4 cinematic atmosphere and FX from approved GLB packages."""

import argparse
import json
from pathlib import Path
import runpy
import shutil
import struct

from validate_manifest import load_manifest


PACKAGE = {
    "name": "foundry-playtest",
    "version": "1.0.0",
    "private": True,
    "type": "module",
    "engines": {"node": "^20.19.0 || >=22.12.0"},
    "scripts": {"dev": "vite --host 127.0.0.1", "build": "vite build",
                "preview": "vite preview --host 127.0.0.1"},
    "dependencies": {"three": "0.183.2"},
    "devDependencies": {"vite": "7.3.8"},
}
HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="dark">
  <title>Foundry Playtest</title>
</head>
<body>
  <main id="stage" aria-label="3D playtest viewport"></main>
  <header class="hud">
    <div class="readout" id="stats" aria-label="Rendering telemetry">Initializing WebGL</div>
    <h1 id="title">Foundry Playtest</h1>
    <p id="brief"></p>
    <div class="status-row">
      <output id="objective" aria-live="polite">Loading scene assets…</output>
      <div class="pills">
        <span class="pill" id="counter" aria-label="Checkpoint progress">0/0</span>
        <span class="pill" id="timer" aria-label="Elapsed time">00:00.0</span>
      </div>
    </div>
  </header>
  <aside class="complete-card" id="completeCard" hidden aria-live="polite">
    <div class="readout">OBJECTIVE COMPLETE</div>
    <div class="complete-metrics">
      <span>Checkpoints <strong id="completeCheckpoints">0/0</strong></span>
      <span>Time <strong id="completeTime">00:00.0</strong></span>
      <span>Props Knocked <strong id="completeProps">0</strong></span>
    </div>
    <button id="replay">Replay</button>
  </aside>
  <footer class="controls">
    <p><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> Move <span>·</span> <kbd>Shift</kbd> Sprint <span>·</span> <kbd>Space</kbd> Jump <span>·</span> <kbd>E</kbd>/Click Push <span>·</span> Drag/DblClick Look</p>
    <div><button id="rain" disabled>Rain: On</button><button id="vfx" disabled>VFX: On</button><button id="audio" disabled>Audio: On</button><button id="reset" disabled>Reset</button><button id="capture" disabled>Capture PNG</button></div>
  </footer>
  <script type="module" src="/main.js"></script>
</body>
</html>
"""
CSS = """* { box-sizing: border-box; }
body { margin: 0; background: #0e171c; color: #e9ece7; font: 15px system-ui, sans-serif; }
#stage, canvas { position: fixed; inset: 0; width: 100%; height: 100%; display: block; touch-action: none; }
.hud { position: fixed; top: 1.4rem; left: 1.4rem; max-width: min(30rem, calc(100vw - 2.8rem));
  background: #0d151ce6; border: 1px solid #485b66; padding: 1rem 1.15rem; border-radius: .5rem;
  box-shadow: 0 8px 38px #0008; backdrop-filter: blur(8px); }
.readout { color: #b7cacc; font: .75rem ui-monospace, monospace; letter-spacing: .035em; }
h1 { margin: .35rem 0 .4rem; font-size: clamp(1.4rem, 4vw, 2.1rem); line-height: 1.1; }
.hud p { margin: .3rem 0 .6rem; }
.status-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .5rem; }
output { color: #ffd38b; font-weight: 650; overflow-wrap: anywhere; }
.pills { display: flex; gap: .4rem; }
.pill { background: #14222de6; border: 1px solid #485b66; border-radius: .35rem; padding: .2rem .5rem;
  font: .78rem ui-monospace, monospace; color: #b7e2ec; }
.complete-card { position: fixed; top: 1.4rem; right: 1.4rem; background: #0d151cf0; border: 1px solid #38d9f5;
  border-radius: .5rem; padding: .9rem 1.05rem; box-shadow: 0 8px 38px #000a; backdrop-filter: blur(8px);
  display: flex; flex-direction: column; gap: .55rem; min-width: 14.5rem; }
.complete-card[hidden] { display: none; }
.complete-metrics { display: flex; flex-direction: column; gap: .25rem; font: .82rem ui-monospace, monospace; color: #c7d9de; }
.complete-metrics strong { color: #ffd38b; float: right; margin-left: .8rem; }
.controls { position: fixed; bottom: 1.4rem; left: 1.4rem; right: 1.4rem; display: flex; flex-wrap: wrap;
  justify-content: space-between; gap: .65rem; align-items: center; pointer-events: none; }
.controls p, button { background: #0d151ce6; border: 1px solid #485b66; border-radius: .4rem;
  color: inherit; padding: .6rem .78rem; margin: 0; backdrop-filter: blur(6px); }
.controls span { margin: 0 .32rem; color: #b7cacc; }
kbd { color: #ffd38b; padding-right: .16rem; font: .8rem ui-monospace, monospace; }
button { cursor: pointer; pointer-events: auto; margin-right: .35rem; font: inherit; }
button:hover, button:focus-visible { border-color: #ffd38b; }
button:disabled { opacity: .5; cursor: default; }
"""
JAVASCRIPT = r"""import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { AAAVfxSystem } from './webgl_vfx_system.js';
import { GameplayPhysicsController, isDynamicPropAsset } from './webgl_physics_controller.js';
import { SpatialAudioEngine } from './webgl_spatial_audio.js';
import { FoundryGameLoop } from './webgl_game_loop.js';
import manifest from './scene_manifest.json';
import './style.css';

const ui = Object.fromEntries(
  ['stage', 'stats', 'title', 'brief', 'objective', 'counter', 'timer',
    'completeCard', 'completeCheckpoints', 'completeTime', 'completeProps', 'replay',
    'rain', 'vfx', 'audio', 'reset', 'capture'].map(id => [id, document.getElementById(id)])
);
const direction = manifest.art_direction;
const loop = manifest.gameplay_loop;
const assetMeta = new Map(manifest.assets.map(item => [item.id, item]));
const worldVector = ([x, y, z]) => new T.Vector3(x, z, -y);
const basis = new T.Quaternion().setFromAxisAngle(new T.Vector3(1, 0, 0), -Math.PI / 2);
const basisInverse = basis.clone().invert();
const worldRotation = angles => {
  const [x, y, z] = angles.map(T.MathUtils.degToRad);
  return basis.clone().multiply(new T.Quaternion().setFromEuler(new T.Euler(x, y, z, 'ZYX')))
    .multiply(basisInverse);
};
function metadata(obj) {
  // GLTFLoader groups the primitive meshes of a multi-material LOD under its tagged node.
  for (let node = obj; node; node = node.parent) {
    if (Number.isInteger(node.userData.foundry_lod)) return node.userData.foundry_lod;
    const suffix = node.name.match(/_LOD(\d+)$/i);
    if (suffix) return Number(suffix[1]);
  }
  return NaN;
}
const start = worldVector(loop.player_start_m);
const route = loop.checkpoints.map(checkpoint => ({ label: checkpoint.label, point: worldVector(checkpoint.position_m) }));
const radius = 0.24;
const reach = 0.65;
ui.title.textContent = manifest.project_name.replaceAll('_', ' ').replace(/\b\w/g, char => char.toUpperCase());
ui.brief.textContent = loop.summary;
document.title = ui.title.textContent;

function buildDuskEnvironment(renderer, fogColorHex) {
  const envScene = new T.Scene();
  const fogColor = new T.Color(fogColorHex);
  const zenith = fogColor.clone().multiplyScalar(0.32);
  const horizon = fogColor.clone().lerp(new T.Color('#2c4469'), 0.42);
  const dome = new T.Mesh(
    new T.SphereGeometry(28, 24, 16),
    new T.ShaderMaterial({
      side: T.BackSide,
      uniforms: {
        uZenith: { value: zenith },
        uHorizon: { value: horizon },
        uGround: { value: new T.Color('#070b12') },
      },
      vertexShader: `
        varying vec3 vDir;
        void main() {
          vDir = normalize(position);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform vec3 uZenith;
        uniform vec3 uHorizon;
        uniform vec3 uGround;
        varying vec3 vDir;
        void main() {
          float y = vDir.y;
          vec3 col = y >= 0.0
            ? mix(uHorizon, uZenith, pow(clamp(y, 0.0, 1.0), 0.55))
            : mix(uHorizon * 0.45, uGround, pow(clamp(-y, 0.0, 1.0), 0.45));
          gl_FragColor = vec4(col * 1.45, 1.0);
        }
      `,
    })
  );
  envScene.add(dome);
  // Subtle sodium-amber, cyan, and magenta city reflection cards for wet asphalt puddles & glazing
  const cards = [
    { pos: [0, 14, 0], rot: [Math.PI / 2, 0, 0], size: [18, 18], color: '#2b4368', mult: 1.5 },
    { pos: [-12, 4, -7], rot: [0, Math.PI / 3, 0], size: [6, 3.2], color: '#ff9d4a', mult: 3.4 },
    { pos: [12, 4.5, 6], rot: [0, -Math.PI * 0.65, 0], size: [6, 3.2], color: '#ff9a44', mult: 3.0 },
    { pos: [-5, 5, 12], rot: [0, Math.PI, 0], size: [4.5, 3.5], color: '#ff3870', mult: 2.8 },
    { pos: [6, 4.2, -12], rot: [0, 0, 0], size: [5.5, 2.8], color: '#24e2ff', mult: 2.8 },
  ];
  for (const c of cards) {
    const col = new T.Color(c.color).multiplyScalar(c.mult);
    const card = new T.Mesh(
      new T.PlaneGeometry(c.size[0], c.size[1]),
      new T.MeshBasicMaterial({ color: col, side: T.DoubleSide })
    );
    card.position.set(...c.pos);
    card.rotation.set(...c.rot);
    envScene.add(card);
  }
  const pmrem = new T.PMREMGenerator(renderer);
  const envTex = pmrem.fromScene(envScene, 0.025).texture;
  pmrem.dispose();
  return envTex;
}

function createSkyDome(radiusMeters, fogColorHex) {
  const fogColor = new T.Color(fogColorHex);
  const zenith = fogColor.clone().multiplyScalar(0.35);
  const horizon = fogColor.clone().lerp(new T.Color('#283c5c'), 0.35);
  return new T.Mesh(
    new T.SphereGeometry(radiusMeters, 28, 18),
    new T.ShaderMaterial({
      side: T.BackSide,
      depthWrite: false,
      fog: false,
      uniforms: {
        uZenith: { value: zenith },
        uHorizon: { value: horizon },
      },
      vertexShader: `
        varying float vY;
        void main() {
          vY = normalize(position).y;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform vec3 uZenith;
        uniform vec3 uHorizon;
        varying float vY;
        void main() {
          float t = smoothstep(-0.04, 0.55, vY);
          gl_FragColor = vec4(mix(uHorizon, uZenith, t), 1.0);
        }
      `,
    })
  );
}

function createVolumetricCone(height = 3.55, radiusBottom = 2.05) {
  const geo = new T.ConeGeometry(radiusBottom, height, 24, 1, true);
  geo.translate(0, -height * 0.5, 0);
  const mat = new T.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: T.AdditiveBlending,
    side: T.DoubleSide,
    uniforms: {
      uColor: { value: new T.Color('#ffaa55') },
      uIntensity: { value: 0.24 },
    },
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewDir;
      void main() {
        vUv = uv;
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        vNormalView = normalize(normalMatrix * normal);
        vViewDir = normalize(-mvPos.xyz);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: `
      uniform vec3 uColor;
      uniform float uIntensity;
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewDir;
      void main() {
        float vertical = pow(clamp(vUv.y, 0.0, 1.0), 1.65) * smoothstep(0.0, 0.22, vUv.y);
        float topSoft = smoothstep(1.0, 0.88, vUv.y);
        float edge = pow(abs(dot(normalize(vNormalView), normalize(vViewDir))), 1.35);
        float alpha = vertical * topSoft * edge * uIntensity;
        gl_FragColor = vec4(uColor * alpha, alpha);
      }
    `,
  });
  return new T.Mesh(geo, mat);
}

function createGpuRainSystem(center, spanX, spanZ, height = 14, count = 1400) {
  const geo = new T.PlaneGeometry(0.014, 0.44);
  const offsets = new Float32Array(count * 3);
  const speeds = new Float32Array(count);
  for (let i = 0; i < count; i += 1) {
    offsets[i * 3] = center.x + (Math.random() - 0.5) * spanX;
    offsets[i * 3 + 1] = Math.random() * height;
    offsets[i * 3 + 2] = center.z + (Math.random() - 0.5) * spanZ;
    speeds[i] = 11.5 + Math.random() * 5.5;
  }
  geo.setAttribute('aOffset', new T.InstancedBufferAttribute(offsets, 3));
  geo.setAttribute('aSpeed', new T.InstancedBufferAttribute(speeds, 1));
  const mat = new T.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: T.AdditiveBlending,
    side: T.DoubleSide,
    uniforms: {
      uTime: { value: 0 },
      uHeight: { value: height },
      uColor: { value: new T.Color('#9ec4e8') },
    },
    vertexShader: `
      attribute vec3 aOffset;
      attribute float aSpeed;
      uniform float uTime;
      uniform float uHeight;
      varying vec2 vUv;
      varying float vFade;
      void main() {
        vUv = uv;
        float y = mod(aOffset.y - uTime * aSpeed, uHeight);
        vec3 basePos = vec3(aOffset.x + y * 0.045, y + 0.2, aOffset.z);
        vec3 right = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]);
        vec3 up = normalize(vec3(0.05, 1.0, 0.0));
        vec3 worldPos = basePos + right * position.x + up * position.y;
        vFade = smoothstep(0.0, 1.2, y) * smoothstep(uHeight, uHeight - 2.0, y);
        gl_Position = projectionMatrix * viewMatrix * vec4(worldPos, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uColor;
      varying vec2 vUv;
      varying float vFade;
      void main() {
        float streak = sin(vUv.y * 3.14159265) * (1.0 - abs(vUv.x - 0.5) * 2.0);
        float alpha = clamp(streak * vFade * 0.28, 0.0, 1.0);
        gl_FragColor = vec4(uColor, alpha);
      }
    `,
  });
  const mesh = new T.InstancedMesh(geo, mat, count);
  mesh.frustumCulled = false;
  mesh.renderOrder = 4;
  return { mesh, uniforms: mat.uniforms };
}

async function loadAssets() {
  const loader = new GLTFLoader();
  const loaded = new Map();
  const queue = manifest.assets.slice();
  await Promise.all(Array.from({ length: Math.min(4, queue.length) }, async () => {
    while (queue.length) {
      const { id } = queue.shift();
      const url = import.meta.env.BASE_URL + 'assets/' + id + '.glb';
      try {
        const { scene } = await loader.loadAsync(url);
        loaded.set(id, scene);
      } catch (error) {
        throw new Error('Could not load ' + id, { cause: error });
      }
    }
  }));
  return loaded;
}

async function boot() {
  const renderer = new T.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 2 ** direction.exposure;
  renderer.outputColorSpace = T.SRGBColorSpace;
  ui.stage.append(renderer.domElement);

  const scene = new T.Scene();
  scene.background = new T.Color(direction.fog.color);
  if (direction.fog.density > 0) scene.fog = new T.FogExp2(direction.fog.color, direction.fog.density);
  scene.environment = buildDuskEnvironment(renderer, direction.fog.color);
  scene.environmentIntensity = Math.max(0.75, direction.lighting.ambient_intensity * 1.15);
  scene.add(new T.HemisphereLight('#5c80b8', direction.color_palette[0],
    direction.lighting.ambient_intensity * 0.55));

  const library = await loadAssets();
  const bounds = new T.Box3().setFromPoints([start, ...route.map(stage => stage.point)]);
  const playableBounds = new T.Box3().setFromPoints([start, ...route.map(stage => stage.point)]);
  const assemblyBounds = new T.Box3();
  const obstacles = [];
  const dynamicPropEntries = [];
  const lodGroups = [];
  const streetLampPositions = [];
  const neonPositions = [];
  let hasCustomRoad = false;
  let buildingCount = 0;

  for (const placement of manifest.placements) {
    const aid = placement.asset_id;
    const isBackdrop = /skyline|horizon|flank/i.test(aid);
    const isGround = /road|ground|street_deck|terrain/i.test(aid);
    if (isGround) hasCustomRoad = true;
    const meta = assetMeta.get(aid);
    if (meta && meta.category === 'modular_tile' && meta.dimensions_m[2] >= 4.0 && !isBackdrop) {
      buildingCount += 1;
    }

    const root = library.get(aid).clone(true);
    const levels = [[], [], []];
    const colliders = [];
    root.traverse(obj => {
      if (!obj.isMesh) return;
      if (obj.userData.foundry_collision || obj.name.startsWith('UCX_')) {
        colliders.push(obj);
        obj.visible = false;
        return;
      }
      const index = metadata(obj);
      if (!Number.isInteger(index) || index < 0 || index >= levels.length) {
        throw new Error('Unexpected mesh in asset ' + aid + ': ' + obj.name);
      }
      levels[index].push(obj);
      const materials = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of materials) {
        if (m && m.emissive && (m.emissive.r + m.emissive.g + m.emissive.b > 0 || m.emissiveMap)) {
          m.emissiveIntensity = /connector|neon|sign/i.test(aid) ? 1.05 : (isBackdrop ? 1.25 : 1.2);
        }
      }
      obj.castShadow = !isBackdrop && !isGround && materials.some(material => !(material.transmission > 0));
      obj.receiveShadow = !isBackdrop;
      obj.visible = index === 0;
    });
    if (!levels.every(level => level.length) || !colliders.length) {
      throw new Error('An asset is missing its LODs or collision mesh: ' + aid);
    }
    const group = new T.Group();
    group.name = aid;
    group.position.copy(worldVector(placement.position));
    group.quaternion.copy(worldRotation(placement.rotation));
    const [x, y, z] = placement.scale;
    group.scale.set(x, z, y);
    group.add(root);
    scene.add(group);
    group.updateMatrixWorld(true);
    const visibleBounds = new T.Box3();
    for (const base of levels[0]) visibleBounds.expandByObject(base, true);
    assemblyBounds.union(visibleBounds);
    if (!isBackdrop) playableBounds.union(visibleBounds);
    const diameter = visibleBounds.getSize(new T.Vector3()).length();
    lodGroups.push({ levels, center: visibleBounds.getCenter(new T.Vector3()), diameter, previous: 0, isBackdrop });
    if (!isBackdrop) {
      if (isDynamicPropAsset(aid)) {
        dynamicPropEntries.push({ group, assetId: aid, box: visibleBounds.clone() });
      } else {
        for (const collider of colliders) obstacles.push(new T.Box3().setFromObject(collider, true));
      }
    }

    // Attach warm sodium-vapor PointLight + volumetric light cone beneath every streetlamp
    if (/lamp|streetlight/i.test(aid)) {
      const lp = worldVector(placement.position);
      const lampH = (meta ? meta.dimensions_m[2] : 3.85) * z;
      const headY = lp.y + lampH * 0.89;
      const light = new T.PointLight('#ff9c47', 16, 16, 1.75);
      light.position.set(lp.x, headY, lp.z);
      scene.add(light);
      const cone = createVolumetricCone(headY - lp.y + 0.1, 2.05);
      cone.position.set(lp.x, headY, lp.z);
      scene.add(cone);
      streetLampPositions.push(new T.Vector3(lp.x, headY, lp.z));
    }
    // Attach subtle colored specular bounce lights under overhead neon connectors so wet puddles reflect neon
    if (/connector|neon|sign/i.test(aid)) {
      const neonColors = [
        { pos: [-2.4, 4.4, -2.5], color: '#ff2b64', intensity: 6.5 },
        { pos: [-2.8, 3.8, 2.4], color: '#18e4ff', intensity: 6.5 },
        { pos: [2.8, 4.1, -2.5], color: '#ff9e24', intensity: 5.5 },
      ];
      for (const n of neonColors) {
        const pt = new T.PointLight(n.color, n.intensity, 12, 1.8);
        pt.position.set(...n.pos);
        scene.add(pt);
        neonPositions.push(new T.Vector3(...n.pos));
      }
    }
  }

  bounds.union(playableBounds);
  const center = bounds.getCenter(new T.Vector3());
  const span = Math.max(8, bounds.getSize(new T.Vector3()).length());
  const skyRadius = Math.max(150, assemblyBounds.getSize(new T.Vector3()).length() * 1.45);
  const skyDome = createSkyDome(skyRadius, direction.fog.color);
  skyDome.position.set(center.x, 0, center.z);
  scene.add(skyDome);

  const lighting = direction.lighting;
  const az = T.MathUtils.degToRad(lighting.azimuth_deg);
  const el = T.MathUtils.degToRad(lighting.elevation_deg);
  const sun = new T.DirectionalLight(lighting.sun_color, lighting.sun_intensity);
  sun.position.copy(center).addScaledVector(
    new T.Vector3(Math.cos(az) * Math.cos(el), Math.sin(el), -Math.sin(az) * Math.cos(el)), span * 1.35
  );
  sun.target.position.copy(center);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, {
    left: -span * 0.65, right: span * 0.65, bottom: -span * 0.65, top: span * 0.65,
    near: 0.25, far: span * 3,
  });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.normalBias = 0.015;
  sun.shadow.bias = -0.00008;
  scene.add(sun, sun.target);

  // Fallback dark sub-plane tucked beneath custom wet asphalt road decks to prevent any horizon seam
  const floorY = hasCustomRoad ? start.y - 0.14 : start.y - 0.012;
  const floor = new T.Mesh(
    new T.PlaneGeometry(skyRadius * 2.2, skyRadius * 2.2),
    new T.MeshStandardMaterial({ color: direction.color_palette[0], roughness: hasCustomRoad ? 0.55 : 0.88 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(center.x, floorY, center.z);
  floor.receiveShadow = true;
  scene.add(floor);

  const rain = createGpuRainSystem(center, Math.max(26, span * 1.15), Math.max(18, span * 0.85), 14, 1400);
  scene.add(rain.mesh);
  let rainEnabled = true;
  let vfxEnabled = true;
  let audioEnabled = true;
  const vfx = new AAAVfxSystem(scene, manifest, { rainEnabled, streetLampPositions });
  const audio = new SpatialAudioEngine({ enabled: audioEnabled, rainEnabled });
  for (const pos of neonPositions) audio.addNeonSource(pos);
  for (const em of (manifest.vfx_emitters || [])) {
    if (em.type === 'electric_sparks') audio.addNeonSource(worldVector(em.position));
  }

  const camera = new T.PerspectiveCamera(58, 1, 0.05, Math.max(220, skyRadius * 2.4));
  renderer.info.autoReset = false;
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloomPass = new UnrealBloomPass(new T.Vector2(innerWidth || 1280, innerHeight || 720), 0.35, 0.45, 0.85);
  composer.addPass(bloomPass);
  composer.addPass(new OutputPass());

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.enableDamping = true;
  controls.minDistance = 0.35;
  controls.maxDistance = Math.min(36, span * 1.1);
  controls.maxPolarAngle = 1.54;

  let testing = false;
  const gameLoop = new FoundryGameLoop({
    scene,
    route,
    accentColor: direction.color_palette.at(-1),
    reachRadius: reach,
    ui,
    onCheckpointCaptured: ({ index, total, position }) => {
      audio.playCheckpointChime(index, total);
      vfx.triggerImpactBurst(position, direction.color_palette.at(-1));
      if (!testing) vfx.triggerCameraShake(0.05, 0.14);
    },
  });

  const physics = new GameplayPhysicsController({
    camera,
    controls,
    domElement: renderer.domElement,
    startPosition: start,
    mode: loop.mode || 'first_person',
    onPropImpact: ({ position, speed, materialType, knockedCount }) => {
      const burstColor = materialType === 'metal' ? '#ffbb55' : '#9ec4e8';
      vfx.triggerImpactBurst(position, burstColor);
      vfx.triggerCameraShake(Math.min(0.18, 0.04 + speed * 0.018), 0.22);
      audio.playImpact(position, materialType, speed);
      gameLoop.setPropsKnocked(knockedCount);
    },
    onFootstep: ({ sprinting }) => {
      audio.playFootstep(sprinting);
    },
    onPlayerMove: (pos) => {
      gameLoop.checkPlayerPosition(pos);
    },
  });
  for (const box of obstacles) physics.addStaticObstacle(box);
  for (const entry of dynamicPropEntries) {
    physics.registerDynamicProp(entry.group, entry.assetId, entry.box);
  }

  const isAlleyCorridor = buildingCount >= 2 && route.length >= 2;
  const alleyEnd = route.at(-1).point;
  const alleyDir = new T.Vector3().subVectors(alleyEnd, start).setY(0).normalize();

  function frameHeroCorridor() {
    const camPos = start.clone().addScaledVector(alleyDir, -1.55);
    camPos.y = start.y + 2.35;
    camPos.z += 0.32;
    const lookTarget = start.clone().lerp(alleyEnd, 0.62);
    lookTarget.y = start.y + 2.25;
    camera.position.copy(camPos);
    controls.target.copy(lookTarget);
    controls.update();
  }

  function reset() {
    physics.reset();
    gameLoop.reset();
    if (isAlleyCorridor) {
      frameHeroCorridor();
    } else {
      controls.target.copy(start).add(new T.Vector3(0, 0.9, 0));
      camera.position.copy(controls.target).add(new T.Vector3(3.7, 2.5, 4.8));
      controls.update();
    }
  }

  function draw() {
    for (const group of lodGroups) {
      if (group.isBackdrop) continue;
      const relative = camera.position.distanceTo(group.center) / Math.max(group.diameter, 0.5);
      const next = relative > 11 ? 2 : relative > 5 ? 1 : 0;
      if (next !== group.previous) {
        for (const mesh of group.levels[group.previous]) mesh.visible = false;
        for (const mesh of group.levels[next]) mesh.visible = true;
        group.previous = next;
      }
    }
    renderer.info.reset();
    physics.applyCameraJuice(camera);
    vfx.applyCameraShake(camera);
    composer.render();
    vfx.restoreCameraShake(camera);
    physics.restoreCameraJuice(camera);
  }

  function resize() {
    const w = Math.max(1, innerWidth);
    const h = Math.max(1, innerHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    composer.setSize(w, h);
    bloomPass.setSize(w, h);
  }

  function capture() {
    draw();
    return new Promise((resolve, reject) => renderer.domElement.toBlob(
      blob => blob ? resolve(blob) : reject(new Error('WebGL screenshot encoding failed')), 'image/png'
    ));
  }

  async function playtest() {
    if (testing) throw new Error('A playtest is already running');
    testing = true;
    reset();
    const report = { status: 'passed', assets: library.size, placements: lodGroups.length,
      checkpoints: [], reached: 0, dynamic_props: physics.dynamicProps.length,
      props_knocked: 0, physics_backend: physics.backend, mode: physics.mode, details: null };
    const segment = new T.Vector3();
    try {
      if (physics.blocked(physics.playerPos)) throw new Error('Player start intersects imported collision');
      for (const [index, stage] of route.entries()) {
        if (Math.abs(stage.point.y - physics.playerPos.y) > 0.2) {
          throw new Error(stage.label + ' is off the walkable plane');
        }
        const maxSteps = Math.ceil(physics.playerPos.distanceTo(stage.point) / 0.12) + 2;
        for (let step = 0; step < maxSteps && gameLoop.targetIndex === index; step += 1) {
          segment.subVectors(stage.point, physics.playerPos);
          segment.y = 0;
          segment.clampLength(0, 0.12);
          if (!physics.movePlayer(segment, true)) throw new Error('Route blocked before ' + stage.label);
          if ((step & 31) === 31) await new Promise(requestAnimationFrame);
        }
        if (gameLoop.targetIndex === index) throw new Error(stage.label + ' is outside the reach radius');
        report.checkpoints.push(stage.label);
      }
      // Smoke-verify dynamic prop knockover impulse & rigid-body settling
      if (physics.dynamicProps.length > 0) {
        physics.knockNearestProp(12.0);
        for (let f = 0; f < 18; f += 1) {
          physics.update(1 / 60, true);
        }
        report.props_knocked = physics.knockedCount;
      }
    } catch (error) {
      report.status = 'failed';
      report.details = error.message;
      ui.objective.textContent = error.message;
    } finally {
      report.reached = gameLoop.targetIndex;
      testing = false;
    }
    if (report.status === 'passed') {
      if (isAlleyCorridor) {
        frameHeroCorridor();
      } else {
        playableBounds.getCenter(controls.target);
        const extent = playableBounds.getSize(new T.Vector3()).length();
        const distance = T.MathUtils.clamp(extent * 1.45 / Math.min(camera.aspect, 1), 3.5, controls.maxDistance);
        camera.position.copy(controls.target).addScaledVector(new T.Vector3(0.52, 0.44, 0.73).normalize(), distance);
        controls.update();
      }
    }
    draw();
    window.foundryPlaytestReport = report;
    document.body.dataset.foundryPlaytest = JSON.stringify(report);
    return report;
  }

  window.addEventListener('resize', resize);
  ui.rain.addEventListener('click', () => {
    rainEnabled = !rainEnabled;
    rain.mesh.visible = rainEnabled;
    vfx.setRainEnabled(rainEnabled);
    audio.setRainEnabled(rainEnabled);
    ui.rain.textContent = rainEnabled ? 'Rain: On' : 'Rain: Off';
  });
  ui.vfx.addEventListener('click', () => {
    vfxEnabled = !vfxEnabled;
    vfx.setEnabled(vfxEnabled);
    ui.vfx.textContent = vfxEnabled ? 'VFX: On' : 'VFX: Off';
  });
  ui.audio.addEventListener('click', () => {
    audioEnabled = !audioEnabled;
    audio.setEnabled(audioEnabled);
    ui.audio.textContent = audioEnabled ? 'Audio: On' : 'Audio: Off';
  });
  ui.reset.addEventListener('click', () => { if (!testing) reset(); });
  ui.replay.addEventListener('click', () => { if (!testing) reset(); });
  ui.capture.addEventListener('click', async () => {
    try {
      const url = URL.createObjectURL(await capture());
      const link = Object.assign(document.createElement('a'), {
        href: url, download: manifest.project_name + '_playtest.png',
      });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      ui.objective.textContent = error.message;
    }
  });
  ui.rain.disabled = ui.vfx.disabled = ui.audio.disabled = ui.reset.disabled = ui.capture.disabled = false;
  resize();
  reset();
  let last = performance.now();
  let sample = last;
  let frames = 0;
  renderer.setAnimationLoop(now => {
    const delta = Math.min(Math.max(0, now - last) / 1000, 0.05);
    last = now;
    if (rainEnabled) rain.uniforms.uTime.value = now * 0.001;
    vfx.update(delta);
    physics.update(delta, testing);
    gameLoop.update(delta);
    audio.updateListener(camera);
    if (!physics.pointerLocked) controls.update();
    draw();
    frames += 1;
    if (now - sample > 500) {
      const fps = Math.round(frames * 1000 / (now - sample));
      ui.stats.textContent = fps + ' FPS · ' + renderer.info.render.triangles.toLocaleString()
        + ' tris · ' + renderer.info.render.calls + ' draws · ' + library.size
        + (library.size === 1 ? ' asset' : ' assets');
      sample = now;
      frames = 0;
    }
  });
  window.foundry = {
    playtest,
    capture,
    vfx,
    physics,
    audio,
    gameLoop,
    triggerImpactBurst: (position, color) => vfx.triggerImpactBurst(position, color),
    triggerCameraShake: (intensity, duration) => vfx.triggerCameraShake(intensity, duration),
  };
  window.foundryReady = true;
  if (new URLSearchParams(location.search).get('playtest') === '1') {
    const report = await playtest();
    console.info('[WEBGL_PLAYTEST]', JSON.stringify(report));
  }
}

boot().catch(error => {
  ui.objective.textContent = error.message;
  ui.stats.textContent = 'Scene initialization failed';
  window.foundryPlaytestReport = { status: 'failed', details: error.message };
  document.body.dataset.foundryPlaytest = JSON.stringify(window.foundryPlaytestReport);
  console.error(error);
});
"""


def export_sources(manifest, workspace):
    sources = {}
    for asset in manifest["assets"]:
        asset_id = asset["id"]
        path = workspace / "exports" / asset_id / f"{asset_id}.glb"
        with path.open("rb") as source:
            header = source.read(12)
        if len(header) != 12 or struct.unpack("<4sII", header) != (b"glTF", 2, path.stat().st_size):
            raise ValueError(f"invalid GLB header in {path}")
        sources[asset_id] = path
    return sources


def scaffold(manifest_path, output):
    manifest = load_manifest(manifest_path)
    if manifest["target_engine"] != "webgl":
        raise ValueError("manifest target_engine must be webgl")
    sources = export_sources(manifest, manifest_path.parent)
    public = output / "public" / "assets"
    public.mkdir(parents=True, exist_ok=True)
    for asset_id, path in sources.items():
        shutil.copyfile(path, public / f"{asset_id}.glb")

    # Wire AAA VFX Foundry runtime & procedural VFX textures into the WebGL build
    vfx_skill = Path(__file__).resolve().parents[2] / "aaa-vfx-foundry"
    vfx_runtime = vfx_skill / "templates" / "webgl_vfx_system.js"
    vfx_baker = vfx_skill / "scripts" / "vfx_texture_baker.py"
    if not vfx_runtime.is_file() or not vfx_baker.is_file():
        raise ValueError(f"missing aaa-vfx-foundry skill files under {vfx_skill}")
    shutil.copyfile(vfx_runtime, output / "webgl_vfx_system.js")
    baker_mod = runpy.run_path(str(vfx_baker))
    baker_mod["bake_all_vfx_textures"](output / "public" / "vfx", res=512, force=False)

    # Wire Gameplay Physics, Spatial Audio & Game Loop modules into the WebGL build
    gameplay_templates = Path(__file__).resolve().parents[2] / "gameplay-physics-and-audio" / "templates"
    for mod_name in ("webgl_physics_controller.js", "webgl_spatial_audio.js", "webgl_game_loop.js"):
        src = gameplay_templates / mod_name
        if not src.is_file():
            raise ValueError(f"missing gameplay-physics-and-audio template: {src}")
        shutil.copyfile(src, output / mod_name)

    files = {
        "package.json": json.dumps(PACKAGE, indent=2) + "\n",
        "scene_manifest.json": json.dumps(manifest, indent=2) + "\n",
        "index.html": HTML,
        "main.js": JAVASCRIPT,
        "style.css": CSS,
        "vite.config.js": (
            "import { defineConfig } from 'vite';\n"
            "export default defineConfig({ base: './', css: { postcss: { plugins: [] } } });\n"
        ),
    }
    for filename, contents in files.items():
        (output / filename).write_text(contents, encoding="utf-8")
    return len(sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("workspace/scene_manifest.json"))
    parser.add_argument("--out", type=Path, help="defaults to webgl_build beside the manifest")
    args = parser.parse_args()
    manifest_path = args.manifest.resolve()
    output = args.out.resolve() if args.out else manifest_path.parent / "webgl_build"
    try:
        count = scaffold(manifest_path, output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"[WEBGL_ERROR] {error}\n")
    print("[WEBGL_OK]", json.dumps({"assets": count, "path": str(output)}), flush=True)


if __name__ == "__main__":
    main()
