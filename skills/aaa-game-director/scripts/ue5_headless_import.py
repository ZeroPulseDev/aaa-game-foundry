"""Assemble a UE5 editor map, validate its collision route and capture a viewport PNG."""

import json
import math
import os
from pathlib import Path
import runpy
import shutil
import time

import unreal

MANIFEST_TOOLS = runpy.run_path(str(Path(__file__).resolve().with_name("validate_manifest.py")))


TAG = unreal.Name("AAA_Game_Foundry")
CHANNELS = {
    "base_color": "MP_BASE_COLOR", "roughness": "MP_ROUGHNESS",
    "metallic": "MP_METALLIC", "normal": "MP_NORMAL", "emission": "MP_EMISSIVE_COLOR",
}


def vec(point):
    x, y, z = point
    return unreal.Vector(100 * x, -100 * y, 100 * z)


def rotation(degrees):
    x, y, z = degrees
    return unreal.Rotator(roll=x, pitch=-y, yaw=-z)


def linear_color(value):
    channels = [int(value[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    return unreal.LinearColor(*(
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ), 1)


def sources(manifest, root):
    result = {}
    for asset in manifest["assets"]:
        name = asset["id"]
        folder = root / "exports" / name
        fbx = folder / f"{name}.fbx"
        with fbx.open("rb") as stream:
            if not stream.read(23).startswith(b"Kaydara FBX Binary"):
                raise ValueError(f"expected a binary factory FBX: {fbx}")
        atlas = folder / f"{name}_pbr"
        index = MANIFEST_TOOLS["read_json"](atlas / "materials.json")
        if not {"base_color", "roughness", "metallic"}.issubset(index):
            raise ValueError(f"missing required PBR maps in {atlas}")
        textures = {}
        for channel, filename in index.items():
            if channel not in CHANNELS or filename != f"{channel}.png":
                raise ValueError(f"invalid atlas channel {channel!r} in {atlas}")
            texture = atlas / filename
            with texture.open("rb") as stream:
                if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise ValueError(f"expected a PNG atlas channel: {texture}")
            textures[channel] = texture
        result[name] = (fbx, textures)
    return result


def import_asset(filename, destination, name, asset_class, options=None):
    task = unreal.AssetImportTask()
    for key, value in {
        "filename": str(filename), "destination_path": destination, "destination_name": name,
        "automated": True, "replace_existing": True, "replace_existing_settings": True, "save": False,
    }.items():
        task.set_editor_property(key, value)
    if options is not None:
        task.set_editor_property("options", options)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    matches = [obj for obj in task.get_objects() if isinstance(obj, asset_class)]
    if len(matches) != 1:
        raise RuntimeError(f"expected one {asset_class.__name__} from {filename}, got {len(matches)}")
    return matches[0]


def import_mesh(filename, destination, name):
    options = unreal.FbxImportUI()
    for key, value in {
        "automated_import_should_detect_type": False, "mesh_type_to_import": unreal.FBXImportType.FBXIT_STATIC_MESH,
        "import_as_skeletal": False, "import_mesh": True, "import_materials": False,
        "import_textures": False, "import_animations": False,
    }.items():
        options.set_editor_property(key, value)
    mesh_options = options.get_editor_property("static_mesh_import_data")
    for key, value in {
        "auto_generate_collision": False, "one_convex_hull_per_ucx": True, "combine_meshes": False,
        "import_mesh_lods": True, "convert_scene": True, "convert_scene_unit": True,
        "force_front_x_axis": False, "generate_lightmap_u_vs": False,
    }.items():
        mesh_options.set_editor_property(key, value)
    return import_asset(filename, destination, name, unreal.StaticMesh, options)


def saved(asset):
    editor_assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    if not editor_assets.save_loaded_asset(asset, False):
        raise RuntimeError(f"failed to save {asset.get_path_name()}")


def get_or_create(folder, name, asset_class, factory_class):
    assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    path = f"{folder}/{name}"
    asset = assets.load_asset(path) if assets.does_asset_exist(path) else None
    if asset is None:
        asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, asset_class, factory_class())
    if not isinstance(asset, asset_class):
        raise RuntimeError(f"expected {asset_class.__name__} at {path}")
    return asset


def asset_material(textures, root, name):
    imported = {}
    for channel, path in sorted(textures.items()):
        asset = import_asset(path, f"{root}/Textures/{name}", f"T_{name}_{channel}", unreal.Texture2D)
        srgb = channel in ("base_color", "emission")
        asset.set_editor_property("srgb", srgb)
        if channel == "normal":
            asset.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            asset.set_editor_property("flip_green_channel", True)
        elif not srgb:
            asset.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        saved(asset)
        imported[channel] = asset

    library = unreal.MaterialEditingLibrary
    folder = f"{root}/Materials/{name}"
    source = get_or_create(folder, f"M_{name}", unreal.Material, unreal.MaterialFactoryNew)
    library.delete_all_material_expressions(source)
    is_road = any(tok in name.lower() for tok in ("road", "street_deck", "asphalt", "ground"))
    is_emissive_sign = any(tok in name.lower() for tok in ("connector", "neon", "sign"))
    for index, (channel, texture) in enumerate(imported.items()):
        param = library.create_material_expression(source, unreal.MaterialExpressionTextureSampleParameter2D,
                                                   -460, 180 * index)
        param.set_editor_property("parameter_name", channel)
        param.set_editor_property("texture", texture)
        sampler = "SAMPLERTYPE_COLOR" if channel in ("base_color", "emission") else (
            "SAMPLERTYPE_NORMAL" if channel == "normal" else "SAMPLERTYPE_MASKS"
        )
        param.set_editor_property("sampler_type", getattr(unreal.MaterialSamplerType, sampler))
        pin = "R" if channel in ("roughness", "metallic") else "RGB"
        if channel == "roughness" and is_road:
            # Expose wet puddle roughness scale parameter on street/road material instances
            wet_scale = library.create_material_expression(source, unreal.MaterialExpressionScalarParameter, -460, 180 * index + 95)
            wet_scale.set_editor_property("parameter_name", "WetnessRoughnessScale")
            wet_scale.set_editor_property("default_value", 0.72)
            mul = library.create_material_expression(source, unreal.MaterialExpressionMultiply, -210, 180 * index)
            library.connect_material_expressions(param, "R", mul, "A")
            library.connect_material_expressions(wet_scale, "", mul, "B")
            if not library.connect_material_property(mul, "", unreal.MaterialProperty.MP_ROUGHNESS):
                raise RuntimeError("cannot connect wet road roughness channel")
        elif channel == "emission" and is_emissive_sign:
            boost = library.create_material_expression(source, unreal.MaterialExpressionScalarParameter, -460, 180 * index + 95)
            boost.set_editor_property("parameter_name", "EmissiveBoost")
            boost.set_editor_property("default_value", 6.0)
            mul = library.create_material_expression(source, unreal.MaterialExpressionMultiply, -210, 180 * index)
            library.connect_material_expressions(param, "RGB", mul, "A")
            library.connect_material_expressions(boost, "", mul, "B")
            if not library.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR):
                raise RuntimeError("cannot connect boosted emission channel")
        else:
            if not library.connect_material_property(param, pin, getattr(unreal.MaterialProperty, CHANNELS[channel])):
                raise RuntimeError(f"cannot connect material channel {channel}")
    if is_road:
        spec = library.create_material_expression(source, unreal.MaterialExpressionScalarParameter, -260, -120)
        spec.set_editor_property("parameter_name", "WetSpecular")
        spec.set_editor_property("default_value", 0.78)
        library.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    library.recompile_material(source)
    saved(source)
    instance = get_or_create(folder, f"MI_{name}", unreal.MaterialInstanceConstant,
                             unreal.MaterialInstanceConstantFactoryNew)
    library.set_material_instance_parent(instance, source)
    if is_road:
        library.set_material_instance_scalar_parameter_value(instance, "WetnessRoughnessScale", 0.68)
        library.set_material_instance_scalar_parameter_value(instance, "WetSpecular", 0.80)
    elif is_emissive_sign and "emission" in imported:
        library.set_material_instance_scalar_parameter_value(instance, "EmissiveBoost", 6.5)
    library.update_material_instance(instance)
    saved(instance)
    return instance


def spawn(actors, actor_class, label, point=None, orientation=None):
    actor = actors.spawn_actor_from_class(actor_class, point or unreal.Vector(), orientation or unreal.Rotator())
    if actor is None:
        raise RuntimeError(f"could not spawn {label}")
    actor.set_actor_label(label)
    actor.set_editor_property("tags", [TAG])
    return actor


def set_properties(obj, properties):
    for key, value in properties.items():
        obj.set_editor_property(key, value)


def set_properties_safe(obj, properties):
    for key, value in properties.items():
        try:
            obj.set_editor_property(key, value)
        except Exception:
            pass


def configure_studio(actors, direction):
    lighting = direction["lighting"]
    is_dusk = lighting["elevation_deg"] <= 20
    spawn(actors, unreal.SkyAtmosphere, "Foundry Sky Atmosphere")
    sun = spawn(actors, unreal.DirectionalLight, "Foundry Sun",
                orientation=unreal.Rotator(pitch=-lighting["elevation_deg"], yaw=180 - lighting["azimuth_deg"]))
    component = sun.get_component_by_class(unreal.DirectionalLightComponent)
    component.set_mobility(unreal.ComponentMobility.MOVABLE)
    sun_col = unreal.LinearColor(0.55, 0.74, 1.0, 1.0) if is_dusk else linear_color(lighting["sun_color"])
    component.set_light_color(sun_col, False)
    sun_lux = (750.0 * lighting["sun_intensity"]) if is_dusk else (18000.0 * lighting["sun_intensity"])
    set_properties(component, {"intensity": sun_lux, "atmosphere_sun_light": True})
    fill = spawn(actors, unreal.DirectionalLight, "Foundry Fill",
                 orientation=unreal.Rotator(pitch=-34, yaw=-37))
    fill_component = fill.get_component_by_class(unreal.DirectionalLightComponent)
    fill_component.set_mobility(unreal.ComponentMobility.MOVABLE)
    fill_component.set_light_color(linear_color("#8EB8FF" if is_dusk else "#C9DEFF"), False)
    fill_lux = (240.0 * lighting["ambient_intensity"]) if is_dusk else (4800.0 * lighting["ambient_intensity"])
    set_properties(fill_component, {"intensity": fill_lux, "cast_shadows": False, "atmosphere_sun_light": False})
    sky = spawn(actors, unreal.SkyLight, "Foundry Sky Light").get_component_by_class(unreal.SkyLightComponent)
    sky.set_mobility(unreal.ComponentMobility.MOVABLE)
    set_properties(sky, {"intensity": max(1.1, lighting["ambient_intensity"] * (1.8 if is_dusk else 1.0)),
                         "real_time_capture": True})
    haze = spawn(actors, unreal.ExponentialHeightFog, "Foundry Height Fog")
    fog = haze.get_component_by_class(unreal.ExponentialHeightFogComponent)
    set_properties(fog, {"fog_density": direction["fog"]["density"],
                         "fog_inscattering_luminance": linear_color(direction["fog"]["color"])})
    # v4 Volumetric Fog for physical streetlamp light shafts and horizon skyline depth
    set_properties_safe(fog, {
        "volumetric_fog": True,
        "volumetric_fog_scattering_distribution": 0.55,
        "volumetric_fog_albedo": unreal.Color(175, 200, 235, 255),
        "volumetric_fog_extinction_scale": 1.15,
        "volumetric_fog_distance": 7500.0,
    })
    volume = spawn(actors, unreal.PostProcessVolume, "Foundry Post Process")
    volume.set_editor_property("unbound", True)
    settings = volume.get_editor_property("settings")
    set_properties(settings, {
        "override_dynamic_global_illumination_method": True,
        "dynamic_global_illumination_method": unreal.DynamicGlobalIlluminationMethod.LUMEN,
        "override_reflection_method": True, "reflection_method": unreal.ReflectionMethod.LUMEN,
        "override_auto_exposure_method": True,
        "auto_exposure_method": (unreal.AutoExposureMethod.AEM_HISTOGRAM if is_dusk
                                 else unreal.AutoExposureMethod.AEM_MANUAL),
        "override_auto_exposure_apply_physical_camera_exposure": not is_dusk,
        "auto_exposure_apply_physical_camera_exposure": not is_dusk,
        "override_camera_iso": True, "camera_iso": 400,
        "override_camera_shutter_speed": True, "camera_shutter_speed": 125,
        "override_depth_of_field_fstop": True, "depth_of_field_fstop": 9,
        "override_auto_exposure_bias": True, "auto_exposure_bias": direction["exposure"] - (0.35 if is_dusk else 0.0),
    })
    # v4 Bloom + subtle dusk/night color grading & vignette
    set_properties_safe(settings, {
        "override_bloom_intensity": True, "bloom_intensity": 0.45,
        "override_bloom_threshold": True, "bloom_threshold": 0.85,
        "override_color_saturation": True, "color_saturation": unreal.Vector4(1.06, 1.06, 1.09, 1.0),
        "override_color_contrast": True, "color_contrast": unreal.Vector4(1.05, 1.05, 1.07, 1.0),
        "override_vignette_intensity": True, "vignette_intensity": 0.35,
    })
    volume.set_editor_property("settings", settings)


def spawn_street_atmosphere_lights(actors, manifest):
    """Spawn volumetric downward SpotLights under streetlamps and colored bounce lights under neon connectors."""
    asset_map = {a["id"]: a for a in manifest["assets"]}
    for idx, placement in enumerate(manifest["placements"]):
        aid = placement["asset_id"]
        asset = asset_map.get(aid)
        if not asset:
            continue
        px, py, pz = placement["position"]
        sz = placement["scale"][2]
        if any(tok in aid.lower() for tok in ("lamp", "streetlight")):
            lamp_h = asset["dimensions_m"][2] * sz
            inward = -28.0 if py > 0 else 28.0
            spot = spawn(
                actors, unreal.SpotLight, f"Foundry Streetlamp Spot {idx:02d}",
                unreal.Vector(100.0 * px, -100.0 * py + inward, 100.0 * (pz + lamp_h * 0.86)),
                unreal.Rotator(roll=0.0, pitch=-88.0, yaw=0.0),
            )
            comp = spot.get_component_by_class(unreal.SpotLightComponent)
            comp.set_mobility(unreal.ComponentMobility.MOVABLE)
            comp.set_light_color(unreal.LinearColor(1.0, 0.72, 0.38, 1.0), False)
            set_properties_safe(comp, {
                "intensity_units": unreal.LightUnits.LUMENS,
                "intensity": 9500.0,
                "inner_cone_angle": 24.0,
                "outer_cone_angle": 56.0,
                "attenuation_radius": 1350.0,
                "source_radius": 16.0,
                "volumetric_scattering_intensity": 3.5,
            })
        elif any(tok in aid.lower() for tok in ("connector", "neon", "sign")):
            # Subtle colored specular bounce lights so neon wall signs reflect in wet asphalt puddles
            for n_idx, (pos_m, col_rgb) in enumerate((
                ((-2.5, 2.5, 4.5), (1.0, 0.16, 0.44)),
                ((-2.8, -2.4, 3.9), (0.12, 0.90, 1.0)),
                ((2.8, 2.5, 4.2), (1.0, 0.68, 0.18)),
            )):
                pt = spawn(actors, unreal.PointLight, f"Foundry Neon Bounce {idx}_{n_idx}", vec(pos_m))
                comp = pt.get_component_by_class(unreal.PointLightComponent)
                comp.set_mobility(unreal.ComponentMobility.MOVABLE)
                comp.set_light_color(unreal.LinearColor(*col_rgb, 1.0), False)
                set_properties_safe(comp, {
                    "intensity_units": unreal.LightUnits.LUMENS,
                    "intensity": 3200.0,
                    "attenuation_radius": 1000.0,
                    "source_radius": 24.0,
                    "volumetric_scattering_intensity": 1.8,
                })


VFX_NIAGARA_SYSTEMS = {
    "steam_vent": "/Game/VFX/NS_Foundry_SteamVent",
    "electric_sparks": "/Game/VFX/NS_Foundry_ElectricSparks",
    "puddle_ripples": "/Game/VFX/NS_Foundry_PuddleRipples",
    "ambient_dust_mist": "/Game/VFX/NS_Foundry_AmbientMist",
}
CAMERA_SHAKE_PRESET_PATH = "/Game/VFX/BP_FoundryImpactShake"


def spawn_vfx_emitters(actors, manifest, root):
    """Spawn UE5.8 Niagara actors (or tagged VFX anchors + neon flicker drivers) from vfx_emitters[]."""
    emitters = manifest.get("vfx_emitters") or []
    if not emitters:
        return {"count": 0, "types": [], "camera_shake_preset": CAMERA_SHAKE_PRESET_PATH}

    editor_assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    niagara_actor_cls = getattr(unreal, "NiagaraActor", None)
    niagara_comp_cls = getattr(unreal, "NiagaraComponent", None)

    spawned_records = []
    seen_types = []
    for idx, emitter in enumerate(emitters):
        vfx_type = emitter["type"]
        if vfx_type not in VFX_NIAGARA_SYSTEMS:
            continue
        if vfx_type not in seen_types:
            if len(seen_types) >= 4:
                continue
            seen_types.append(vfx_type)

        system_path = VFX_NIAGARA_SYSTEMS[vfx_type]
        world_pos = vec(emitter["position"])
        color_hex = emitter["color"]
        intensity = float(emitter["intensity"])
        radius_cm = float(emitter["radius"]) * 100.0
        label = f"Foundry VFX {vfx_type} {idx:02d}"

        niagara_asset = None
        if editor_assets.does_asset_exist(system_path):
            niagara_asset = editor_assets.load_asset(system_path)

        actor_class = niagara_actor_cls if (niagara_actor_cls is not None and niagara_asset is not None) else unreal.TargetPoint
        actor = spawn(actors, actor_class, label, world_pos)
        tags = [
            TAG,
            unreal.Name("AAA_VFX_Foundry"),
            unreal.Name(f"VFX_Type:{vfx_type}"),
            unreal.Name(f"VFX_System:{system_path}"),
            unreal.Name(f"VFX_Color:{color_hex}"),
            unreal.Name(f"VFX_Intensity:{intensity:.2f}"),
            unreal.Name(f"VFX_RadiusCm:{radius_cm:.1f}"),
            unreal.Name(f"VFX_CameraShake:{CAMERA_SHAKE_PRESET_PATH}"),
        ]
        actor.set_editor_property("tags", tags)

        bound_niagara = False
        if niagara_asset is not None and niagara_comp_cls is not None:
            comp = actor.get_component_by_class(niagara_comp_cls)
            if comp is not None:
                comp.set_asset(niagara_asset)
                try:
                    comp.set_niagara_variable_linear_color("User.TintColor", linear_color(color_hex))
                    comp.set_niagara_variable_float("User.Intensity", intensity)
                    comp.set_niagara_variable_float("User.EmitterRadius", radius_cm)
                except Exception:
                    pass
                bound_niagara = True

        # Attach synchronized emissive-flicker PointLight tag on sparking neon brackets
        if vfx_type == "electric_sparks":
            flicker = spawn(actors, unreal.PointLight, f"Foundry Spark Flicker {idx:02d}", world_pos)
            flicker.set_editor_property("tags", [
                TAG,
                unreal.Name("AAA_VFX_Foundry"),
                unreal.Name("VFX_NeonFlickerDriver"),
                unreal.Name(f"VFX_FlickerPeriod:{2.6 + idx * 0.65:.2f}"),
            ])
            fcomp = flicker.get_component_by_class(unreal.PointLightComponent)
            fcomp.set_mobility(unreal.ComponentMobility.MOVABLE)
            fcomp.set_light_color(linear_color(color_hex), False)
            set_properties_safe(fcomp, {
                "intensity_units": unreal.LightUnits.LUMENS,
                "intensity": 2400.0 * intensity,
                "attenuation_radius": max(450.0, radius_cm * 12.0),
                "source_radius": 8.0,
                "volumetric_scattering_intensity": 2.2,
            })

        spawned_records.append({
            "type": vfx_type,
            "label": label,
            "system": system_path,
            "bound_niagara": bound_niagara,
            "position_m": emitter["position"],
            "color": color_hex,
            "intensity": intensity,
            "radius_m": emitter["radius"],
        })

    return {
        "count": len(spawned_records),
        "types": seen_types,
        "camera_shake_preset": CAMERA_SHAKE_PRESET_PATH,
        "emitters": spawned_records,
    }


DYNAMIC_PROP_TOKENS = ("barrel", "crate", "trash", "cone")
STATIC_PROP_EXCLUDES = ("utility_box", "barrier", "fence", "lamp", "streetlight", "road", "sidewalk", "skyline", "connector")


def is_dynamic_prop_id(asset_id):
    low = asset_id.lower()
    return any(tok in low for tok in DYNAMIC_PROP_TOKENS) and not any(ex in low for ex in STATIC_PROP_EXCLUDES)


def configure_dynamic_prop_physics(actor, asset_id):
    """Enable UE5.8 Chaos SimulatePhysics with realistic mass and damping on knockable props."""
    comp = actor.static_mesh_component
    low = asset_id.lower()
    is_metal = any(tok in low for tok in ("barrel", "trash", "can"))
    mass_kg = 26.0 if "barrel" in low else (22.0 if "trash" in low else (5.0 if "cone" in low else 32.0))
    comp.set_mobility(unreal.ComponentMobility.MOVABLE)
    comp.set_collision_profile_name("PhysicsActor")
    set_properties_safe(comp, {
        "simulate_physics": True,
        "enable_gravity": True,
        "notify_rigid_body_collision": True,
        "linear_damping": 0.35 if is_metal else 0.45,
        "angular_damping": 0.55 if is_metal else 0.65,
    })
    try:
        comp.set_simulate_physics(True)
        comp.set_mass_override_in_kg(unreal.Name(), mass_kg, True)
    except Exception:
        pass
    tags = list(actor.get_editor_property("tags"))
    tags.extend([
        unreal.Name("AAA_DynamicProp"),
        unreal.Name("Material_Metal" if is_metal else "Material_Concrete"),
        unreal.Name(f"MassKg:{mass_kg:.1f}"),
    ])
    actor.set_editor_property("tags", tags)
    return {"actor": actor.get_actor_label(), "asset_id": asset_id, "mass_kg": mass_kg,
            "material": "metal" if is_metal else "concrete"}


def spawn_spatial_audio_actors(actors, manifest):
    """Place tagged AmbientSound / spatial audio anchor actors for procedural MetaSounds."""
    ambient_cls = getattr(unreal, "AmbientSound", None) or unreal.TargetPoint
    loop = manifest["gameplay_loop"]
    points = [loop["player_start_m"], *(cp["position_m"] for cp in loop["checkpoints"])]
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    cz = sum(p[2] for p in points) / len(points) + 2.2

    records = []
    # Alley-wide rain & wind procedural MetaSound anchor
    rain_actor = spawn(actors, ambient_cls, "Foundry Audio RainWind", vec((cx, cy, cz)))
    rain_actor.set_editor_property("tags", [
        TAG,
        unreal.Name("AAA_SpatialAudio"),
        unreal.Name("Audio_RainWindAmbience"),
        unreal.Name("Audio_MetaSound:/Game/Audio/MS_Foundry_RainWind"),
    ])
    records.append({"label": "Foundry Audio RainWind", "type": "rain_wind", "position_m": [round(cx, 2), round(cy, 2), round(cz, 2)]})

    # 3D Neon Transformer Hum (60/120 Hz) anchors at electric_sparks / neon locations
    neon_spots = [
        em["position"] for em in (manifest.get("vfx_emitters") or [])
        if em.get("type") == "electric_sparks"
    ]
    if not neon_spots and any(any(t in p["asset_id"].lower() for t in ("connector", "neon", "sign")) for p in manifest["placements"]):
        neon_spots = [[-2.8, -2.55, 3.82], [-2.4, 2.55, 4.35]]
    for idx, pos_m in enumerate(neon_spots):
        hum_actor = spawn(actors, ambient_cls, f"Foundry Audio NeonHum {idx:02d}", vec(pos_m))
        hum_actor.set_editor_property("tags", [
            TAG,
            unreal.Name("AAA_SpatialAudio"),
            unreal.Name("Audio_NeonHum_60Hz"),
            unreal.Name("Audio_MetaSound:/Game/Audio/MS_Foundry_NeonHum"),
            unreal.Name("Audio_Attenuation:/Game/Audio/SA_FoundryNeon3D"),
        ])
        records.append({"label": f"Foundry Audio NeonHum {idx:02d}", "type": "neon_hum_60hz", "position_m": pos_m})
    return records


def add_floor(actors, root, manifest):
    palette = manifest["art_direction"]["color_palette"]
    library = unreal.MaterialEditingLibrary
    material = get_or_create(f"{root}/Materials", "M_FoundryFloor", unreal.Material, unreal.MaterialFactoryNew)
    library.delete_all_material_expressions(material)
    color = library.create_material_expression(material, unreal.MaterialExpressionConstant3Vector, -320, 0)
    color.set_editor_property("constant", linear_color(palette[0]))
    library.connect_material_property(color, "", unreal.MaterialProperty.MP_BASE_COLOR)
    roughness = library.create_material_expression(material, unreal.MaterialExpressionConstant, -320, 150)
    roughness.set_editor_property("r", 0.91)
    library.connect_material_property(roughness, "", unreal.MaterialProperty.MP_ROUGHNESS)
    library.recompile_material(material)
    saved(material)
    loop = manifest["gameplay_loop"]
    start = vec(loop["player_start_m"])
    points = [start, *(vec(stage["position_m"]) for stage in loop["checkpoints"]),
              *(vec(item["position"]) for item in manifest["placements"])]
    half = max(2000, *(math.hypot(point.x - start.x, point.y - start.y) for point in points)) + 1000
    has_custom_road = any(
        any(tok in item["asset_id"].lower() for tok in ("road", "street_deck", "asphalt", "ground"))
        for item in manifest["placements"]
    )
    floor_z_offset = -16.0 if has_custom_road else -1.2
    floor = spawn(actors, unreal.StaticMeshActor, "Foundry Reference Floor", start + unreal.Vector(0, 0, floor_z_offset))
    component = floor.static_mesh_component
    plane = unreal.load_asset("/Engine/BasicShapes/Plane.Plane")
    if plane is None:
        raise RuntimeError("could not load Unreal's basic plane")
    component.set_static_mesh(plane)
    component.set_material(0, material)
    floor.set_actor_scale3d(unreal.Vector(half / 50, half / 50, 1))
    return floor


def walk_route(world, loop, floor):
    previous = vec(loop["player_start_m"])
    reached = []
    up = unreal.Vector(0, 0, 92)
    draw = unreal.DrawDebugTrace.NONE
    query = [unreal.ObjectTypeQuery.OBJECT_TYPE_QUERY1, unreal.ObjectTypeQuery.OBJECT_TYPE_QUERY2]
    for checkpoint in loop["checkpoints"]:
        position = vec(checkpoint["position_m"])
        if abs(position.z - vec(loop["player_start_m"]).z) > 20:
            raise RuntimeError(f"checkpoint {checkpoint['label']} is off the walkable plane")
        # Test simple imported collision using a 0.24 m radius standing capsule.
        start, end = previous + up, position + up
        hit = unreal.SystemLibrary.capsule_trace_single_for_objects(
            world, start, end if end != start else end + unreal.Vector(0, 0, 0.1),
            24, 82, query, False, [floor], draw, False,
        )
        if hit is not None:
            raise RuntimeError(f"route blocked before checkpoint {checkpoint['label']}")
        reached.append(checkpoint["label"])
        previous = position
    return reached


def capture_camera(actors, placements, manifest):
    asset_map = {a["id"]: a for a in manifest["assets"]}
    buildings = [p for p in manifest["placements"]
                 if asset_map.get(p["asset_id"], {}).get("category") == "modular_tile"
                 and asset_map.get(p["asset_id"], {}).get("dimensions_m", [0, 0, 0])[2] >= 4.0
                 and "skyline" not in p["asset_id"].lower()]
    loop = manifest["gameplay_loop"]
    if len(buildings) >= 2 and len(loop["checkpoints"]) >= 2:
        start_v = vec(loop["player_start_m"])
        end_v = vec(loop["checkpoints"][-1]["position_m"])
        corridor = (end_v - start_v)
        corridor.z = 0
        if corridor.length() > 100.0:
            corridor = corridor.normal()
            location = start_v - corridor * 165.0 + unreal.Vector(0.0, -28.0, 225.0)
            focus = start_v + corridor * ((end_v - start_v).length() * 0.65) + unreal.Vector(0.0, 0.0, 230.0)
            orientation = unreal.MathLibrary.find_look_at_rotation(location, focus)
            camera = spawn(actors, unreal.CameraActor, "Foundry Playtest Camera", location, orientation)
            camera.get_component_by_class(unreal.CameraComponent).set_editor_property("field_of_view", 58)
            return camera
    bounds = [actor.get_actor_bounds(False) for actor in placements]
    low = [min(getattr(center, axis) - getattr(half, axis) for center, half in bounds) for axis in "xyz"]
    high = [max(getattr(center, axis) + getattr(half, axis) for center, half in bounds) for axis in "xyz"]
    focus = unreal.Vector(*((a + b) / 2 for a, b in zip(low, high)))
    distance = max(290, math.dist(low, high) * 1.38)
    location = focus + unreal.Vector(-0.61, 0.66, 0.44) * distance
    orientation = unreal.MathLibrary.find_look_at_rotation(location, focus)
    camera = spawn(actors, unreal.CameraActor, "Foundry Playtest Camera", location, orientation)
    camera.get_component_by_class(unreal.CameraComponent).set_editor_property("field_of_view", 60)
    return camera


def write_report(path, report):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def assemble(path, manifest, root, map_path):
    files = sources(manifest, path.parent)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    level = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    editor = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    edit_world = editor.get_editor_world()
    unreal.SystemLibrary.execute_console_command(edit_world, "Interchange.FeatureFlags.Import.FBX 0")

    stock = {}
    checks = {}
    for asset in manifest["assets"]:
        name = asset["id"]
        filename, textures = files[name]
        mesh = import_mesh(filename, f"{root}/Meshes/{name}", name)
        lods = mesh.get_num_lods()
        body = mesh.get_editor_property("body_setup")
        shapes = body.get_editor_property("agg_geom") if body else None
        hulls = len(shapes.get_editor_property("convex_elems")) if shapes is not None else 0
        if lods != 3 or hulls < 1:
            raise RuntimeError(f"{name}: expected 3 imported LODs and convex collision, got {lods} and {hulls}")
        bounds = mesh.get_bounding_box()
        dimensions = [(getattr(bounds.max, axis) - getattr(bounds.min, axis)) / 100 for axis in "xyz"]
        if any(abs(got - expected) > max(0.002, 0.02 * expected)
               for got, expected in zip(dimensions, asset["dimensions_m"])):
            raise RuntimeError(f"{name}: imported bounds {dimensions} m differ from the manifest")
        if abs(bounds.min.z) > 0.2 or abs(bounds.min.x + bounds.max.x) > 0.4 or abs(bounds.min.y + bounds.max.y) > 0.4:
            raise RuntimeError(f"{name}: imported mesh pivot is outside ±0.002 m")
        material = asset_material(textures, root, name)
        mesh.set_material(0, material)
        stock[name] = mesh, material
        saved(mesh)
        checks[name] = {"lods": lods, "convex_hulls": hulls, "dimensions_m": dimensions}

    if assets.does_asset_exist(map_path):
        if not level.load_level(map_path):
            raise RuntimeError(f"could not open {map_path}")
        prior = [item for item in actors.get_all_level_actors() if TAG in item.get_editor_property("tags")]
        for item in prior:
            if not actors.destroy_actor(item):
                raise RuntimeError(f"could not replace {item.get_actor_label()}")
    elif not level.new_level(map_path):
        raise RuntimeError(f"could not create {map_path}")

    placements = []
    dynamic_props = []
    for index, placement in enumerate(manifest["placements"]):
        asset_id = placement["asset_id"]
        actor = spawn(actors, unreal.StaticMeshActor, f"{asset_id}_{index:04d}",
                      vec(placement["position"]), rotation(placement["rotation"]))
        x, y, z = placement["scale"]
        actor.set_actor_scale3d(unreal.Vector(x, y, z))
        mesh, material = stock[asset_id]
        actor.static_mesh_component.set_static_mesh(mesh)
        actor.static_mesh_component.set_material(0, material)
        if is_dynamic_prop_id(asset_id):
            dynamic_props.append(configure_dynamic_prop_physics(actor, asset_id))
        else:
            actor.static_mesh_component.set_collision_profile_name("BlockAll")
        placements.append(actor)

    configure_studio(actors, manifest["art_direction"])
    spawn_street_atmosphere_lights(actors, manifest)
    vfx_summary = spawn_vfx_emitters(actors, manifest, root)
    audio_actors = spawn_spatial_audio_actors(actors, manifest)
    floor = add_floor(actors, root, manifest)
    loop = manifest["gameplay_loop"]
    spawn(actors, unreal.PlayerStart, "Foundry Player Start", vec(loop["player_start_m"]) + unreal.Vector(0, 0, 92))
    for stage in loop["checkpoints"]:
        spawn(actors, unreal.TargetPoint, f"Foundry Checkpoint · {stage['label']}", vec(stage["position_m"]))
    capture_camera(actors, placements, manifest)
    if not level.save_current_level():
        raise RuntimeError(f"could not save {map_path}")
    world = editor.get_editor_world()
    reached = walk_route(world, loop, floor)
    report = {"status": "passed", "map": map_path, "assets": checks,
              "placements": len(manifest["placements"]), "checkpoints": reached,
              "gameplay_mode": loop.get("mode", "first_person"),
              "dynamic_physics_props": dynamic_props,
              "spatial_audio_actors": audio_actors,
              "vfx": vfx_summary}
    write_report(path.parent / "ue5_playtest.json", report)
    unreal.log("[UE5_ASSEMBLY_OK] " + json.dumps(report, sort_keys=True))


def schedule_capture(path, manifest, map_path):
    level = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    editor = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    started = time.monotonic()
    state = {"task": None, "camera": None, "requested": None, "loaded": None}
    target = path.parent / f"{manifest['project_name']}_ue5_playtest.png"
    filename = f"{manifest['project_name']}_foundry_{time.time_ns()}.png"
    # AutomationLibrary may write into Saved/Screenshots/<platform> using the filename verbatim.
    saved_root = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()))

    def tick(_delta):
        try:
            if time.monotonic() - started > 180:
                raise TimeoutError("viewport capture did not produce a PNG within 180 seconds")
            if state["loaded"] is None:
                if not level.load_level(map_path):
                    raise RuntimeError(f"could not open capture map {map_path}")
                state["loaded"] = time.monotonic()
                return
            if state["camera"] is None:
                if time.monotonic() - state["loaded"] < 2:
                    return
                state["camera"] = next((actor for actor in actors.get_all_level_actors()
                                       if isinstance(actor, unreal.CameraActor) and
                                       TAG in actor.get_editor_property("tags")), None)
                if state["camera"] is None:
                    raise RuntimeError("generated playtest camera is missing")
                level.pilot_level_actor(state["camera"])
                state["requested"] = time.monotonic()
                return
            if state["task"] is None:
                if time.monotonic() - state["requested"] < 1:
                    return
                state["task"] = unreal.AutomationLibrary.take_high_res_screenshot(
                    1920, 1080, filename, camera=state["camera"], delay=0.5, force_game_view=True,
                )
                if not state["task"].is_valid_task():
                    raise RuntimeError("the active editor viewport refused the screenshot")
                return
            if not state["task"].is_task_done():
                return
            for source in (saved_root / "Screenshots").rglob(filename):
                with source.open("rb") as stream:
                    if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                        continue
                temp = target.with_suffix(".tmp")
                shutil.copyfile(source, temp)
                temp.replace(target)
                unreal.log("[UE5_CAPTURE_OK] " + str(target))
                unreal.unregister_slate_post_tick_callback(state["handle"])
                if os.environ.get("FOUNDRY_QUIT_AFTER_CAPTURE") == "1":
                    unreal.SystemLibrary.execute_console_command(editor.get_editor_world(), "QUIT_EDITOR")
                return
        except Exception:
            unreal.unregister_slate_post_tick_callback(state["handle"])
            raise

    state["handle"] = unreal.register_slate_post_tick_callback(tick)
    unreal.log("[UE5_CAPTURE_QUEUED] " + map_path)


def main():
    path = Path(os.environ.get("FOUNDRY_MANIFEST", "workspace/scene_manifest.json")).resolve()
    manifest = MANIFEST_TOOLS["load_manifest"](path)
    if manifest["target_engine"] != "ue5":
        raise ValueError("manifest target_engine must be ue5")
    root = f"/Game/Generated/{manifest['project_name']}"
    map_path = f"{root}/FoundryMap"
    action = os.environ.get("FOUNDRY_UE_ACTION", "assemble")
    if action in ("assemble", "assemble_and_capture"):
        assemble(path, manifest, root, map_path)
        if action == "assemble_and_capture":
            schedule_capture(path, manifest, map_path)
    elif action == "capture":
        schedule_capture(path, manifest, map_path)
    else:
        raise ValueError("FOUNDRY_UE_ACTION must be assemble, capture or assemble_and_capture")


if __name__ == "__main__":
    main()
