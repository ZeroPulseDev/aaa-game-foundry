# Runtime Trim Sheet & ORM Engine Shaders

All baked trim sheets ship as three game-ready textures plus `trim_manifest.json`:

- `<preset>_albedo.png` — sRGB Base Color (baked with metallic zeroed so metal strips retain full reflectance tint).
- `<preset>_normal.png` — Linear / Non-Color OpenGL tangent-space Normal (`+X` right, `+Y` up, `+Z` outward).
- `<preset>_orm.png` — Linear / Non-Color packed ORM (`R = Ambient Occlusion`, `G = Roughness`, `B = Metallic`).

Every modular wall, cornice, sill, parapet, and louver mesh also carries a `Col` vertex-color attribute (`R = bottom-up ground dampness & grime near Z=0`, `G = procedural horizontal breakup / surface wear`, `B = ambient variation`).

---

## Unreal Engine 5 — Master Trim Material (`M_Master_ArchTrim_ORM`)

### 1. Texture Import Settings

| Texture | sRGB | Compression Settings | Sampler Type | Mip Gen |
| --- | --- | --- | --- | --- |
| `T_<preset>_Albedo` | **On** | `TC_Default` (DXT1/BC1) | Color | FromTextureGroup |
| `T_<preset>_Normal` | **Off** | `TC_Normalmap` (BC5) | Normal | FromTextureGroup |
| `T_<preset>_ORM` | **Off** | `TC_Masks` (BC1/BC7 Linear) | Masks | FromTextureGroup |

> [!IMPORTANT]
> Because `bake_trim_sheet.py` outputs OpenGL tangent-space normals (`+Y` up), enable **Flip Green Channel** (`bFlipGreenChannel = true`) on `T_<preset>_Normal` in Unreal Engine 5 so 45° top bevels catch overhead light instead of inverting into dark grooves.

### 2. Material Graph Wiring

Set Material Domain = **Surface**, Blend Mode = **Opaque**, Shading Model = **Default Lit**.

1. **Texture Samples (Parameters for Material Instances)**:
   - `TextureSampleParameter2D` `AlbedoMap` → `T_<preset>_Albedo` (UVs = `TexCoord[0]`)
   - `TextureSampleParameter2D` `NormalMap` → `T_<preset>_Normal` (UVs = `TexCoord[0]`)
   - `TextureSampleParameter2D` `ORMMap` → `T_<preset>_ORM` (UVs = `TexCoord[0]`)
2. **ORM Channel Split**:
   - `ORMMap.R` → **Ambient Occlusion**
   - `ORMMap.G` → Base Roughness (feeds grime/wear roughness lerp below)
   - `ORMMap.B` → **Metallic**
3. **Vertex-Color Ground Dampness & Horizontal Breakup (`VertexColor` node)**:
   - Create a `VertexColor` node (`Col` imported from FBX/glTF).
   - **Grime Mask (`VertexColor.R`)**:
     - Optional world-space breakup: multiply `VertexColor.R` by a `Noise` / `MacroVariation` texture sampled with `WorldPosition.XY * 0.0025` (remapped `0.65..1.25`, clamped `0..1`) and multiply by scalar parameter `GrimeStrength` (default `0.78`).
   - **Wear Mask (`VertexColor.G`)**:
     - Multiply `VertexColor.G` by scalar parameter `WearStrength` (default `0.35`).
   - **Base Color Blend**:
     - `Lerp(A = AlbedoMap.RGB, B = AlbedoMap.RGB * VectorParam(WearTint, (0.82, 0.80, 0.77)), Alpha = WearMask)` → `WearAlbedo`
     - `Lerp(A = WearAlbedo, B = WearAlbedo * VectorParam(GrimeTint, (0.24, 0.22, 0.19)), Alpha = GrimeMask)` → **Base Color**
   - **Roughness Override (Wet vs. Silty Splash Zone)**:
     - `Lerp(A = ORMMap.G, B = ScalarParam(WearRoughness, 0.88), Alpha = WearMask * 0.5)` → `WearRough`
     - `Lerp(A = WearRough, B = ScalarParam(GrimeRoughness, 0.28), Alpha = GrimeMask)` → **Roughness** (use `0.28` for rain-wet curb splash or `0.88` for dry urban soot).
4. **Normal Input**:
   - Connect `NormalMap.RGB` directly to **Normal** (or blend a world-space micro-detail normal using `BlendAngleCorrectedNormals` with strength `0.25`).

### 3. Headless UE5 Python Setup Snippet

```python
import unreal


def configure_trim_textures(albedo_path, normal_path, orm_path):
    albedo = unreal.EditorAssetLibrary.load_asset(albedo_path)
    normal = unreal.EditorAssetLibrary.load_asset(normal_path)
    orm = unreal.EditorAssetLibrary.load_asset(orm_path)

    albedo.set_editor_property("srgb", True)
    albedo.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)

    normal.set_editor_property("srgb", False)
    normal.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
    normal.set_editor_property("flip_green_channel", True)

    orm.set_editor_property("srgb", False)
    orm.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)

    for tex in (albedo, normal, orm):
        tex.post_edit_change()
        unreal.EditorAssetLibrary.save_loaded_asset(tex)


def build_master_trim_material(package_path, name, albedo_path, normal_path, orm_path):
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    factory = unreal.MaterialFactoryNew()
    mat = asset_tools.create_asset(name, package_path, unreal.Material, factory)
    mel = unreal.MaterialEditingLibrary

    albedo_tex = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, -300)
    albedo_tex.set_editor_property("parameter_name", "AlbedoMap")
    albedo_tex.texture = unreal.EditorAssetLibrary.load_asset(albedo_path)

    normal_tex = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 320)
    normal_tex.set_editor_property("parameter_name", "NormalMap")
    normal_tex.texture = unreal.EditorAssetLibrary.load_asset(normal_path)
    normal_tex.sampler_type = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL

    orm_tex = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 20)
    orm_tex.set_editor_property("parameter_name", "ORMMap")
    orm_tex.texture = unreal.EditorAssetLibrary.load_asset(orm_path)
    orm_tex.sampler_type = unreal.MaterialSamplerType.SAMPLERTYPE_MASKS

    vcol = mel.create_material_expression(mat, unreal.MaterialExpressionVertexColor, -700, -560)
    grime_strength = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, -700)
    grime_strength.set_editor_property("parameter_name", "GrimeStrength")
    grime_strength.set_editor_property("default_value", 0.78)

    grime_mask = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -460, -580)
    mel.connect_material_expressions(vcol, "R", grime_mask, "A")
    mel.connect_material_expressions(grime_strength, "", grime_mask, "B")

    grime_tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -460, -400)
    grime_tint.set_editor_property("parameter_name", "GrimeTint")
    grime_tint.set_editor_property("default_value", unreal.LinearColor(0.24, 0.22, 0.19, 1.0))

    grime_albedo = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -260, -340)
    mel.connect_material_expressions(albedo_tex, "RGB", grime_albedo, "A")
    mel.connect_material_expressions(grime_tint, "RGB", grime_albedo, "B")

    albedo_lerp = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, -80, -280)
    mel.connect_material_expressions(albedo_tex, "RGB", albedo_lerp, "A")
    mel.connect_material_expressions(grime_albedo, "", albedo_lerp, "B")
    mel.connect_material_expressions(grime_mask, "", albedo_lerp, "Alpha")

    grime_rough = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -460, -140)
    grime_rough.set_editor_property("parameter_name", "GrimeRoughness")
    grime_rough.set_editor_property("default_value", 0.32)

    rough_lerp = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, -80, -40)
    mel.connect_material_expressions(orm_tex, "G", rough_lerp, "A")
    mel.connect_material_expressions(grime_rough, "", rough_lerp, "B")
    mel.connect_material_expressions(grime_mask, "", rough_lerp, "Alpha")

    mel.connect_material_property(albedo_lerp, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(orm_tex, "B", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(rough_lerp, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(orm_tex, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    mel.connect_material_property(normal_tex, "RGB", unreal.MaterialProperty.MP_NORMAL)

    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat
```

---

## Three.js / WebGL — Single-Draw-Call Shared ORM Material

Three.js `MeshStandardMaterial` natively reads `aoMap` from the **Red** channel, `roughnessMap` from the **Green** channel, and `metalnessMap` from the **Blue** channel—matching our `_orm.png` layout with zero channel swizzling. Because every modular building shares this single `THREE.MeshStandardMaterial` instance (and `glTF` / `BufferGeometryUtils.mergeGeometries` can batch static meshes together), an entire city block renders in **1 material draw call**.

> [!TIP]
> Ensure each geometry using `aoMap` has `uv1` (or `aoMapChannel = 0` in Three.js r151+ via `ormTex.channel = 0`) so `aoMap` samples the primary `uv` trim coordinates.

> [!NOTE]
> Exported `.glb` buildings pack the `Col` blend mask (`R = ground dampness/grime`, `G = wear breakup`) into `COLOR_0`. Standard glTF viewers multiply `albedo * COLOR_0` by default; always call `applySharedTrimMaterial()` after loading so the `onBeforeCompile` hook interprets `COLOR_0` as mask channels instead of RGB vertex tint.

```js
import * as THREE from 'three';

/**
 * Create a single shared MeshStandardMaterial from a baked trim_manifest.json.
 * Reuses one GPU ORM texture across aoMap (R), roughnessMap (G), and metalnessMap (B),
 * and blends vertex-color ground dampness (vColor.r) & horizontal breakup wear (vColor.g)
 * via onBeforeCompile so the entire city block shares 1 material draw call.
 */
export async function createTrimSheetMaterial(manifestUrl, options = {}) {
  const {
    grimeColor = new THREE.Color(0x201d19),
    grimeStrength = 0.78,
    grimeRoughness = 0.28, // Wet street splash (use 0.88 for dry soot)
    wearColor = new THREE.Color(0xc9c2b8),
    wearStrength = 0.32,
    aoIntensity = 1.0,
    normalScale = 1.0,
    anisotropy = 8,
  } = options;

  const base = new URL(manifestUrl, document.baseURI);
  const res = await fetch(base);
  if (!res.ok) throw new Error(`Failed to load trim manifest (${res.status})`);
  const manifest = await res.json();

  const loader = new THREE.TextureLoader();
  const [albedoTex, normalTex, ormTex] = await Promise.all([
    loader.loadAsync(new URL(manifest.textures.albedo, base).href),
    loader.loadAsync(new URL(manifest.textures.normal, base).href),
    loader.loadAsync(new URL(manifest.textures.orm, base).href),
  ]);

  albedoTex.colorSpace = THREE.SRGBColorSpace;
  normalTex.colorSpace = THREE.NoColorSpace;
  ormTex.colorSpace = THREE.NoColorSpace;

  for (const tex of [albedoTex, normalTex, ormTex]) {
    tex.wrapS = THREE.RepeatWrapping; // Seamless horizontal U tiling
    tex.wrapT = THREE.ClampToEdgeWrapping; // Prevent strip wrap bleed
    tex.flipY = false; // Standard glTF UV convention (set true for raw procedural geometries)
    tex.anisotropy = anisotropy;
    tex.channel = 0; // Share UV0 across albedo, normal, and packed ORM (ao/rough/metal)
    tex.needsUpdate = true;
  }

  const material = new THREE.MeshStandardMaterial({
    name: `TrimORM_${manifest.preset}`,
    map: albedoTex,
    normalMap: normalTex,
    normalScale: new THREE.Vector2(normalScale, normalScale),
    aoMap: ormTex,         // Reads R channel
    aoMapIntensity: aoIntensity,
    roughnessMap: ormTex,  // Reads G channel
    roughness: 1.0,        // Multiplier = 1.0 so G channel is authoritative
    metalnessMap: ormTex,  // Reads B channel
    metalness: 1.0,        // Multiplier = 1.0 so B channel is authoritative
    // Keep stock vertexColors=false because Col encodes mask channels (R=grime, G=wear),
    // not multiplicative RGB albedo; our onBeforeCompile hook reads COLOR_0 directly.
    vertexColors: false,
  });

  material.userData.trimUniforms = {
    uGrimeColor: { value: grimeColor },
    uGrimeStrength: { value: grimeStrength },
    uGrimeRoughness: { value: grimeRoughness },
    uWearColor: { value: wearColor },
    uWearStrength: { value: wearStrength },
  };

  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, material.userData.trimUniforms);

    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
        attribute vec4 color;
        varying vec3 vTrimMask;`
      )
      .replace(
        '#include <color_vertex>',
        `#include <color_vertex>
        vTrimMask = color.rgb;`
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform vec3 uGrimeColor;
        uniform float uGrimeStrength;
        uniform float uGrimeRoughness;
        uniform vec3 uWearColor;
        uniform float uWearStrength;
        varying vec3 vTrimMask;`
      )
      .replace(
        '#include <map_fragment>',
        `#include <map_fragment>
        float trimWear = clamp(vTrimMask.g * uWearStrength, 0.0, 1.0);
        float trimGrime = clamp(vTrimMask.r * uGrimeStrength, 0.0, 1.0);
        diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * uWearColor, trimWear);
        diffuseColor.rgb = mix(diffuseColor.rgb, uGrimeColor, trimGrime);`
      )
      .replace(
        '#include <roughnessmap_fragment>',
        `#include <roughnessmap_fragment>
        float grimeRoughMask = clamp(vTrimMask.r * uGrimeStrength, 0.0, 1.0);
        roughnessFactor = mix(roughnessFactor, uGrimeRoughness, grimeRoughMask);`
      );
  };

  material.customProgramCacheKey = () => `trim_orm_vblend_${manifest.preset}`;
  return { material, manifest, textures: { albedoTex, normalTex, ormTex } };
}

/**
 * Bind a single shared trim material to every trim-mapped mesh in a loaded GLTF scene
 * and ensure uv1 exists for Three.js builds prior to r151.
 */
export function applySharedTrimMaterial(root, sharedTrimMaterial) {
  root.traverse((node) => {
    if (!node.isMesh || !node.material) return;
    if (node.material.name && node.material.name.startsWith('TrimSheet_')) {
      const geom = node.geometry;
      if (geom.attributes.uv && !geom.attributes.uv1) {
        geom.setAttribute('uv1', geom.attributes.uv);
      }
      if (!geom.attributes.color) {
        const count = geom.attributes.position.count;
        const fallback = new Float32Array(count * 4);
        for (let i = 0; i < count; i++) fallback[i * 4 + 3] = 1.0;
        geom.setAttribute('color', new THREE.BufferAttribute(fallback, 4));
      }
      node.material = sharedTrimMaterial;
    }
  });
}
```
