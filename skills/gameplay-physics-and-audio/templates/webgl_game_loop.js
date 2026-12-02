/**
 * FoundryGameLoop — Checkpoint, Timer, Objective HUD & Replay Manager.
 *
 * Reads gameplay_loop from scene_manifest.json, renders an animated checkpoint
 * beacon ring + beam, updates the minimal HUD (current objective, 0/3 counter,
 * elapsed timer), triggers chime + particle burst on capture, and displays a
 * clean completion card with a Replay button.
 */
import * as T from 'three';

export class FoundryGameLoop {
  constructor(options) {
    this.scene = options.scene;
    this.route = options.route || [];
    this.accentColor = options.accentColor || '#38D9F5';
    this.reachRadius = options.reachRadius ?? 0.65;
    this.ui = options.ui;
    this.onCheckpointCaptured = options.onCheckpointCaptured || (() => {});
    this.onCompleted = options.onCompleted || (() => {});

    this.targetIndex = 0;
    this.elapsedSeconds = 0;
    this.completed = false;
    this.propsKnocked = 0;

    this.beaconGroup = new T.Group();
    this.beaconGroup.name = 'Foundry_CheckpointBeacon';
    const ring = new T.Mesh(
      new T.TorusGeometry(0.48, 0.026, 10, 44),
      new T.MeshBasicMaterial({ color: this.accentColor, toneMapped: false })
    );
    ring.rotation.x = -Math.PI / 2;
    const beam = new T.Mesh(
      new T.CylinderGeometry(0.32, 0.46, 2.2, 24, 1, true),
      new T.MeshBasicMaterial({
        color: this.accentColor,
        transparent: true,
        opacity: 0.14,
        depthWrite: false,
        blending: T.AdditiveBlending,
        side: T.DoubleSide,
      })
    );
    beam.position.y = 1.1;
    this.beaconRing = ring;
    this.beaconBeam = beam;
    this.beaconGroup.add(ring, beam);
    this.scene.add(this.beaconGroup);

    this.refreshHud();
  }

  formatTime(sec) {
    const mins = Math.floor(sec / 60);
    const rem = sec - mins * 60;
    const whole = Math.floor(rem);
    const tenths = Math.floor((rem - whole) * 10);
    return `${String(mins).padStart(2, '0')}:${String(whole).padStart(2, '0')}.${tenths}`;
  }

  setPropsKnocked(count) {
    this.propsKnocked = count;
    if (this.ui.completeProps) {
      this.ui.completeProps.textContent = String(count);
    }
  }

  refreshHud() {
    const total = this.route.length;
    const done = Math.min(this.targetIndex, total);
    if (this.ui.counter) {
      this.ui.counter.textContent = `${done}/${total}`;
    }
    if (this.ui.timer) {
      this.ui.timer.textContent = this.formatTime(this.elapsedSeconds);
    }

    const active = this.targetIndex < total;
    this.beaconGroup.visible = active;
    if (active) {
      const pt = this.route[this.targetIndex].point;
      this.beaconGroup.position.set(pt.x, pt.y + 0.032, pt.z);
      if (this.ui.objective) {
        this.ui.objective.textContent = `${this.targetIndex + 1} / ${total} · ${this.route[this.targetIndex].label}`;
      }
      if (this.ui.completeCard) {
        this.ui.completeCard.hidden = true;
      }
    } else {
      if (this.ui.objective) {
        this.ui.objective.textContent = 'Route complete';
      }
      if (this.ui.completeCard) {
        this.ui.completeCard.hidden = false;
        if (this.ui.completeTime) this.ui.completeTime.textContent = this.formatTime(this.elapsedSeconds);
        if (this.ui.completeCheckpoints) this.ui.completeCheckpoints.textContent = `${total}/${total}`;
        if (this.ui.completeProps) this.ui.completeProps.textContent = String(this.propsKnocked);
      }
    }
  }

  checkPlayerPosition(playerPos) {
    if (this.targetIndex >= this.route.length) return false;
    const stage = this.route[this.targetIndex];
    if (playerPos.distanceTo(stage.point) <= this.reachRadius) {
      const capturedIdx = this.targetIndex;
      this.targetIndex += 1;
      const isFinal = this.targetIndex >= this.route.length;
      if (isFinal) this.completed = true;
      this.refreshHud();
      this.onCheckpointCaptured({
        index: capturedIdx,
        total: this.route.length,
        label: stage.label,
        position: stage.point.clone().add(new T.Vector3(0, 0.35, 0)),
        isFinal,
      });
      if (isFinal) {
        this.onCompleted(this.getState());
      }
      return true;
    }
    return false;
  }

  update(dt) {
    if (!this.completed) {
      this.elapsedSeconds += dt;
      if (this.ui.timer) {
        this.ui.timer.textContent = this.formatTime(this.elapsedSeconds);
      }
    }
    if (this.beaconGroup.visible) {
      const pulse = 1.0 + 0.06 * Math.sin(performance.now() * 0.005);
      this.beaconRing.scale.set(pulse, pulse, 1);
      this.beaconBeam.material.opacity = 0.11 + 0.05 * Math.sin(performance.now() * 0.004);
    }
  }

  reset() {
    this.targetIndex = 0;
    this.elapsedSeconds = 0;
    this.completed = false;
    this.propsKnocked = 0;
    this.refreshHud();
  }

  getState() {
    return {
      reached: this.targetIndex,
      total: this.route.length,
      completed: this.completed,
      elapsed_s: Number(this.elapsedSeconds.toFixed(2)),
      props_knocked: this.propsKnocked,
    };
  }
}
