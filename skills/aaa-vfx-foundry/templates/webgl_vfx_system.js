/**
 * AAAVfxSystem — Budgeted, Manifest-Driven GPU VFX Runtime for Three.js / WebGL.
 *
 * Enforces max 4 simultaneous environmental emitter types per block at 1 draw call
 * per type via InstancedMesh + custom GLSL shaders (zero heavy CPU per-particle loops):
 *   1. steam_vent         — 4x4 flipbook wispy steam plumes rising from manholes & HVAC vents
 *   2. electric_sparks    — GPU ballistic sparks with velocity stretching & floor bounce at y = 0.02
 *   3. puddle_ripples     — Expanding concentric raindrop rings over puddles, synced with Rain toggle
 *   4. ambient_dust_mist  — Subtle drifting atmospheric motes & soft anamorphic lamp glow halos
 *
 * Reactive Gameplay API:
 *   vfx.triggerImpactBurst(position, color)
 *   vfx.triggerCameraShake(intensity, duration)
 */
import * as T from 'three';

const ALLOWED_TYPES = new Set([
  'steam_vent',
  'electric_sparks',
  'puddle_ripples',
  'ambient_dust_mist',
]);

function makeSeededRandom(seed = 1337) {
  let state = seed >>> 0;
  return () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

function toWorldVector(pos) {
  if (pos instanceof T.Vector3) return pos.clone();
  if (Array.isArray(pos) && pos.length >= 3) {
    // Manifest Z-up [x, y, z] -> Three.js Y-up (x, z, -y)
    return new T.Vector3(Number(pos[0]) || 0, Number(pos[2]) || 0, -(Number(pos[1]) || 0));
  }
  return new T.Vector3();
}

export class AAAVfxSystem {
  constructor(scene, manifest, options = {}) {
    this.scene = scene;
    this.manifest = manifest || {};
    this.baseUrl = options.baseUrl ?? import.meta.env.BASE_URL ?? './';
    this.root = new T.Group();
    this.root.name = 'AAA_VFX_Root';
    this.scene.add(this.root);

    this.enabled = true;
    this.rainEnabled = options.rainEnabled !== false;
    this.elapsed = 0;

    this._uniformSets = [];
    this._rippleUniforms = null;
    this._rippleMesh = null;
    this._sparkFlickerLights = [];
    this._burstUniforms = null;
    this._burstMesh = null;
    this._shake = { active: false, time: 0, duration: 0.25, intensity: 0, offset: new T.Vector3() };

    this.textures = this._loadTextures();
    this.emitters = this._resolveEmitters(options.streetLampPositions || []);

    this._buildSteamSystem();
    this._buildSparkSystem();
    this._buildPuddleRippleSystem();
    this._buildAmbientMistSystem(options.streetLampPositions || []);
    this._buildReactiveImpactBurst();
  }

  _loadTextures() {
    const loader = new T.TextureLoader();
    const load = (filename, srgb, repeat = false) => {
      const tex = loader.load(this.baseUrl + 'vfx/' + filename);
      tex.colorSpace = srgb ? T.SRGBColorSpace : T.NoColorSpace;
      tex.wrapS = repeat ? T.RepeatWrapping : T.ClampToEdgeWrapping;
      tex.wrapT = repeat ? T.RepeatWrapping : T.ClampToEdgeWrapping;
      tex.minFilter = T.LinearMipmapLinearFilter;
      tex.magFilter = T.LinearFilter;
      return tex;
    };
    return {
      smoke: load('soft_smoke_4x4.png', false, false),
      spark: load('spark_streak.png', true, false),
      ripple: load('ripple_ring.png', false, false),
      flare: load('lens_flare_soft.png', true, false),
    };
  }

  _resolveEmitters(streetLampPositions) {
    const declared = Array.isArray(this.manifest.vfx_emitters) ? this.manifest.vfx_emitters : [];
    const grouped = {
      steam_vent: [],
      electric_sparks: [],
      puddle_ripples: [],
      ambient_dust_mist: [],
    };

    if (declared.length > 0) {
      const seenTypes = new Set();
      for (const item of declared) {
        if (!item || !ALLOWED_TYPES.has(item.type)) continue;
        if (!seenTypes.has(item.type) && seenTypes.size >= 4) continue;
        seenTypes.add(item.type);
        grouped[item.type].push({
          type: item.type,
          position: toWorldVector(item.position),
          color: new T.Color(item.color || '#d8e6f5'),
          intensity: Math.max(0.05, Number(item.intensity ?? 1.0)),
          radius: Math.max(0.1, Number(item.radius ?? 0.5)),
        });
      }
      return grouped;
    }

    // Smart auto-placement fallback when manifest omits vfx_emitters[]
    const placements = Array.isArray(this.manifest.placements) ? this.manifest.placements : [];
    const assetMeta = new Map((this.manifest.assets || []).map(a => [a.id, a]));
    let hasRoad = false;
    let hasConnector = false;
    const hvacSpots = [];

    for (const p of placements) {
      const aid = p.asset_id || '';
      if (/road|street_deck|asphalt/i.test(aid)) hasRoad = true;
      if (/connector|neon|sign/i.test(aid)) hasConnector = true;
      const meta = assetMeta.get(aid);
      if (meta && meta.category === 'modular_tile' && meta.dimensions_m[2] >= 6.0 && !/skyline|flank/i.test(aid)) {
        const base = toWorldVector(p.position);
        hvacSpots.push(new T.Vector3(base.x, base.y + meta.dimensions_m[2] - 0.15, base.z));
      }
    }

    if (hasRoad) {
      // Default manhole steam vents + puddle ripples over road deck
      grouped.steam_vent.push(
        { type: 'steam_vent', position: toWorldVector([-5.2, 0.25, 0.03]), color: new T.Color('#dce8f4'), intensity: 1.0, radius: 0.42 },
        { type: 'steam_vent', position: toWorldVector([2.0, -0.35, 0.03]), color: new T.Color('#d2e2f2'), intensity: 0.85, radius: 0.38 },
      );
      grouped.puddle_ripples.push({
        type: 'puddle_ripples',
        position: toWorldVector([0.0, 0.0, 0.02]),
        color: new T.Color('#9ec4e8'),
        intensity: 0.95,
        radius: 10.5,
      });
    }
    for (const spot of hvacSpots.slice(0, 2)) {
      grouped.steam_vent.push({
        type: 'steam_vent',
        position: spot,
        color: new T.Color('#cfdbe8'),
        intensity: 0.65,
        radius: 0.55,
      });
    }
    if (hasConnector) {
      grouped.electric_sparks.push(
        { type: 'electric_sparks', position: toWorldVector([-2.8, -2.55, 3.82]), color: new T.Color('#7af0ff'), intensity: 1.25, radius: 0.35 },
        { type: 'electric_sparks', position: toWorldVector([-2.4, 2.55, 4.35]), color: new T.Color('#ff88aa'), intensity: 0.95, radius: 0.30 },
      );
    }
    if (streetLampPositions.length > 0 || hasRoad) {
      grouped.ambient_dust_mist.push({
        type: 'ambient_dust_mist',
        position: toWorldVector([0.0, 0.0, 2.1]),
        color: new T.Color('#bfd6ee'),
        intensity: 0.72,
        radius: 10.0,
      });
    }
    return grouped;
  }

  _buildSteamSystem() {
    const vents = this.emitters.steam_vent;
    if (!vents.length) return;

    const perVent = 38;
    const count = vents.length * perVent;
    const rng = makeSeededRandom(4109);

    const geo = new T.PlaneGeometry(1, 1);
    const origins = new Float32Array(count * 3);
    const params = new Float32Array(count * 4); // phase, life, size, driftSeed
    const colors = new Float32Array(count * 4); // rgb, intensity

    let idx = 0;
    for (const vent of vents) {
      for (let i = 0; i < perVent; i += 1) {
        const ang = rng() * Math.PI * 2;
        const rad = Math.sqrt(rng()) * vent.radius * 0.72;
        origins[idx * 3] = vent.position.x + Math.cos(ang) * rad;
        origins[idx * 3 + 1] = vent.position.y + 0.04;
        origins[idx * 3 + 2] = vent.position.z + Math.sin(ang) * rad;

        params[idx * 4] = rng();                       // phase 0..1
        params[idx * 4 + 1] = 2.6 + rng() * 1.8;       // lifetime sec
        params[idx * 4 + 2] = (0.62 + rng() * 0.58) * Math.max(0.75, vent.radius * 2.1); // base size
        params[idx * 4 + 3] = rng() * 6.28318;         // curl phase seed

        colors[idx * 4] = vent.color.r;
        colors[idx * 4 + 1] = vent.color.g;
        colors[idx * 4 + 2] = vent.color.b;
        colors[idx * 4 + 3] = vent.intensity;
        idx += 1;
      }
    }

    geo.setAttribute('aOrigin', new T.InstancedBufferAttribute(origins, 3));
    geo.setAttribute('aParam', new T.InstancedBufferAttribute(params, 4));
    geo.setAttribute('aColorInt', new T.InstancedBufferAttribute(colors, 4));

    const uniforms = {
      uTime: { value: 0 },
      uMap: { value: this.textures.smoke },
      uWind: { value: new T.Vector3(0.42, 0.0, 0.14) },
    };
    this._uniformSets.push(uniforms);

    const mat = new T.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: T.NormalBlending,
      side: T.DoubleSide,
      uniforms,
      vertexShader: `
        attribute vec3 aOrigin;
        attribute vec4 aParam;
        attribute vec4 aColorInt;
        uniform float uTime;
        uniform vec3 uWind;
        varying vec2 vUv;
        varying float vAge;
        varying vec4 vColorInt;
        void main() {
          float life = aParam.y;
          float age = fract(uTime / life + aParam.x);
          float seed = aParam.w;
          float rise = age * (2.25 + 0.65 * sin(seed));
          float swayX = sin(age * 4.4 + seed) * 0.24 * age;
          float swayZ = cos(age * 3.7 + seed * 1.3) * 0.22 * age;
          vec3 worldCenter = aOrigin + vec3(swayX, rise, swayZ) + uWind * (age * age * 1.35);

          float scale = aParam.z * mix(0.48, 2.25, pow(age, 0.72));
          float spin = (age - 0.5) * 0.95 + seed;
          float cs = cos(spin);
          float sn = sin(spin);
          vec2 rotated = vec2(position.x * cs - position.y * sn, position.x * sn + position.y * cs) * scale;

          vec3 camRight = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]);
          vec3 camUp = vec3(viewMatrix[0][1], viewMatrix[1][1], viewMatrix[2][1]);
          vec3 worldPos = worldCenter + camRight * rotated.x + camUp * rotated.y;

          vUv = uv;
          vAge = age;
          vColorInt = aColorInt;
          gl_Position = projectionMatrix * viewMatrix * vec4(worldPos, 1.0);
        }
      `,
      fragmentShader: `
        uniform sampler2D uMap;
        varying vec2 vUv;
        varying float vAge;
        varying vec4 vColorInt;

        vec4 sampleFlipbook(float frameIdx) {
          float fi = mod(floor(frameIdx), 16.0);
          float col = mod(fi, 4.0);
          float row = floor(fi / 4.0);
          // Row 0 is top of PNG (UV y in 0.75..1.0)
          vec2 cellUv = (vUv + vec2(col, 3.0 - row)) * 0.25;
          return texture2D(uMap, cellUv);
        }

        void main() {
          float fPos = vAge * 15.0;
          vec4 s0 = sampleFlipbook(fPos);
          vec4 s1 = sampleFlipbook(fPos + 1.0);
          vec4 tex = mix(s0, s1, fract(fPos));

          float fadeIn = smoothstep(0.0, 0.16, vAge);
          float fadeOut = smoothstep(1.0, 0.42, vAge);
          float alpha = tex.a * fadeIn * fadeOut * 0.34 * vColorInt.a;
          if (alpha < 0.004) discard;

          // Warm amber lower streetlamp bounce + cool dusk upper fill
          vec3 warmBounce = vec3(1.05, 0.86, 0.68);
          vec3 coolMist = vec3(0.66, 0.80, 0.96);
          vec3 litTint = mix(warmBounce, coolMist, smoothstep(0.05, 0.85, vAge));
          vec3 col = vColorInt.rgb * tex.rgb * litTint;
          gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.65));
        }
      `,
    });

    const mesh = new T.InstancedMesh(geo, mat, count);
    mesh.name = 'VFX_SteamVents';
    mesh.frustumCulled = false;
    mesh.renderOrder = 5;
    this.root.add(mesh);
  }

  _buildSparkSystem() {
    const sources = this.emitters.electric_sparks;
    if (!sources.length) return;

    const perSource = 56;
    const count = sources.length * perSource;
    const rng = makeSeededRandom(8821);

    const geo = new T.PlaneGeometry(0.058, 0.34);
    const origins = new Float32Array(count * 3);
    const velocities = new Float32Array(count * 3);
    const timings = new Float32Array(count * 4); // burstPeriod, burstOffset, sparkLife, sparkDelay
    const colors = new Float32Array(count * 4);  // rgb, intensity

    let idx = 0;
    for (let sIdx = 0; sIdx < sources.length; sIdx += 1) {
      const src = sources[sIdx];
      const period = 1.75 + sIdx * 0.45;
      const offset = 0.15 + sIdx * 0.75; // Staggered bursts so sparks crackle reliably

      // Subtle localized flicker light synced to the GPU spark burst cadence
      const flicker = new T.PointLight(src.color, 0, 7.5, 2.0);
      flicker.position.copy(src.position);
      this.root.add(flicker);
      this._sparkFlickerLights.push({ light: flicker, period, offset, intensity: src.intensity });

      // Bias spray slightly inward toward the alley center (z -> 0) so sparks arc into view
      const inwardZ = src.position.z >= 0 ? -1.0 : 1.0;

      for (let i = 0; i < perSource; i += 1) {
        origins[idx * 3] = src.position.x + (rng() - 0.5) * src.radius * 0.55;
        origins[idx * 3 + 1] = src.position.y + (rng() - 0.5) * 0.14;
        origins[idx * 3 + 2] = src.position.z + (rng() - 0.5) * src.radius * 0.55;

        const speed = 1.7 + rng() * 3.0;
        const spreadX = (rng() - 0.5) * 2.1;
        const spreadY = 0.35 + rng() * 1.55;
        const spreadZ = inwardZ * (0.65 + rng() * 1.35) + (rng() - 0.5) * 0.65;
        const dir = new T.Vector3(spreadX, spreadY, spreadZ).normalize();
        velocities[idx * 3] = dir.x * speed;
        velocities[idx * 3 + 1] = dir.y * speed;
        velocities[idx * 3 + 2] = dir.z * speed;

        timings[idx * 4] = period;
        timings[idx * 4 + 1] = offset;
        timings[idx * 4 + 2] = 0.95 + rng() * 0.68; // spark lifetime (reaches & bounces on road y=0.02)
        timings[idx * 4 + 3] = rng() * 0.55;        // staggered fire delay inside burst

        // Mix emitter color with hot white-amber spark core
        const sparkCol = src.color.clone().lerp(new T.Color('#ffe08c'), 0.52 + rng() * 0.32);
        colors[idx * 4] = sparkCol.r;
        colors[idx * 4 + 1] = sparkCol.g;
        colors[idx * 4 + 2] = sparkCol.b;
        colors[idx * 4 + 3] = src.intensity;
        idx += 1;
      }
    }

    geo.setAttribute('aOrigin', new T.InstancedBufferAttribute(origins, 3));
    geo.setAttribute('aVelocity', new T.InstancedBufferAttribute(velocities, 3));
    geo.setAttribute('aTiming', new T.InstancedBufferAttribute(timings, 4));
    geo.setAttribute('aColorInt', new T.InstancedBufferAttribute(colors, 4));

    const uniforms = {
      uTime: { value: 0 },
      uMap: { value: this.textures.spark },
      uFloorY: { value: 0.02 },
    };
    this._uniformSets.push(uniforms);

    const mat = new T.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: T.AdditiveBlending,
      side: T.DoubleSide,
      uniforms,
      vertexShader: `
        attribute vec3 aOrigin;
        attribute vec3 aVelocity;
        attribute vec4 aTiming;
        attribute vec4 aColorInt;
        uniform float uTime;
        uniform float uFloorY;
        varying vec2 vUv;
        varying float vAlpha;
        varying vec4 vColorInt;

        void main() {
          float period = aTiming.x;
          float offset = aTiming.y;
          float life = aTiming.z;
          float delay = aTiming.w;
          float cycleT = mod(uTime + period - offset, period);
          float t = cycleT - delay;

          vUv = uv;
          vColorInt = aColorInt;
          if (t < 0.0 || t > life) {
            vAlpha = 0.0;
            gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
            return;
          }

          float g = -9.8;
          // Exact ballistic floor intersection time at y = uFloorY (0.02)
          float dy = max(aOrigin.y - uFloorY, 0.001);
          float disc = max(aVelocity.y * aVelocity.y - 2.0 * g * dy, 0.0);
          float tHit = (-aVelocity.y - sqrt(disc)) / g;

          vec3 pos;
          vec3 vel;
          if (t <= tHit) {
            pos = aOrigin + aVelocity * t + vec3(0.0, 0.5 * g * t * t, 0.0);
            vel = aVelocity + vec3(0.0, g * t, 0.0);
          } else {
            // Post-bounce arc with horizontal drag and 0.42 vertical restitution
            vec3 hitPos = aOrigin + aVelocity * tHit + vec3(0.0, 0.5 * g * tHit * tHit, 0.0);
            hitPos.y = uFloorY;
            float vyHit = aVelocity.y + g * tHit;
            vec3 vBounce = vec3(aVelocity.x * 0.62, abs(vyHit) * 0.42, aVelocity.z * 0.62);
            float tb = t - tHit;
            pos = hitPos + vBounce * tb + vec3(0.0, 0.5 * g * tb * tb, 0.0);
            pos.y = max(pos.y, uFloorY);
            vel = vBounce + vec3(0.0, g * tb, 0.0);
          }

          float speed = length(vel);
          vec3 velDir = speed > 0.05 ? (vel / speed) : vec3(0.0, -1.0, 0.0);
          vec3 viewDir = normalize(cameraPosition - pos);
          vec3 sideDir = cross(velDir, viewDir);
          float sideLen = length(sideDir);
          sideDir = sideLen > 0.001 ? (sideDir / sideLen) : vec3(1.0, 0.0, 0.0);

          // Velocity-aligned stretching
          float stretch = clamp(0.65 + speed * 0.34, 0.65, 2.8);
          float normAge = t / life;
          float widthScale = mix(1.15, 0.45, normAge);
          vec3 worldPos = pos + sideDir * (position.x * widthScale) + velDir * (position.y * stretch);

          vAlpha = smoothstep(0.0, 0.05, normAge) * smoothstep(1.0, 0.58, normAge);
          gl_Position = projectionMatrix * viewMatrix * vec4(worldPos, 1.0);
        }
      `,
      fragmentShader: `
        uniform sampler2D uMap;
        varying vec2 vUv;
        varying float vAlpha;
        varying vec4 vColorInt;
        void main() {
          if (vAlpha <= 0.004) discard;
          vec4 tex = texture2D(uMap, vUv);
          float alpha = tex.a * vAlpha;
          if (alpha < 0.005) discard;
          // HDR emissive boost triggers UnrealBloomPass cleanly
          vec3 hdr = vColorInt.rgb * tex.rgb * (3.6 * vColorInt.a);
          gl_FragColor = vec4(hdr * alpha, alpha);
        }
      `,
    });

    const mesh = new T.InstancedMesh(geo, mat, count);
    mesh.name = 'VFX_ElectricSparks';
    mesh.frustumCulled = false;
    mesh.renderOrder = 6;
    this.root.add(mesh);
  }

  _buildPuddleRippleSystem() {
    const rippleList = this.emitters.puddle_ripples;
    if (!rippleList.length) return;

    const primary = rippleList[0];
    const spanX = Math.max(8.0, primary.radius * 2.0);
    const spanZ = 4.25; // Fits cleanly inside wet asphalt carriageway between raised curbs
    const geo = new T.PlaneGeometry(spanX, spanZ, 1, 1);
    geo.rotateX(-Math.PI / 2);

    const uniforms = {
      uTime: { value: 0 },
      uMap: { value: this.textures.ripple },
      uColor: { value: primary.color.clone() },
      uIntensity: { value: primary.intensity },
      uRainActive: { value: this.rainEnabled ? 1.0 : 0.0 },
      uSpan: { value: new T.Vector2(spanX, spanZ) },
    };
    this._uniformSets.push(uniforms);
    this._rippleUniforms = uniforms;

    const mat = new T.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: T.AdditiveBlending,
      uniforms,
      vertexShader: `
        varying vec2 vUv;
        varying vec3 vWorldPos;
        void main() {
          vUv = uv;
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWorldPos = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: `
        uniform float uTime;
        uniform sampler2D uMap;
        uniform vec3 uColor;
        uniform float uIntensity;
        uniform float uRainActive;
        uniform vec2 uSpan;
        varying vec2 vUv;
        varying vec3 vWorldPos;

        float hash21(vec2 p) {
          p = fract(p * vec2(123.34, 456.21));
          p += dot(p, p + 45.32);
          return fract(p.x * p.y);
        }

        float puddleMask(vec2 wp) {
          // Organic puddle patches concentrated along wheel ruts & road crown edges
          float n1 = sin(wp.x * 0.42 + cos(wp.y * 0.85)) * 0.5 + 0.5;
          float n2 = cos(wp.x * 0.95 - wp.y * 1.15) * 0.5 + 0.5;
          float rut = smoothstep(2.15, 1.35, abs(wp.y));
          return smoothstep(0.28, 0.72, n1 * 0.6 + n2 * 0.4) * rut;
        }

        float rippleLayer(vec2 worldXZ, float cellScale, float speed, float seedShift) {
          vec2 p = worldXZ * cellScale + seedShift;
          vec2 id = floor(p);
          vec2 f = fract(p);

          float h = hash21(id);
          float h2 = hash21(id + 17.3);
          float cycle = fract(uTime * speed + h);

          // Random drop center inside cell
          vec2 dropCenter = vec2(0.22 + 0.56 * h, 0.22 + 0.56 * h2);
          float radius = mix(0.08, 0.48, pow(cycle, 0.72));
          vec2 local = (f - dropCenter) / max(radius * 2.0, 0.001) + 0.5;
          if (local.x < 0.0 || local.x > 1.0 || local.y < 0.0 || local.y > 1.0) return 0.0;

          vec4 samp = texture2D(uMap, local);
          float env = smoothstep(0.0, 0.10, cycle) * smoothstep(1.0, 0.28, cycle);
          // Catch grazing light off the ripple normal crest
          vec2 slope = samp.rg * 2.0 - 1.0;
          float glint = 0.55 + 0.45 * clamp(dot(normalize(vec3(slope, 0.65)), normalize(vec3(0.45, 0.55, 0.70))), 0.0, 1.0);
          return samp.a * env * glint;
        }

        void main() {
          if (uRainActive <= 0.001) discard;
          vec2 xz = vWorldPos.xz;
          float mask = puddleMask(xz);
          if (mask < 0.02) discard;

          float r1 = rippleLayer(xz, 0.92, 1.25, 0.0);
          float r2 = rippleLayer(xz, 1.32, 1.55, 13.7);
          float r3 = rippleLayer(xz, 1.82, 1.85, 29.4);
          float rings = clamp(r1 + r2 * 0.88 + r3 * 0.72, 0.0, 1.45);

          // Soft edge fade along road boundaries
          float edgeX = smoothstep(0.0, 0.06, vUv.x) * smoothstep(1.0, 0.94, vUv.x);
          float edgeY = smoothstep(0.0, 0.10, vUv.y) * smoothstep(1.0, 0.90, vUv.y);
          float distFade = smoothstep(26.0, 3.0, length(cameraPosition - vWorldPos));

          float alpha = rings * (0.35 + 0.65 * mask) * edgeX * edgeY * distFade * uIntensity * uRainActive * 0.82;
          if (alpha < 0.004) discard;

          // Subtle sodium-amber & sky-cyan reflection tint on water rings
          vec3 tint = mix(uColor, vec3(1.0, 0.88, 0.70), 0.38);
          gl_FragColor = vec4(tint * alpha * 1.75, alpha);
        }
      `,
    });

    const mesh = new T.Mesh(geo, mat);
    mesh.name = 'VFX_PuddleRipples';
    mesh.position.set(primary.position.x, Math.max(primary.position.y, 0.024), primary.position.z);
    mesh.renderOrder = 3;
    mesh.visible = this.rainEnabled;
    this._rippleMesh = mesh;
    this.root.add(mesh);
  }

  _buildAmbientMistSystem(streetLampPositions) {
    const zones = this.emitters.ambient_dust_mist;
    if (!zones.length && !streetLampPositions.length) return;

    const rng = makeSeededRandom(5519);
    const moteCount = zones.length > 0 ? 72 : 0;
    const flareCount = streetLampPositions.length;
    const total = moteCount + flareCount;
    if (total === 0) return;

    const geo = new T.PlaneGeometry(1, 1);
    const origins = new Float32Array(total * 3);
    const params = new Float32Array(total * 4); // sizeX, sizeY, phase, kind (0=mote, 1=flare)
    const colors = new Float32Array(total * 4);

    let idx = 0;
    if (moteCount > 0) {
      const zone = zones[0];
      for (let i = 0; i < moteCount; i += 1) {
        origins[idx * 3] = zone.position.x + (rng() - 0.5) * zone.radius * 2.0;
        origins[idx * 3 + 1] = 0.55 + rng() * 4.4;
        origins[idx * 3 + 2] = zone.position.z + (rng() - 0.5) * Math.min(zone.radius, 3.8) * 2.0;

        const sz = 0.08 + rng() * 0.14;
        params[idx * 4] = sz;
        params[idx * 4 + 1] = sz;
        params[idx * 4 + 2] = rng() * 6.28318;
        params[idx * 4 + 3] = 0.0;

        colors[idx * 4] = zone.color.r;
        colors[idx * 4 + 1] = zone.color.g;
        colors[idx * 4 + 2] = zone.color.b;
        colors[idx * 4 + 3] = zone.intensity * 0.28;
        idx += 1;
      }
    }

    for (const lamp of streetLampPositions) {
      origins[idx * 3] = lamp.x;
      origins[idx * 3 + 1] = lamp.y;
      origins[idx * 3 + 2] = lamp.z;

      // Subtle horizontal anamorphic glow halo around streetlamp heads
      params[idx * 4] = 2.35;
      params[idx * 4 + 1] = 0.95;
      params[idx * 4 + 2] = idx * 1.1;
      params[idx * 4 + 3] = 1.0;

      colors[idx * 4] = 1.0;
      colors[idx * 4 + 1] = 0.76;
      colors[idx * 4 + 2] = 0.44;
      colors[idx * 4 + 3] = 0.32;
      idx += 1;
    }

    geo.setAttribute('aOrigin', new T.InstancedBufferAttribute(origins, 3));
    geo.setAttribute('aParam', new T.InstancedBufferAttribute(params, 4));
    geo.setAttribute('aColorInt', new T.InstancedBufferAttribute(colors, 4));

    const uniforms = {
      uTime: { value: 0 },
      uMap: { value: this.textures.flare },
    };
    this._uniformSets.push(uniforms);

    const mat = new T.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: T.AdditiveBlending,
      side: T.DoubleSide,
      uniforms,
      vertexShader: `
        attribute vec3 aOrigin;
        attribute vec4 aParam;
        attribute vec4 aColorInt;
        uniform float uTime;
        varying vec2 vUv;
        varying vec4 vColorInt;
        varying float vPulse;
        void main() {
          float isFlare = aParam.w;
          float phase = aParam.z;
          vec3 drift = (1.0 - isFlare) * vec3(
            sin(uTime * 0.32 + phase) * 0.45,
            cos(uTime * 0.26 + phase * 1.4) * 0.25,
            sin(uTime * 0.29 + phase * 0.7) * 0.35
          );
          vec3 center = aOrigin + drift;
          vec3 camRight = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]);
          vec3 camUp = vec3(viewMatrix[0][1], viewMatrix[1][1], viewMatrix[2][1]);
          vec3 worldPos = center + camRight * (position.x * aParam.x) + camUp * (position.y * aParam.y);

          vUv = uv;
          vColorInt = aColorInt;
          vPulse = isFlare > 0.5
            ? (0.90 + 0.10 * sin(uTime * 3.2 + phase))
            : (0.45 + 0.55 * sin(uTime * 1.15 + phase));
          gl_Position = projectionMatrix * viewMatrix * vec4(worldPos, 1.0);
        }
      `,
      fragmentShader: `
        uniform sampler2D uMap;
        varying vec2 vUv;
        varying vec4 vColorInt;
        varying float vPulse;
        void main() {
          vec4 tex = texture2D(uMap, vUv);
          float alpha = tex.a * vColorInt.a * vPulse;
          if (alpha < 0.004) discard;
          gl_FragColor = vec4(vColorInt.rgb * tex.rgb * alpha * 1.35, alpha);
        }
      `,
    });

    const mesh = new T.InstancedMesh(geo, mat, total);
    mesh.name = 'VFX_AmbientDustAndHalos';
    mesh.frustumCulled = false;
    mesh.renderOrder = 7;
    this.root.add(mesh);
  }

  _buildReactiveImpactBurst() {
    // Dedicated 1-draw-call GPU pool fired on demand by triggerImpactBurst(position, color)
    const count = 64;
    const rng = makeSeededRandom(9941);
    const geo = new T.PlaneGeometry(0.036, 0.26);
    const velocities = new Float32Array(count * 3);
    const lives = new Float32Array(count);

    for (let i = 0; i < count; i += 1) {
      const theta = rng() * Math.PI * 2;
      const elev = (rng() - 0.15) * Math.PI * 0.55;
      const speed = 2.2 + rng() * 4.4;
      velocities[i * 3] = Math.cos(theta) * Math.cos(elev) * speed;
      velocities[i * 3 + 1] = Math.max(0.45, Math.sin(elev) * speed + 1.2);
      velocities[i * 3 + 2] = Math.sin(theta) * Math.cos(elev) * speed;
      lives[i] = 0.45 + rng() * 0.55;
    }

    geo.setAttribute('aVelocity', new T.InstancedBufferAttribute(velocities, 3));
    geo.setAttribute('aLife', new T.InstancedBufferAttribute(lives, 1));

    const uniforms = {
      uTime: { value: 0 },
      uBurstStart: { value: -999.0 },
      uBurstOrigin: { value: new T.Vector3(0, -100, 0) },
      uBurstColor: { value: new T.Color('#ffaa44') },
      uMap: { value: this.textures.spark },
      uFloorY: { value: 0.02 },
    };
    this._uniformSets.push(uniforms);
    this._burstUniforms = uniforms;

    const mat = new T.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: T.AdditiveBlending,
      side: T.DoubleSide,
      uniforms,
      vertexShader: `
        attribute vec3 aVelocity;
        attribute float aLife;
        uniform float uTime;
        uniform float uBurstStart;
        uniform vec3 uBurstOrigin;
        uniform float uFloorY;
        varying vec2 vUv;
        varying float vAlpha;
        void main() {
          float t = uTime - uBurstStart;
          vUv = uv;
          if (t < 0.0 || t > aLife) {
            vAlpha = 0.0;
            gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
            return;
          }
          float g = -9.8;
          float dy = max(uBurstOrigin.y - uFloorY, 0.001);
          float disc = max(aVelocity.y * aVelocity.y - 2.0 * g * dy, 0.0);
          float tHit = (-aVelocity.y - sqrt(disc)) / g;

          vec3 pos;
          vec3 vel;
          if (t <= tHit) {
            pos = uBurstOrigin + aVelocity * t + vec3(0.0, 0.5 * g * t * t, 0.0);
            vel = aVelocity + vec3(0.0, g * t, 0.0);
          } else {
            vec3 hitPos = uBurstOrigin + aVelocity * tHit + vec3(0.0, 0.5 * g * tHit * tHit, 0.0);
            hitPos.y = uFloorY;
            float vyHit = aVelocity.y + g * tHit;
            vec3 vBounce = vec3(aVelocity.x * 0.58, abs(vyHit) * 0.44, aVelocity.z * 0.58);
            float tb = t - tHit;
            pos = hitPos + vBounce * tb + vec3(0.0, 0.5 * g * tb * tb, 0.0);
            pos.y = max(pos.y, uFloorY);
            vel = vBounce + vec3(0.0, g * tb, 0.0);
          }

          float speed = length(vel);
          vec3 velDir = speed > 0.05 ? (vel / speed) : vec3(0.0, -1.0, 0.0);
          vec3 viewDir = normalize(cameraPosition - pos);
          vec3 sideDir = cross(velDir, viewDir);
          float sLen = length(sideDir);
          sideDir = sLen > 0.001 ? (sideDir / sLen) : vec3(1.0, 0.0, 0.0);

          float normAge = t / aLife;
          float stretch = clamp(0.7 + speed * 0.32, 0.7, 3.0);
          vec3 worldPos = pos + sideDir * position.x + velDir * (position.y * stretch);
          vAlpha = smoothstep(0.0, 0.04, normAge) * smoothstep(1.0, 0.45, normAge);
          gl_Position = projectionMatrix * viewMatrix * vec4(worldPos, 1.0);
        }
      `,
      fragmentShader: `
        uniform sampler2D uMap;
        uniform vec3 uBurstColor;
        varying vec2 vUv;
        varying float vAlpha;
        void main() {
          if (vAlpha <= 0.004) discard;
          vec4 tex = texture2D(uMap, vUv);
          float a = tex.a * vAlpha;
          if (a < 0.005) discard;
          gl_FragColor = vec4(uBurstColor * tex.rgb * 3.1 * a, a);
        }
      `,
    });

    const mesh = new T.InstancedMesh(geo, mat, count);
    mesh.name = 'VFX_ReactiveImpactBurst';
    mesh.frustumCulled = false;
    mesh.renderOrder = 8;
    this._burstMesh = mesh;
    this.root.add(mesh);
  }

  /**
   * Fire an instant GPU burst of bouncing velocity-stretched sparks at a world position.
   * Accepts a THREE.Vector3 (Three.js Y-up) or [x, y, z] array.
   */
  triggerImpactBurst(position, color = '#ffaa44') {
    if (!this._burstUniforms) return;
    if (position instanceof T.Vector3) {
      this._burstUniforms.uBurstOrigin.value.copy(position);
    } else if (Array.isArray(position) && position.length >= 3) {
      this._burstUniforms.uBurstOrigin.value.set(position[0], position[1], position[2]);
    }
    this._burstUniforms.uBurstColor.value.set(color);
    this._burstUniforms.uBurstStart.value = this.elapsed;
  }

  /**
   * Trigger a smooth damped multi-frequency camera micro-shake.
   */
  triggerCameraShake(intensity = 0.12, duration = 0.28) {
    this._shake.active = true;
    this._shake.time = 0;
    this._shake.duration = Math.max(0.05, Number(duration) || 0.25);
    this._shake.intensity = Math.max(this._shake.intensity, Math.min(0.65, Number(intensity) || 0.1));
  }

  setEnabled(flag) {
    this.enabled = Boolean(flag);
    this.root.visible = this.enabled;
    for (const item of this._sparkFlickerLights) {
      if (!this.enabled) item.light.intensity = 0;
    }
  }

  setRainEnabled(flag) {
    this.rainEnabled = Boolean(flag);
    if (this._rippleUniforms) {
      this._rippleUniforms.uRainActive.value = this.rainEnabled ? 1.0 : 0.0;
    }
    if (this._rippleMesh) {
      this._rippleMesh.visible = this.rainEnabled;
    }
  }

  update(deltaSeconds) {
    this.elapsed += deltaSeconds;
    if (this.enabled) {
      for (const u of this._uniformSets) {
        u.uTime.value = this.elapsed;
      }
      for (const item of this._sparkFlickerLights) {
        const cycleT = (this.elapsed + item.period - item.offset) % item.period;
        if (cycleT >= 0.0 && cycleT < 0.42) {
          const buzz = 0.5 + 0.5 * Math.sin(this.elapsed * 58.0);
          item.light.intensity = (2.8 + 4.4 * buzz) * item.intensity;
        } else {
          item.light.intensity = 0.0;
        }
      }
    }

    if (this._shake.active) {
      this._shake.time += deltaSeconds;
      const t = this._shake.time / this._shake.duration;
      if (t >= 1.0) {
        this._shake.active = false;
        this._shake.intensity = 0;
        this._shake.offset.set(0, 0, 0);
      } else {
        const env = (1.0 - t) * (1.0 - t) * this._shake.intensity;
        const s = this._shake.time;
        this._shake.offset.set(
          Math.sin(s * 61.0) * env,
          Math.cos(s * 73.0) * env * 0.85,
          Math.sin(s * 47.0 + 1.3) * env * 0.65
        );
      }
    }
  }

  applyCameraShake(camera) {
    if (this._shake.active) {
      camera.position.add(this._shake.offset);
    }
  }

  restoreCameraShake(camera) {
    if (this._shake.active) {
      camera.position.sub(this._shake.offset);
    }
  }
}
