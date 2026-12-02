# Runtime window materials

Each exported window carrier has one UV square and two triangles. The window's left side is U=0 and its floor is V=0. The room coordinate system is X right, Y inward, and Z up. Read width, depth, height, and the camera position from `room_size` and `capture_fraction` in the bundle JSON. The flat material carried by GLB and FBX provides a frontal preview. Set up one of the runtime materials below to reproduce the two-angle Blender QA.

The horizontal and vertical atlases use these face layouts. The bottom face tile in the vertical layout, `-Y`, is rotated 180 degrees to keep the unfolded edges aligned.

```text
 . +Z  .  .       . +Z  .
-X +Y +X -Y      -X +Y +X
 . -Z  .  .       . -Z  .
                  . -Y  .
```

## Unreal Engine 5

1. Import `*_unreal.hdr` and confirm its asset type is **TextureCube**. Add a `TextureSampleParameterCube` named `RoomCube`. Keep the sampler linear. [Unreal texture import](https://dev.epicgames.com/documentation/unreal-engine/textures-in-unreal-engine)
2. In a window Material, add the engine function at `/Engine/Functions/Engine_MaterialFunctions01/Cubemaps/InteriorCubemap`. Set **Tiling** to `(1,1)` for a carrier with one UV square. Plug its **Result** into the cube sample's **UVs** input. **Result** is a direction. Start with **Randomize Rotation** disabled for rooms with a designated front wall. Compare the result with the bundle's `positive_y` face. Rotate or swizzle the lookup direction before the cube sample to match that face and keep the ceiling above the floor.
3. Multiply the sampled room color by a tint and by `lerp(0.72, 1.15, PerInstanceRandom)`. Use an Instanced Static Mesh or Hierarchical Instanced Static Mesh component so each window gets its own value. For plain Static Mesh Actors, provide the seed through Custom Primitive Data. Use the same seed to select different room material instances when adjoining windows need different furniture.
4. Use **Opaque**, **Default Lit**, **Metallic 0**, **Roughness 0.05**, and **Specular 0.53** for an approximate dielectric IOR of 1.52. Use a dark neutral base and set **Emissive Color** to the tinted room multiplied by `1 - Fresnel`. Set the Fresnel base reflect fraction to `0.043` and exponent to `5`. Use lit reflections from the exterior scene. For an Unlit material, blend an exterior environment sample into the emissive output with the same Fresnel instead. [Unreal Material inputs](https://dev.epicgames.com/documentation/unreal-engine/material-inputs-in-unreal-engine)

The engine function can give a cubic approximation. For a rectangular or off-center room, use the following **Custom** expression with output type **Float3** instead of the built-in lookup. Import `*_cubemap.png` as an sRGB 2D texture and connect a **TextureObjectParameter** as `RoomAtlas`. Disable atlas mipmaps or pad the face tiles offline to avoid coarse mip levels leaking across faces. Inputs are `UV` (TextureCoordinate 0), `CameraTS` (CameraVectorWS transformed from World to Tangent), `Dims` (depth/width, height/width), `Capture` (the three normalized values from the JSON), and `FaceRes` (512, 1024, or 2048). The example expects Unreal's imported V coordinate and tangent Y to increase downward. Flip both before connecting them if the carrier uses the opposite convention.

```hlsl
float3 ray = normalize(float3(clamp(-CameraTS.x, -0.998, 0.998), max(CameraTS.z, 0.05), clamp(CameraTS.y, -0.998, 0.998)));
ray.y = max(ray.y, 0.05);
float2 clampedUV = clamp(UV, 0.001, 0.999);
float3 start = float3(clampedUV.x - 0.5, 0, (0.5 - clampedUV.y) * Dims.y);
float tx = ((ray.x >= 0 ? 0.5 : -0.5) - start.x) /
    ((ray.x >= 0 ? 1 : -1) * max(abs(ray.x), 0.0001));
float tz = ((ray.z >= 0 ? 0.5 : -0.5) * Dims.y - start.z) /
    ((ray.z >= 0 ? 1 : -1) * max(abs(ray.z), 0.0001));
float3 d = start + ray * max(min(min(tx, tz), Dims.x / ray.y), 0.0001) -
    float3(Capture.x - 0.5, Capture.y * Dims.x, (Capture.z - 0.5) * Dims.y);
float3 a = abs(d);
float2 tile;
float2 q;
if (a.x > a.y && a.x > a.z) {
    tile = d.x > 0 ? float2(2, 1) : float2(0, 1);
    q = float2(d.x > 0 ? -d.y : d.y, d.z) / a.x;
} else if (a.y >= a.z) {
    tile = d.y > 0 ? float2(1, 1) : float2(3, 1);
    q = float2(d.y > 0 ? d.x : -d.x, d.z) / max(a.y, 0.0001);
} else {
    tile = d.z > 0 ? float2(1, 2) : float2(1, 0);
    q = float2(d.x, d.z > 0 ? -d.y : d.y) / a.z;
}
q = clamp(q, -1.0, 1.0);
float2 uv = (tile + 0.5 + q * (0.5 - 1.0 / FaceRes)) / float2(4, 3);
uv.y = 1 - uv.y;
return Texture2DSample(RoomAtlas, RoomAtlasSampler, uv).rgb;
```

## WebGL / Three.js

This material uses Three.js `WebGLRenderer`, an sRGB horizontal cross, and a plane facing local +Z with U right and V up. Keep ordinary window instances orthogonal, as is typical for facade placement. A deterministic seed controls interior brightness and tint. The example uses the first optional PNG prop card. Repeat the same intersection and blend in back-to-front order for multiple cards.

```js
import * as THREE from 'three';

export async function makeWindowMaterial(metadataURL, seed = 0.5) {
  const bundle = new URL(metadataURL, document.baseURI);
  const response = await fetch(bundle);
  if (!response.ok) throw new Error('Could not load room metadata (' + response.status + ')');
  const meta = await response.json();
  const loader = new THREE.TextureLoader();
  const atlas = await loader.loadAsync(new URL(meta.cubemap_path, bundle).href);
  atlas.colorSpace = THREE.SRGBColorSpace;
  atlas.generateMipmaps = false;
  atlas.minFilter = THREE.LinearFilter;
  const card = (meta.prop_cards || [])[0];
  const prop = card ? await loader.loadAsync(new URL(card.path, bundle).href)
    : new THREE.DataTexture(new Uint8Array([0, 0, 0, 0]), 1, 1);
  prop.colorSpace = THREE.SRGBColorSpace;
  prop.needsUpdate = true;
  const [width, depth, height] = meta.room_size;

  return new THREE.ShaderMaterial({
    uniforms: {
      roomAtlas: {value: atlas},
      dims: {value: new THREE.Vector2(depth / width, height / width)},
      capturePosition: {value: new THREE.Vector3(...meta.capture_fraction)},
      faceResolution: {value: meta.face_resolution},
      roomSeed: {value: seed},
      propImage: {value: prop},
      propEnabled: {value: Boolean(card)},
      propPosition: {value: new THREE.Vector3(...(card?.position || [0.5, 0.5, 0.5]))},
      propSize: {value: new THREE.Vector2(...(card?.size || [0.35, 0.47]))},
    },
    vertexShader: `
      varying vec2 windowUV;
      varying vec3 roomRay;
      varying vec3 eyeVector;
      varying vec3 windowNormal;
      void main() {
        mat4 windowMatrix = modelMatrix;
        #ifdef USE_INSTANCING
          windowMatrix = modelMatrix * instanceMatrix;
        #endif
        vec4 worldPosition = windowMatrix * vec4(position, 1.0);
        vec3 eye = cameraPosition - worldPosition.xyz;
        vec3 right = normalize(windowMatrix[0].xyz);
        vec3 up = normalize(windowMatrix[1].xyz);
        vec3 outward = normalize(cross(right, up));
        windowNormal = outward;
        eyeVector = eye;
        roomRay = vec3(-dot(eye, right), dot(eye, outward), -dot(eye, up));
        windowUV = uv;
        gl_Position = projectionMatrix * viewMatrix * worldPosition;
      }
    `,
    fragmentShader: `
      uniform sampler2D roomAtlas;
      uniform vec2 dims;
      uniform vec3 capturePosition;
      uniform float faceResolution;
      uniform float roomSeed;
      uniform sampler2D propImage;
      uniform bool propEnabled;
      uniform vec3 propPosition;
      uniform vec2 propSize;
      varying vec2 windowUV;
      varying vec3 roomRay;
      varying vec3 eyeVector;
      varying vec3 windowNormal;

      float slabExit(float origin, float dir, float halfExtent) {
        float s = dir >= 0.0 ? 1.0 : -1.0;
        return (s * halfExtent - origin) / (s * max(abs(dir), 0.0001));
      }

      vec2 faceUV(vec3 dir) {
        vec3 a = abs(dir);
        vec2 tile;
        vec2 q;
        if (a.x > a.y && a.x > a.z) {
          tile = vec2(dir.x > 0.0 ? 2.0 : 0.0, 1.0);
          q = vec2(dir.x > 0.0 ? -dir.y : dir.y, dir.z) / a.x;
        } else if (a.y >= a.z) {
          tile = vec2(dir.y > 0.0 ? 1.0 : 3.0, 1.0);
          q = vec2(dir.y > 0.0 ? dir.x : -dir.x, dir.z) / max(a.y, 0.0001);
        } else {
          tile = vec2(1.0, dir.z > 0.0 ? 2.0 : 0.0);
          q = vec2(dir.x, dir.z > 0.0 ? -dir.y : dir.y) / a.z;
        }
        q = clamp(q, vec2(-1.0), vec2(1.0));
        return (tile + vec2(0.5) + q * (0.5 - 1.0 / faceResolution)) / vec2(4.0, 3.0);
      }

      void main() {
        vec3 ray = normalize(roomRay);
        ray = normalize(vec3(clamp(ray.x, -0.998, 0.998), max(ray.y, 0.05), clamp(ray.z, -0.998, 0.998)));
        ray.y = max(ray.y, 0.05);
        vec2 clampedUV = clamp(windowUV, vec2(0.001), vec2(0.999));
        vec3 start = vec3(clampedUV.x - 0.5, 0.0, (clampedUV.y - 0.5) * dims.y);
        float t = max(min(min(slabExit(start.x, ray.x, 0.5), slabExit(start.z, ray.z, dims.y * 0.5)),
                          dims.x / ray.y), 0.0001);
        vec3 capturePoint = vec3(capturePosition.x - 0.5, capturePosition.y * dims.x,
                                 (capturePosition.z - 0.5) * dims.y);
        vec3 room = texture2D(roomAtlas, faceUV(start + ray * t - capturePoint)).rgb;
        if (propEnabled) {
          float cardDistance = propPosition.y * dims.x / ray.y;
          vec3 p = start + ray * cardDistance;
          vec2 uv = (p.xz - vec2(propPosition.x - 0.5, (propPosition.z - 0.5) * dims.y)) /
            (propSize * vec2(1.0, dims.y)) + 0.5;
          if (cardDistance < t && all(greaterThanEqual(uv, vec2(0.0))) && all(lessThanEqual(uv, vec2(1.0)))) {
            vec4 card = texture2D(propImage, uv);
            room = mix(room, card.rgb, card.a);
          }
        }
        float seed = clamp(roomSeed, 0.0, 1.0);
        room *= mix(0.72, 1.15, seed) * mix(vec3(0.82, 0.92, 1.0), vec3(1.0, 0.91, 0.72), seed);
        vec3 eye = normalize(eyeVector);
        vec3 normal = normalize(windowNormal);
        float fresnel = 0.043 + 0.957 * pow(1.0 - max(dot(eye, normal), 0.0), 5.0);
        vec3 reflected = reflect(-eye, normal);
        vec3 exterior = mix(vec3(0.060, 0.072, 0.084), vec3(0.35, 0.52, 0.73),
                            smoothstep(-0.28, 0.8, reflected.y));
        gl_FragColor = vec4(mix(room, exterior, fresnel), 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
  });
}

const windowMaterial = await makeWindowMaterial('./apartment/apartment.json', 0.48);
const windowMesh = new THREE.Mesh(new THREE.PlaneGeometry(1.42, 1.42 / 1.5), windowMaterial);
```

Add `windowMesh` to the facade with its positive local Z pointing outward. Use the bundle's `aspect_ratio` for the opening when the facade permits it. Reuse the atlas across windows and dispose it only after its last use. [Three.js ShaderMaterial](https://threejs.org/docs/pages/ShaderMaterial)
