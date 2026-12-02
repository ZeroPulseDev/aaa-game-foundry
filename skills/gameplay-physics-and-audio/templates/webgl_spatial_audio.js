/**
 * SpatialAudioEngine — Zero-Asset Procedural 3D Web Audio Engine.
 *
 * Synthesizes all ambient and reactive game audio cleanly via Web Audio API
 * (AudioContext + HRTF PannerNode, unlocked on first user gesture):
 *   - Rain & Wind Ambience (bandpass-filtered stereo pink noise synced to Rain toggle)
 *   - 3D Neon Transformer Hum (60 Hz + 120 Hz harmonic buzz + subtle crackle per neon sign)
 *   - Wet Footsteps (synthesized filtered splash + low boot thud synced to stride)
 *   - Impact & Knockover SFX (3D-panned metallic clang / concrete thud)
 *   - Checkpoint Capture Chime & Completion Arpeggio
 */
import * as T from 'three';

export class SpatialAudioEngine {
  constructor(options = {}) {
    this.enabled = options.enabled !== false;
    this.rainEnabled = options.rainEnabled !== false;
    this.neonPositions = [];
    this.ctx = null;
    this.masterGain = null;
    this.rainGain = null;
    this.windGain = null;
    this.pinkBuffer = null;
    this.whiteBuffer = null;
    this.initialized = false;
    this._camFwd = new T.Vector3();
    this._camUp = new T.Vector3();

    this._unlockHandler = () => this.unlock();
    window.addEventListener('pointerdown', this._unlockHandler, { passive: true });
    window.addEventListener('keydown', this._unlockHandler, { passive: true });
  }

  addNeonSource(worldPosition) {
    const pos = worldPosition instanceof T.Vector3
      ? worldPosition.clone()
      : new T.Vector3(worldPosition[0] || 0, worldPosition[1] || 0, worldPosition[2] || 0);
    this.neonPositions.push(pos);
    if (this.initialized) {
      this._spawnNeonNode(pos);
    }
  }

  unlock() {
    if (!this.enabled) return;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;

    if (!this.ctx) {
      try {
        this.ctx = new AudioCtx();
      } catch {
        return;
      }
      this._buildAudioGraph();
    }
    if (this.ctx && this.ctx.state === 'suspended') {
      this.ctx.resume().catch(() => {});
    }
  }

  _createNoiseBuffers() {
    const sr = this.ctx.sampleRate;
    const length = sr * 3;

    // Pink noise (Paul Kellet 7-pole approximation) for smooth rain & alley wind
    const pink = this.ctx.createBuffer(2, length, sr);
    for (let ch = 0; ch < 2; ch += 1) {
      const data = pink.getChannelData(ch);
      let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
      for (let i = 0; i < length; i += 1) {
        const w = Math.random() * 2 - 1;
        b0 = 0.99886 * b0 + w * 0.0555179;
        b1 = 0.99332 * b1 + w * 0.0750759;
        b2 = 0.96900 * b2 + w * 0.1538520;
        b3 = 0.86650 * b3 + w * 0.3104856;
        b4 = 0.55000 * b4 + w * 0.5329522;
        b5 = -0.7616 * b5 - w * 0.0168980;
        data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362) * 0.055;
        b6 = w * 0.115926;
      }
    }
    this.pinkBuffer = pink;

    // Short white noise buffer for splashes, sparks, and metallic transients
    const white = this.ctx.createBuffer(1, Math.floor(sr * 0.5), sr);
    const wData = white.getChannelData(0);
    for (let i = 0; i < wData.length; i += 1) {
      wData[i] = Math.random() * 2 - 1;
    }
    this.whiteBuffer = white;
  }

  _buildAudioGraph() {
    this.masterGain = this.ctx.createGain();
    this.masterGain.gain.value = this.enabled ? 0.55 : 0.0;
    this.masterGain.connect(this.ctx.destination);

    this._createNoiseBuffers();

    // 1. Rain ambience (bandpass pink noise synced to Rain: On / Off)
    const rainSrc = this.ctx.createBufferSource();
    rainSrc.buffer = this.pinkBuffer;
    rainSrc.loop = true;
    const rainFilter = this.ctx.createBiquadFilter();
    rainFilter.type = 'bandpass';
    rainFilter.frequency.value = 1480;
    rainFilter.Q.value = 0.72;
    this.rainGain = this.ctx.createGain();
    this.rainGain.gain.value = this.rainEnabled ? 0.24 : 0.0;
    rainSrc.connect(rainFilter).connect(this.rainGain).connect(this.masterGain);
    rainSrc.start();

    // 2. Low urban canyon wind (slow LFO-swept low bandpass pink noise)
    const windSrc = this.ctx.createBufferSource();
    windSrc.buffer = this.pinkBuffer;
    windSrc.loop = true;
    const windFilter = this.ctx.createBiquadFilter();
    windFilter.type = 'bandpass';
    windFilter.frequency.value = 250;
    windFilter.Q.value = 1.85;
    const lfo = this.ctx.createOscillator();
    lfo.frequency.value = 0.14;
    const lfoGain = this.ctx.createGain();
    lfoGain.gain.value = 75;
    lfo.connect(lfoGain).connect(windFilter.frequency);
    this.windGain = this.ctx.createGain();
    this.windGain.gain.value = 0.18;
    windSrc.connect(windFilter).connect(this.windGain).connect(this.masterGain);
    windSrc.start();
    lfo.start();

    // 3. 3D-positioned Neon Transformer Hum nodes
    for (const pos of this.neonPositions) {
      this._spawnNeonNode(pos);
    }

    this.initialized = true;
  }

  _spawnNeonNode(pos) {
    const ctx = this.ctx;
    const panner = ctx.createPanner();
    panner.panningModel = 'HRTF';
    panner.distanceModel = 'inverse';
    panner.refDistance = 1.8;
    panner.maxDistance = 18.0;
    panner.rolloffFactor = 1.35;
    this._setPannerPosition(panner, pos);

    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.value = 260;
    filter.Q.value = 1.5;

    const humGain = ctx.createGain();
    humGain.gain.value = 0.075;

    // 60 Hz fundamental + 120 Hz transformer harmonic
    const osc60 = ctx.createOscillator();
    osc60.type = 'sawtooth';
    osc60.frequency.value = 60;
    const g60 = ctx.createGain();
    g60.gain.value = 0.45;

    const osc120 = ctx.createOscillator();
    osc120.type = 'triangle';
    osc120.frequency.value = 120;
    const g120 = ctx.createGain();
    g120.gain.value = 0.65;

    // Subtle electrical hum flutter LFO
    const buzzLfo = ctx.createOscillator();
    buzzLfo.frequency.value = 7.2 + Math.random() * 3.5;
    const buzzAmp = ctx.createGain();
    buzzAmp.gain.value = 0.018;
    buzzLfo.connect(buzzAmp).connect(humGain.gain);

    osc60.connect(g60).connect(filter);
    osc120.connect(g120).connect(filter);
    filter.connect(humGain).connect(panner).connect(this.masterGain);
    osc60.start();
    osc120.start();
    buzzLfo.start();
  }

  _setPannerPosition(panner, pos) {
    const now = this.ctx.currentTime;
    if (panner.positionX) {
      panner.positionX.setValueAtTime(pos.x, now);
      panner.positionY.setValueAtTime(pos.y, now);
      panner.positionZ.setValueAtTime(pos.z, now);
    } else if (panner.setPosition) {
      panner.setPosition(pos.x, pos.y, pos.z);
    }
  }

  updateListener(camera) {
    if (!this.initialized || !this.ctx || !this.enabled) return;
    const listener = this.ctx.listener;
    const now = this.ctx.currentTime;
    const p = camera.position;
    camera.getWorldDirection(this._camFwd);
    this._camUp.set(0, 1, 0).applyQuaternion(camera.quaternion);

    if (listener.positionX) {
      listener.positionX.setValueAtTime(p.x, now);
      listener.positionY.setValueAtTime(p.y, now);
      listener.positionZ.setValueAtTime(p.z, now);
      listener.forwardX.setValueAtTime(this._camFwd.x, now);
      listener.forwardY.setValueAtTime(this._camFwd.y, now);
      listener.forwardZ.setValueAtTime(this._camFwd.z, now);
      listener.upX.setValueAtTime(this._camUp.x, now);
      listener.upY.setValueAtTime(this._camUp.y, now);
      listener.upZ.setValueAtTime(this._camUp.z, now);
    } else if (listener.setPosition) {
      listener.setPosition(p.x, p.y, p.z);
      listener.setOrientation(
        this._camFwd.x, this._camFwd.y, this._camFwd.z,
        this._camUp.x, this._camUp.y, this._camUp.z
      );
    }
  }

  setEnabled(flag) {
    this.enabled = Boolean(flag);
    if (this.enabled) this.unlock();
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(this.enabled ? 0.55 : 0.0, this.ctx.currentTime, 0.06);
    }
  }

  setRainEnabled(flag) {
    this.rainEnabled = Boolean(flag);
    if (this.rainGain && this.ctx) {
      this.rainGain.gain.setTargetAtTime(this.rainEnabled ? 0.24 : 0.0, this.ctx.currentTime, 0.14);
    }
  }

  playFootstep(sprinting = false) {
    if (!this.enabled || !this.initialized || !this.ctx || this.ctx.state !== 'running') return;
    const now = this.ctx.currentTime;
    const level = sprinting ? 0.22 : 0.14;

    // Wet splash noise burst
    const src = this.ctx.createBufferSource();
    src.buffer = this.whiteBuffer;
    const bp = this.ctx.createBiquadFilter();
    bp.type = 'bandpass';
    bp.frequency.value = (this.rainEnabled ? 2200 : 1200) + Math.random() * 700;
    bp.Q.value = 1.1;
    const env = this.ctx.createGain();
    env.gain.setValueAtTime(0.0001, now);
    env.gain.exponentialRampToValueAtTime(level, now + 0.008);
    env.gain.exponentialRampToValueAtTime(0.0001, now + 0.095);
    src.connect(bp).connect(env).connect(this.masterGain);
    src.start(now);
    src.stop(now + 0.11);

    // Low boot heel thud
    const thud = this.ctx.createOscillator();
    thud.type = 'sine';
    const baseFreq = 86 + Math.random() * 22;
    thud.frequency.setValueAtTime(baseFreq, now);
    thud.frequency.exponentialRampToValueAtTime(42, now + 0.065);
    const tEnv = this.ctx.createGain();
    tEnv.gain.setValueAtTime(level * 0.75, now);
    tEnv.gain.exponentialRampToValueAtTime(0.0001, now + 0.075);
    thud.connect(tEnv).connect(this.masterGain);
    thud.start(now);
    thud.stop(now + 0.085);
  }

  playImpact(worldPos, materialType = 'metal', speed = 3.5) {
    if (!this.enabled || !this.initialized || !this.ctx || this.ctx.state !== 'running') return;
    const now = this.ctx.currentTime;
    const gainScale = Math.min(0.45, Math.max(0.08, (speed / 6.5) * 0.34));

    const panner = this.ctx.createPanner();
    panner.panningModel = 'HRTF';
    panner.distanceModel = 'inverse';
    panner.refDistance = 2.0;
    panner.maxDistance = 24.0;
    this._setPannerPosition(panner, worldPos);
    panner.connect(this.masterGain);

    if (materialType === 'metal') {
      // Metallic barrel / trash can clang (inharmonic partials + crisp transient)
      const partials = [312, 548, 894, 1415];
      const pitchJitter = 0.92 + Math.random() * 0.16;
      for (let i = 0; i < partials.length; i += 1) {
        const osc = this.ctx.createOscillator();
        osc.type = i % 2 === 0 ? 'triangle' : 'sine';
        osc.frequency.setValueAtTime(partials[i] * pitchJitter, now);
        const env = this.ctx.createGain();
        const decay = 0.36 / (1 + i * 0.45);
        env.gain.setValueAtTime(gainScale * (0.45 / (i + 1)), now);
        env.gain.exponentialRampToValueAtTime(0.0001, now + decay);
        osc.connect(env).connect(panner);
        osc.start(now);
        osc.stop(now + decay + 0.02);
      }
    } else {
      // Concrete / heavy crate low thud
      const body = this.ctx.createOscillator();
      body.type = 'sine';
      body.frequency.setValueAtTime(145 + Math.random() * 25, now);
      body.frequency.exponentialRampToValueAtTime(48, now + 0.15);
      const env = this.ctx.createGain();
      env.gain.setValueAtTime(gainScale * 0.8, now);
      env.gain.exponentialRampToValueAtTime(0.0001, now + 0.17);
      body.connect(env).connect(panner);
      body.start(now);
      body.stop(now + 0.19);
    }

    // Short impact scrape transient
    const noise = this.ctx.createBufferSource();
    noise.buffer = this.whiteBuffer;
    const filt = this.ctx.createBiquadFilter();
    filt.type = 'bandpass';
    filt.frequency.value = materialType === 'metal' ? 2400 : 520;
    const nEnv = this.ctx.createGain();
    nEnv.gain.setValueAtTime(gainScale * 0.5, now);
    nEnv.gain.exponentialRampToValueAtTime(0.0001, now + 0.06);
    noise.connect(filt).connect(nEnv).connect(panner);
    noise.start(now);
    noise.stop(now + 0.075);
  }

  playCheckpointChime(index = 0, total = 3) {
    if (!this.enabled || !this.initialized || !this.ctx || this.ctx.state !== 'running') return;
    const now = this.ctx.currentTime;
    const notes = index + 1 >= total ? [523.25, 659.25, 783.99, 1046.5] : [440 + index * 88, 659.25 + index * 110];
    notes.forEach((freq, i) => {
      const startAt = now + i * 0.065;
      const osc = this.ctx.createOscillator();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(freq, startAt);
      const env = this.ctx.createGain();
      env.gain.setValueAtTime(0.0001, startAt);
      env.gain.exponentialRampToValueAtTime(0.16, startAt + 0.015);
      env.gain.exponentialRampToValueAtTime(0.0001, startAt + 0.42);
      osc.connect(env).connect(this.masterGain);
      osc.start(startAt);
      osc.stop(startAt + 0.45);
    });
  }
}
