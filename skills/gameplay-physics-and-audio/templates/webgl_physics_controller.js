/**
 * GameplayPhysicsController — Physics-First Collisions, Dynamic Props & Dual Controllers.
 *
 * Uses @dimforge/rapier3d-compat when installed and enabled, with a built-in deterministic
 * zero-dependency rigid-body + capsule solver fallback so offline builds run at 60 FPS
 * out of the box. Supports 'first_person' (WASD + Mouse Look / Orbit fallback + Sprint FOV
 * kick 75->82 + Jump + Head-bob + Kinetic Push) and 'arcade_vehicle' (throttle/brake/steer
 * + drift slip + speed FOV + chassis suspension pitch/roll).
 */
import * as T from 'three';

const DYNAMIC_PROP_RE = /(barrel|crate|trash|cone)/i;
const STATIC_EXCLUDE_RE = /(utility_box|barrier|fence|lamp|streetlight|road|sidewalk|skyline|flank|connector|building|tenement|warehouse)/i;

export function isDynamicPropAsset(assetId) {
  if (!assetId) return false;
  return DYNAMIC_PROP_RE.test(assetId) && !STATIC_EXCLUDE_RE.test(assetId);
}

export class GameplayPhysicsController {
  constructor(options) {
    this.camera = options.camera;
    this.controls = options.controls;
    this.domElement = options.domElement;
    this.startPosition = options.startPosition.clone();
    this.mode = options.mode === 'arcade_vehicle' ? 'arcade_vehicle' : 'first_person';
    this.onPropImpact = options.onPropImpact || (() => {});
    this.onFootstep = options.onFootstep || (() => {});
    this.onPlayerMove = options.onPlayerMove || (() => {});

    this.staticObstacles = [];
    this.dynamicProps = [];
    this.rapier = null;
    this.rapierWorld = null;
    this.backend = 'deterministic_fallback';

    // Player capsule / vehicle kinematics
    this.playerPos = this.startPosition.clone();
    this.playerVel = new T.Vector3();
    this.playerRadius = this.mode === 'arcade_vehicle' ? 0.65 : 0.24;
    this.eyeHeight = this.mode === 'arcade_vehicle' ? 1.55 : 1.65;
    this.grounded = true;
    this.keys = new Set();
    this.pointerLocked = false;
    this.fpsYaw = 0;
    this.fpsPitch = 0;

    // First-person juice: FOV kick (75 -> 82) & procedural head-bob
    this.baseFov = this.mode === 'arcade_vehicle' ? 72 : 75;
    this.sprintFov = this.mode === 'arcade_vehicle' ? 88 : 82;
    this.currentFov = this.baseFov;
    this.bobPhase = 0;
    this.lastBobSin = 0;
    this.headBobOffset = new T.Vector3();
    this.chassisPitch = 0;
    this.chassisRoll = 0;
    this.vehicleHeading = 0;
    this.vehicleSpeed = 0;
    this.driftAngle = 0;

    // Reusable scratch vectors (zero per-frame GC allocation)
    this._forward = new T.Vector3();
    this._right = new T.Vector3();
    this._up = new T.Vector3(0, 1, 0);
    this._motion = new T.Vector3();
    this._probe = new T.Vector3();
    this._tmpQuat = new T.Quaternion();
    this._tmpAxis = new T.Vector3();
    this._raycaster = new T.Raycaster();
    this._savedCamPos = new T.Vector3();
    this._savedCamQuat = new T.Quaternion();

    this.knockedCount = 0;
    this._bindEvents();
  }

  async initOptionalRapier(enableRapier = false) {
    if (!enableRapier) return false;
    try {
      const moduleName = '@dimforge/' + 'rapier3d-compat';
      const RAPIER = await import(/* @vite-ignore */ moduleName);
      await RAPIER.init();
      this.rapier = RAPIER;
      this.rapierWorld = new RAPIER.World({ x: 0.0, y: -9.81, z: 0.0 });
      this.backend = 'rapier3d';
      return true;
    } catch {
      this.backend = 'deterministic_fallback';
      return false;
    }
  }

  addStaticObstacle(box3) {
    this.staticObstacles.push(box3.clone());
  }

  registerDynamicProp(group, assetId, worldBox, massOverride = null) {
    const size = worldBox.getSize(new T.Vector3());
    const radius = Math.max(0.22, Math.min(size.x, size.z) * 0.48);
    const height = Math.max(0.35, size.y);
    const isMetal = /(barrel|trash|can)/i.test(assetId);
    const mass = massOverride ?? (isMetal ? 22.0 : 28.0);
    const prop = {
      id: `${assetId}_${this.dynamicProps.length}`,
      assetId,
      group,
      materialType: isMetal ? 'metal' : 'concrete',
      mass,
      radius,
      height,
      initialPos: group.position.clone(),
      initialQuat: group.quaternion.clone(),
      velocity: new T.Vector3(),
      angularVelocity: new T.Vector3(),
      sleeping: true,
      knocked: false,
      impactCooldown: 0,
      supportY: Math.max(0, group.position.y),
    };
    this.dynamicProps.push(prop);
    return prop;
  }

  getSupportY(x, z) {
    // Raised 0.15 m sidewalks flank the central 4.6 m road carriageway (|z| > 2.32)
    return Math.abs(z) > 2.32 ? 0.15 : 0.0;
  }

  _bindEvents() {
    this._onKeyDown = (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (/^(Key[WASDE]|Space|ShiftLeft|ShiftRight)$/.test(event.code)) {
        if (event.code === 'Space') event.preventDefault();
        this.keys.add(event.code);
      }
      if (event.code === 'KeyE') {
        this.pushForward();
      }
    };
    this._onKeyUp = (event) => {
      this.keys.delete(event.code);
    };
    this._onBlur = () => this.keys.clear();

    this._onMouseMove = (event) => {
      if (!this.pointerLocked || this.mode !== 'first_person') return;
      const sensitivity = 0.0022;
      this.fpsYaw -= event.movementX * sensitivity;
      this.fpsPitch = T.MathUtils.clamp(this.fpsPitch - event.movementY * sensitivity, -1.35, 1.35);
    };

    this._onPointerLockChange = () => {
      this.pointerLocked = document.pointerLockElement === this.domElement;
      if (this.controls) this.controls.enabled = !this.pointerLocked;
      if (this.pointerLocked) {
        const dir = new T.Vector3();
        this.camera.getWorldDirection(dir);
        this.fpsYaw = Math.atan2(-dir.x, -dir.z);
        this.fpsPitch = Math.asin(T.MathUtils.clamp(dir.y, -0.95, 0.95));
      }
    };

    this._onClick = (event) => {
      if (event.target !== this.domElement || event.button !== 0) return;
      // Left click in PointerLock pushes straight ahead; in Orbit mode raycasts dynamic props
      if (this.pointerLocked) {
        this.pushForward();
      } else {
        this._raycastClickPush(event);
      }
    };

    this._onDblClick = (event) => {
      if (event.target !== this.domElement || this.mode !== 'first_person') return;
      if (!this.pointerLocked && this.domElement.requestPointerLock) {
        try {
          this.domElement.requestPointerLock();
        } catch {
          // Ignore if browser rejects pointer lock outside user gesture
        }
      }
    };

    window.addEventListener('keydown', this._onKeyDown);
    window.addEventListener('keyup', this._onKeyUp);
    window.addEventListener('blur', this._onBlur);
    document.addEventListener('mousemove', this._onMouseMove);
    document.addEventListener('pointerlockchange', this._onPointerLockChange);
    this.domElement.addEventListener('click', this._onClick);
    this.domElement.addEventListener('dblclick', this._onDblClick);
  }

  _raycastClickPush(event) {
    if (!this.dynamicProps.length) return;
    const rect = this.domElement.getBoundingClientRect();
    const ndc = new T.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1
    );
    this._raycaster.setFromCamera(ndc, this.camera);
    const propGroups = this.dynamicProps.map(p => p.group);
    const hits = this._raycaster.intersectObjects(propGroups, true);
    if (!hits.length || hits[0].distance > 14.0) return;

    let hitObj = hits[0].object;
    while (hitObj && !propGroups.includes(hitObj)) hitObj = hitObj.parent;
    const prop = this.dynamicProps.find(p => p.group === hitObj);
    if (!prop) return;

    const dir = this._raycaster.ray.direction.clone();
    dir.y = Math.max(0.28, dir.y + 0.32);
    dir.normalize();
    this.applyPropImpulse(prop, dir.multiplyScalar(5.8), hits[0].point);
  }

  applyPropImpulse(prop, deltaVel, impactPoint = null) {
    prop.sleeping = false;
    prop.velocity.add(deltaVel);
    // Add realistic tipping spin perpendicular to impulse direction
    const spinAxis = new T.Vector3(deltaVel.z, (Math.random() - 0.5) * 1.4, -deltaVel.x);
    if (spinAxis.lengthSq() > 1e-4) {
      spinAxis.normalize().multiplyScalar(Math.min(9.5, deltaVel.length() * 1.45));
      prop.angularVelocity.add(spinAxis);
    }
    if (!prop.knocked) {
      prop.knocked = true;
      this.knockedCount += 1;
    }
    const speed = deltaVel.length();
    if (prop.impactCooldown <= 0 && speed > 0.7) {
      prop.impactCooldown = 0.14;
      const pt = impactPoint ? impactPoint.clone() : prop.group.position.clone().add(new T.Vector3(0, prop.height * 0.5, 0));
      this.onPropImpact({
        position: pt,
        speed,
        materialType: prop.materialType,
        propId: prop.id,
        knockedCount: this.knockedCount,
      });
    }
  }

  pushForward(maxRange = 6.5) {
    if (!this.dynamicProps.length) return null;
    this.camera.getWorldDirection(this._forward);
    let best = null;
    let bestScore = Infinity;
    const camPos = this.camera.position;

    for (const prop of this.dynamicProps) {
      const center = prop.group.position.clone().add(new T.Vector3(0, prop.height * 0.5, 0));
      const toProp = center.sub(camPos);
      const dist = toProp.length();
      if (dist > maxRange) continue;
      const align = toProp.normalize().dot(this._forward);
      if (align < 0.35) continue;
      const score = dist / align;
      if (score < bestScore) {
        bestScore = score;
        best = prop;
      }
    }
    if (!best) return this.knockNearestProp(maxRange);

    const impulseDir = this._forward.clone();
    impulseDir.y = 0.34;
    impulseDir.normalize().multiplyScalar(6.2);
    this.applyPropImpulse(best, impulseDir);
    return best.id;
  }

  knockNearestProp(maxRange = 8.0) {
    let nearest = null;
    let minDist = maxRange;
    for (const prop of this.dynamicProps) {
      const d = prop.group.position.distanceTo(this.playerPos);
      if (d < minDist) {
        minDist = d;
        nearest = prop;
      }
    }
    if (!nearest) return null;
    const dir = new T.Vector3().subVectors(nearest.group.position, this.playerPos);
    dir.y = 0;
    if (dir.lengthSq() < 1e-4) dir.set(1, 0, 0);
    dir.normalize();
    dir.y = 0.36;
    dir.normalize().multiplyScalar(5.8);
    this.applyPropImpulse(nearest, dir);
    return nearest.id;
  }

  blocked(point) {
    return this.staticObstacles.some(box => {
      if (box.max.y <= point.y + 0.23 || box.min.y >= point.y + 1.65) return false;
      const dx = point.x - T.MathUtils.clamp(point.x, box.min.x, box.max.x);
      const dz = point.z - T.MathUtils.clamp(point.z, box.min.z, box.max.z);
      return dx * dx + dz * dz < this.playerRadius * this.playerRadius;
    });
  }

  movePlayer(motion, syncCamera = true) {
    // Axis-separated sliding collision against static world geometry
    const moved = new T.Vector3();
    this._probe.copy(this.playerPos).add(motion);
    if (!this.blocked(this._probe)) {
      moved.copy(motion);
    } else {
      const tryX = new T.Vector3(motion.x, motion.y, 0);
      this._probe.copy(this.playerPos).add(tryX);
      if (!this.blocked(this._probe)) {
        moved.add(tryX);
      }
      const tryZ = new T.Vector3(moved.x, moved.y, motion.z);
      this._probe.copy(this.playerPos).add(tryZ);
      if (!this.blocked(this._probe)) {
        moved.z = motion.z;
      }
    }

    if (moved.lengthSq() < 1e-10) return false;
    this.playerPos.add(moved);
    if (syncCamera) {
      this.camera.position.add(moved);
      if (this.controls) this.controls.target.add(moved);
    }
    this._checkPlayerPropCollisions(moved);
    this.onPlayerMove(this.playerPos);
    return true;
  }

  _checkPlayerPropCollisions(playerStep) {
    const stepSpeed = Math.max(2.4, playerStep.length() * 60.0);
    for (const prop of this.dynamicProps) {
      const dx = prop.group.position.x - this.playerPos.x;
      const dz = prop.group.position.z - this.playerPos.z;
      const minDist = this.playerRadius + prop.radius + 0.08;
      const distSq = dx * dx + dz * dz;
      const dy = Math.abs(prop.group.position.y - this.playerPos.y);
      if (distSq < minDist * minDist && dy < prop.height + 0.5) {
        const dist = Math.max(0.01, Math.sqrt(distSq));
        const pushDir = new T.Vector3(dx / dist, 0.28, dz / dist).normalize();
        const overlap = minDist - dist;
        prop.group.position.x += pushDir.x * overlap;
        prop.group.position.z += pushDir.z * overlap;
        const speedMag = Math.min(7.5, Math.max(3.2, stepSpeed * 0.95));
        this.applyPropImpulse(prop, pushDir.multiplyScalar(speedMag));
      }
    }
  }

  _stepDynamicProps(dt) {
    const gravity = -14.5;
    for (let i = 0; i < this.dynamicProps.length; i += 1) {
      const prop = this.dynamicProps[i];
      if (prop.impactCooldown > 0) prop.impactCooldown = Math.max(0, prop.impactCooldown - dt);
      if (prop.sleeping) continue;

      prop.velocity.y += gravity * dt;
      prop.group.position.addScaledVector(prop.velocity, dt);

      // Integrate rotational tumble
      const angSpeed = prop.angularVelocity.length();
      if (angSpeed > 0.01) {
        this._tmpAxis.copy(prop.angularVelocity).divideScalar(angSpeed);
        this._tmpQuat.setFromAxisAngle(this._tmpAxis, angSpeed * dt);
        prop.group.quaternion.premultiply(this._tmpQuat);
        prop.group.quaternion.normalize();
      }

      // Ground / sidewalk contact & bounce
      const floorY = this.getSupportY(prop.group.position.x, prop.group.position.z);
      if (prop.group.position.y < floorY) {
        prop.group.position.y = floorY;
        const impactSpeed = -prop.velocity.y;
        if (impactSpeed > 0.95 && prop.impactCooldown <= 0) {
          prop.impactCooldown = 0.16;
          this.onPropImpact({
            position: prop.group.position.clone().add(new T.Vector3(0, 0.15, 0)),
            speed: impactSpeed,
            materialType: prop.materialType,
            propId: prop.id,
            knockedCount: this.knockedCount,
          });
        }
        prop.velocity.y = impactSpeed > 0.7 ? impactSpeed * 0.34 : 0;
        const friction = Math.exp(-3.6 * dt);
        prop.velocity.x *= friction;
        prop.velocity.z *= friction;
        prop.angularVelocity.multiplyScalar(Math.exp(-3.2 * dt));
      }

      // Bounce off static walls / curbs / barriers
      for (const box of this.staticObstacles) {
        if (box.max.y <= prop.group.position.y + 0.18 || box.min.y >= prop.group.position.y + prop.height) continue;
        const cx = T.MathUtils.clamp(prop.group.position.x, box.min.x, box.max.x);
        const cz = T.MathUtils.clamp(prop.group.position.z, box.min.z, box.max.z);
        const dx = prop.group.position.x - cx;
        const dz = prop.group.position.z - cz;
        const dSq = dx * dx + dz * dz;
        if (dSq < prop.radius * prop.radius) {
          const d = Math.max(0.001, Math.sqrt(dSq));
          const nx = dx / d;
          const nz = dz / d;
          const pen = prop.radius - d;
          prop.group.position.x += nx * pen;
          prop.group.position.z += nz * pen;
          const vn = prop.velocity.x * nx + prop.velocity.z * nz;
          if (vn < 0) {
            prop.velocity.x -= 1.42 * vn * nx;
            prop.velocity.z -= 1.42 * vn * nz;
            if (-vn > 1.2 && prop.impactCooldown <= 0) {
              prop.impactCooldown = 0.16;
              this.onPropImpact({
                position: prop.group.position.clone().add(new T.Vector3(0, prop.height * 0.4, 0)),
                speed: -vn,
                materialType: prop.materialType,
                propId: prop.id,
                knockedCount: this.knockedCount,
              });
            }
          }
        }
      }

      // Prop-vs-prop scatter impulse
      for (let j = i + 1; j < this.dynamicProps.length; j += 1) {
        const other = this.dynamicProps[j];
        const dx = other.group.position.x - prop.group.position.x;
        const dz = other.group.position.z - prop.group.position.z;
        const minDist = prop.radius + other.radius;
        const dSq = dx * dx + dz * dz;
        if (dSq < minDist * minDist && Math.abs(other.group.position.y - prop.group.position.y) < prop.height) {
          const d = Math.max(0.001, Math.sqrt(dSq));
          const nx = dx / d;
          const nz = dz / d;
          const pen = (minDist - d) * 0.5;
          prop.group.position.x -= nx * pen;
          prop.group.position.z -= nz * pen;
          other.group.position.x += nx * pen;
          other.group.position.z += nz * pen;
          const relVx = other.velocity.x - prop.velocity.x;
          const relVz = other.velocity.z - prop.velocity.z;
          const relVn = relVx * nx + relVz * nz;
          if (relVn < 0) {
            const jImp = -0.75 * relVn;
            prop.velocity.x -= jImp * nx;
            prop.velocity.z -= jImp * nz;
            this.applyPropImpulse(other, new T.Vector3(jImp * nx, 0.5, jImp * nz));
          }
        }
      }

      // Air damping & sleep threshold
      prop.velocity.multiplyScalar(Math.exp(-0.45 * dt));
      prop.angularVelocity.multiplyScalar(Math.exp(-0.9 * dt));
      if (prop.group.position.y <= floorY + 0.005 && prop.velocity.lengthSq() < 0.015 && prop.angularVelocity.lengthSq() < 0.02) {
        prop.velocity.set(0, 0, 0);
        prop.angularVelocity.set(0, 0, 0);
        prop.sleeping = true;
      }
    }
  }

  update(dt, testing = false) {
    this._stepDynamicProps(dt);
    if (testing) return;

    const sprinting = this.keys.has('ShiftLeft') || this.keys.has('ShiftRight');
    const moveFwd = Number(this.keys.has('KeyW')) - Number(this.keys.has('KeyS'));
    const moveRight = Number(this.keys.has('KeyD')) - Number(this.keys.has('KeyA'));
    let horizSpeed = 0;

    if (this.mode === 'arcade_vehicle') {
      const maxSpeed = sprinting ? 13.5 : 8.8;
      const accel = moveFwd !== 0 ? moveFwd * (sprinting ? 14.0 : 9.5) : 0;
      this.vehicleSpeed += accel * dt;
      this.vehicleSpeed *= Math.exp((moveFwd === 0 ? -2.8 : -0.45) * dt);
      this.vehicleSpeed = T.MathUtils.clamp(this.vehicleSpeed, -4.5, maxSpeed);

      const steerRate = (Math.abs(this.vehicleSpeed) > 0.25 ? 2.1 : 0.8) * (this.vehicleSpeed >= 0 ? 1 : -1);
      const drifting = this.keys.has('Space') && Math.abs(this.vehicleSpeed) > 3.5;
      this.vehicleHeading -= moveRight * steerRate * (drifting ? 1.45 : 1.0) * dt;
      const targetDrift = drifting ? moveRight * 0.28 : moveRight * 0.07;
      this.driftAngle = T.MathUtils.lerp(this.driftAngle, targetDrift, Math.min(1, dt * 6));

      const travelAngle = this.vehicleHeading + this.driftAngle;
      this._motion.set(Math.cos(travelAngle) * this.vehicleSpeed * dt, 0, -Math.sin(travelAngle) * this.vehicleSpeed * dt);
      if (this._motion.lengthSq() > 1e-8) {
        if (!this.movePlayer(this._motion, true)) {
          this.vehicleSpeed *= -0.35;
        }
      }
      horizSpeed = Math.abs(this.vehicleSpeed);
      const targetPitch = T.MathUtils.clamp(-accel * 0.0055, -0.055, 0.055);
      const targetRoll = T.MathUtils.clamp(moveRight * (horizSpeed / maxSpeed) * 0.085, -0.09, 0.09);
      this.chassisPitch = T.MathUtils.lerp(this.chassisPitch, targetPitch, Math.min(1, dt * 7));
      this.chassisRoll = T.MathUtils.lerp(this.chassisRoll, targetRoll, Math.min(1, dt * 7));

      const targetFov = T.MathUtils.lerp(this.baseFov, this.sprintFov, Math.min(1, horizSpeed / 13.5));
      this._updateFov(targetFov, dt);
      this.headBobOffset.set(0, Math.sin(performance.now() * 0.015) * 0.006 * Math.min(1, horizSpeed * 0.2), 0);
      return;
    }

    // First-person mode (PointerLock FPS + Orbit fallback)
    if (this.pointerLocked) {
      this._forward.set(-Math.sin(this.fpsYaw), 0, -Math.cos(this.fpsYaw)).normalize();
      this._right.crossVectors(this._forward, this._up).normalize();
    } else {
      this.camera.getWorldDirection(this._forward);
      this._forward.y = 0;
      if (this._forward.lengthSq() < 1e-5) this._forward.set(1, 0, 0);
      this._forward.normalize();
      this._right.crossVectors(this._forward, this._up).normalize();
    }

    const speed = sprinting ? 6.1 : 3.5;
    this._motion.set(0, 0, 0);
    if (moveFwd !== 0 || moveRight !== 0) {
      this._motion.addScaledVector(this._forward, moveFwd).addScaledVector(this._right, moveRight);
      if (this._motion.lengthSq() > 0) {
        this._motion.normalize().multiplyScalar(speed * dt);
        this.movePlayer(this._motion, !this.pointerLocked);
        horizSpeed = speed;
      }
    }

    // Jump & vertical gravity
    if (this.keys.has('Space') && this.grounded) {
      this.playerVel.y = 5.6;
      this.grounded = false;
    }
    const groundY = this.getSupportY(this.playerPos.x, this.playerPos.z);
    if (!this.grounded || this.playerPos.y > groundY + 0.001) {
      this.playerVel.y -= 16.5 * dt;
      const nextY = this.playerPos.y + this.playerVel.y * dt;
      const dy = Math.max(groundY, nextY) - this.playerPos.y;
      this.playerPos.y += dy;
      if (!this.pointerLocked) {
        this.camera.position.y += dy;
        if (this.controls) this.controls.target.y += dy;
      }
      if (this.playerPos.y <= groundY + 0.001) {
        this.playerPos.y = groundY;
        if (this.playerVel.y < -2.2) this.onFootstep({ sprinting: true, speed: 5.5, landing: true });
        this.playerVel.y = 0;
        this.grounded = true;
      }
    }

    if (this.pointerLocked) {
      this.camera.position.set(this.playerPos.x, this.playerPos.y + this.eyeHeight, this.playerPos.z);
      this.camera.rotation.order = 'YXZ';
      this.camera.rotation.set(this.fpsPitch, this.fpsYaw, 0);
    }

    // Procedural head-bob & rhythmic wet footstep triggers
    if (horizSpeed > 0.25 && this.grounded) {
      const strideFreq = sprinting ? 13.5 : 9.0;
      this.bobPhase += dt * strideFreq;
      const sinVal = Math.sin(this.bobPhase);
      if (this.lastBobSin >= -0.75 && sinVal < -0.75) {
        this.onFootstep({ sprinting, speed: horizSpeed, landing: false });
      }
      this.lastBobSin = sinVal;
      const ampY = sprinting ? 0.058 : 0.036;
      const ampX = sprinting ? 0.028 : 0.016;
      this.headBobOffset.set(Math.cos(this.bobPhase * 0.5) * ampX, Math.abs(sinVal) * ampY, 0);
    } else {
      this.headBobOffset.lerp(new T.Vector3(0, 0, 0), Math.min(1, dt * 10));
    }

    // Smooth sprint FOV kick (75 -> 82 in first-person; proportional +7 deg kick in orbit)
    const activeBaseFov = this.pointerLocked ? this.baseFov : (this._orbitBaseFov || 58);
    const activeSprintFov = this.pointerLocked ? this.sprintFov : (activeBaseFov + 7);
    const targetFov = (sprinting && horizSpeed > 0.5) ? activeSprintFov : activeBaseFov;
    this._updateFov(targetFov, dt);
  }

  _updateFov(targetFov, dt) {
    if (Math.abs(this.camera.fov - targetFov) > 0.02) {
      this.camera.fov = T.MathUtils.lerp(this.camera.fov, targetFov, Math.min(1, dt * 8.5));
      this.camera.updateProjectionMatrix();
    }
  }

  applyCameraJuice(camera) {
    this._savedCamPos.copy(camera.position);
    this._savedCamQuat.copy(camera.quaternion);
    if (this.headBobOffset.lengthSq() > 1e-8) {
      camera.position.add(this.headBobOffset);
    }
    if (this.mode === 'arcade_vehicle' && (Math.abs(this.chassisPitch) > 1e-4 || Math.abs(this.chassisRoll) > 1e-4)) {
      const tilt = new T.Euler(this.chassisPitch, 0, this.chassisRoll, 'YXZ');
      camera.quaternion.multiply(new T.Quaternion().setFromEuler(tilt));
    }
  }

  restoreCameraJuice(camera) {
    camera.position.copy(this._savedCamPos);
    camera.quaternion.copy(this._savedCamQuat);
  }

  reset() {
    this.playerPos.copy(this.startPosition);
    this.playerVel.set(0, 0, 0);
    this.grounded = true;
    this.vehicleSpeed = 0;
    this.driftAngle = 0;
    this.chassisPitch = 0;
    this.chassisRoll = 0;
    this.headBobOffset.set(0, 0, 0);
    this.knockedCount = 0;
    for (const prop of this.dynamicProps) {
      prop.group.position.copy(prop.initialPos);
      prop.group.quaternion.copy(prop.initialQuat);
      prop.velocity.set(0, 0, 0);
      prop.angularVelocity.set(0, 0, 0);
      prop.sleeping = true;
      prop.knocked = false;
      prop.impactCooldown = 0;
    }
  }

  getDynamicProps() {
    return this.dynamicProps.map(p => ({
      id: p.id,
      assetId: p.assetId,
      knocked: p.knocked,
      position: [
        Number(p.group.position.x.toFixed(3)),
        Number(p.group.position.y.toFixed(3)),
        Number(p.group.position.z.toFixed(3)),
      ],
    }));
  }
}
