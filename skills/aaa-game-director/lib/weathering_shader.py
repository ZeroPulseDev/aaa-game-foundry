"""Reusable AAA weathering, grime, crevice AO, and edge wear shader injector."""

import bpy


GROUP_NAME = "ZP_AAA_Weathering"

PRESETS = {
    "default": {
        "Triplanar Scale": 0.42,
        "Breakup Strength": 0.36,
        "Micro Bump Strength": 0.16,
        "Crevice Distance": 0.45,
        "Crevice Strength": 0.78,
        "Crevice Roughness": 0.91,
        "Crevice Color": (0.048, 0.043, 0.038, 1.0),
        "Ground Z": 0.0,
        "Ground Height": 1.2,
        "Ground Grime Strength": 0.68,
        "Ground Grime Color": (0.038, 0.035, 0.030, 1.0),
        "Edge Wear Strength": 0.36,
        "Edge Wear Color": (0.58, 0.55, 0.50, 1.0),
        "Edge Wear Roughness": 0.86,
        "Edge Metallic Boost": 0.0,
    },
    "concrete": {
        "Triplanar Scale": 0.42,
        "Breakup Strength": 0.58,
        "Micro Bump Strength": 0.28,
        "Crevice Distance": 0.45,
        "Crevice Strength": 0.88,
        "Crevice Roughness": 0.94,
        "Crevice Color": (0.032, 0.029, 0.025, 1.0),
        "Ground Z": 0.0,
        "Ground Height": 1.2,
        "Ground Grime Strength": 0.84,
        "Ground Grime Color": (0.028, 0.026, 0.022, 1.0),
        "Edge Wear Strength": 0.44,
        "Edge Wear Color": (0.62, 0.58, 0.53, 1.0),
        "Edge Wear Roughness": 0.90,
        "Edge Metallic Boost": 0.0,
    },
    "brick": {
        "Triplanar Scale": 0.45,
        "Breakup Strength": 0.44,
        "Micro Bump Strength": 0.24,
        "Crevice Distance": 0.45,
        "Crevice Strength": 0.86,
        "Crevice Roughness": 0.94,
        "Crevice Color": (0.040, 0.034, 0.030, 1.0),
        "Ground Z": 0.0,
        "Ground Height": 1.2,
        "Ground Grime Strength": 0.76,
        "Ground Grime Color": (0.034, 0.031, 0.026, 1.0),
        "Edge Wear Strength": 0.36,
        "Edge Wear Color": (0.52, 0.42, 0.35, 1.0),
        "Edge Wear Roughness": 0.91,
        "Edge Metallic Boost": 0.0,
    },
    "trim": {
        "Triplanar Scale": 0.48,
        "Breakup Strength": 0.40,
        "Micro Bump Strength": 0.19,
        "Crevice Distance": 0.45,
        "Crevice Strength": 0.82,
        "Crevice Roughness": 0.91,
        "Crevice Color": (0.050, 0.045, 0.040, 1.0),
        "Ground Z": 0.0,
        "Ground Height": 1.2,
        "Ground Grime Strength": 0.74,
        "Ground Grime Color": (0.038, 0.035, 0.030, 1.0),
        "Edge Wear Strength": 0.46,
        "Edge Wear Color": (0.64, 0.60, 0.54, 1.0),
        "Edge Wear Roughness": 0.87,
        "Edge Metallic Boost": 0.0,
    },
    "metal": {
        "Triplanar Scale": 0.62,
        "Breakup Strength": 0.34,
        "Micro Bump Strength": 0.13,
        "Crevice Distance": 0.45,
        "Crevice Strength": 0.80,
        "Crevice Roughness": 0.88,
        "Crevice Color": (0.042, 0.031, 0.024, 1.0),
        "Ground Z": 0.0,
        "Ground Height": 1.2,
        "Ground Grime Strength": 0.62,
        "Ground Grime Color": (0.040, 0.033, 0.026, 1.0),
        "Edge Wear Strength": 0.54,
        "Edge Wear Color": (0.54, 0.57, 0.60, 1.0),
        "Edge Wear Roughness": 0.26,
        "Edge Metallic Boost": 0.85,
    },
    "roof": {
        "Triplanar Scale": 0.34,
        "Breakup Strength": 0.52,
        "Micro Bump Strength": 0.25,
        "Crevice Distance": 0.45,
        "Crevice Strength": 0.85,
        "Crevice Roughness": 0.90,
        "Crevice Color": (0.032, 0.030, 0.028, 1.0),
        "Ground Z": 0.0,
        "Ground Height": 1.2,
        "Ground Grime Strength": 0.45,
        "Ground Grime Color": (0.030, 0.029, 0.027, 1.0),
        "Edge Wear Strength": 0.28,
        "Edge Wear Color": (0.28, 0.28, 0.27, 1.0),
        "Edge Wear Roughness": 0.88,
        "Edge Metallic Boost": 0.0,
    },
}


def _add_socket(tree, name, in_out, socket_type, default=None, min_val=None, max_val=None):
    sock = tree.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    if default is not None and hasattr(sock, "default_value"):
        sock.default_value = default
    if min_val is not None and hasattr(sock, "min_value"):
        sock.min_value = min_val
    if max_val is not None and hasattr(sock, "max_value"):
        sock.max_value = max_val
    return sock


def ensure_weathering_group(rebuild=False):
    """Build or reuse the ZP_AAA_Weathering Blender shader node group."""
    existing = bpy.data.node_groups.get(GROUP_NAME)
    if existing is not None:
        if not rebuild:
            return existing
        bpy.data.node_groups.remove(existing)

    tree = bpy.data.node_groups.new(GROUP_NAME, "ShaderNodeTree")
    tree["foundry_weathering_version"] = "3.0"

    # Inputs
    _add_socket(tree, "Base Color", "INPUT", "NodeSocketColor", (0.35, 0.33, 0.30, 1.0))
    _add_socket(tree, "Roughness", "INPUT", "NodeSocketFloat", 0.65, 0.0, 1.0)
    _add_socket(tree, "Metallic", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)
    _add_socket(tree, "Normal", "INPUT", "NodeSocketVector", (0.0, 0.0, 0.0))

    defaults = PRESETS["default"]
    _add_socket(tree, "Triplanar Scale", "INPUT", "NodeSocketFloat", defaults["Triplanar Scale"], 0.01, 50.0)
    _add_socket(tree, "Breakup Strength", "INPUT", "NodeSocketFloat", defaults["Breakup Strength"], 0.0, 1.0)
    _add_socket(tree, "Micro Bump Strength", "INPUT", "NodeSocketFloat", defaults["Micro Bump Strength"], 0.0, 1.0)
    _add_socket(tree, "Crevice Distance", "INPUT", "NodeSocketFloat", defaults["Crevice Distance"], 0.01, 5.0)
    _add_socket(tree, "Crevice Strength", "INPUT", "NodeSocketFloat", defaults["Crevice Strength"], 0.0, 1.0)
    _add_socket(tree, "Crevice Roughness", "INPUT", "NodeSocketFloat", defaults["Crevice Roughness"], 0.0, 1.0)
    _add_socket(tree, "Crevice Color", "INPUT", "NodeSocketColor", defaults["Crevice Color"])
    _add_socket(tree, "Ground Z", "INPUT", "NodeSocketFloat", defaults["Ground Z"])
    _add_socket(tree, "Ground Height", "INPUT", "NodeSocketFloat", defaults["Ground Height"], 0.05, 10.0)
    _add_socket(tree, "Ground Grime Strength", "INPUT", "NodeSocketFloat", defaults["Ground Grime Strength"], 0.0, 1.0)
    _add_socket(tree, "Ground Grime Color", "INPUT", "NodeSocketColor", defaults["Ground Grime Color"])
    _add_socket(tree, "Edge Wear Strength", "INPUT", "NodeSocketFloat", defaults["Edge Wear Strength"], 0.0, 1.0)
    _add_socket(tree, "Edge Wear Color", "INPUT", "NodeSocketColor", defaults["Edge Wear Color"])
    _add_socket(tree, "Edge Wear Roughness", "INPUT", "NodeSocketFloat", defaults["Edge Wear Roughness"], 0.0, 1.0)
    _add_socket(tree, "Edge Metallic Boost", "INPUT", "NodeSocketFloat", defaults["Edge Metallic Boost"], 0.0, 1.0)

    # Outputs
    _add_socket(tree, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(tree, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(tree, "Metallic", "OUTPUT", "NodeSocketFloat")
    _add_socket(tree, "Normal", "OUTPUT", "NodeSocketVector")

    nodes = tree.nodes
    link = tree.links.new

    def math_node(op, a, b=0.0, clamp=False, loc=(0, 0)):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        node.use_clamp = clamp
        node.location = loc
        if isinstance(a, bpy.types.NodeSocket):
            link(a, node.inputs[0])
        else:
            node.inputs[0].default_value = a
        if isinstance(b, bpy.types.NodeSocket):
            link(b, node.inputs[1])
        else:
            node.inputs[1].default_value = b
        return node.outputs[0]

    def vec_node(op, a, b=None, loc=(0, 0)):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = op
        node.location = loc
        if isinstance(a, bpy.types.NodeSocket):
            link(a, node.inputs[0])
        else:
            node.inputs[0].default_value = a
        if b is not None:
            target = node.inputs["Scale"] if op == "SCALE" else node.inputs[1]
            if isinstance(b, bpy.types.NodeSocket):
                link(b, target)
            else:
                target.default_value = b
        return node.outputs["Value" if op in ("LENGTH", "DOT_PRODUCT") else "Vector"]

    def map_range(val, fmin, fmax, tmin, tmax, clamp=True, interp="LINEAR", loc=(0, 0)):
        node = nodes.new("ShaderNodeMapRange")
        node.clamp = clamp
        node.interpolation_type = interp
        node.location = loc
        if isinstance(val, bpy.types.NodeSocket):
            link(val, node.inputs["Value"])
        else:
            node.inputs["Value"].default_value = val
        for key, param in (("From Min", fmin), ("From Max", fmax), ("To Min", tmin), ("To Max", tmax)):
            if isinstance(param, bpy.types.NodeSocket):
                link(param, node.inputs[key])
            else:
                node.inputs[key].default_value = param
        return node.outputs["Result"]

    def mix_rgb(fac, col1, col2, blend="MIX", clamp=True, loc=(0, 0)):
        node = nodes.new("ShaderNodeMixRGB")
        node.blend_type = blend
        node.use_clamp = clamp
        node.location = loc
        for idx, val in enumerate((fac, col1, col2)):
            if isinstance(val, bpy.types.NodeSocket):
                link(val, node.inputs[idx])
            else:
                node.inputs[idx].default_value = val
        return node.outputs["Color"]

    def lerp_float(fac, a, b, loc=(0, 0)):
        inv = math_node("SUBTRACT", 1.0, fac, clamp=True, loc=(loc[0] - 120, loc[1] + 40))
        return math_node("ADD", math_node("MULTIPLY", a, inv, loc=(loc[0] - 40, loc[1] + 40)),
                         math_node("MULTIPLY", b, fac, loc=(loc[0] - 40, loc[1] - 40)),
                         clamp=True, loc=loc)

    def noise_3d(vector, scale, detail, roughness, distortion=0.0, loc=(0, 0)):
        node = nodes.new("ShaderNodeTexNoise")
        node.noise_dimensions = "3D"
        node.location = loc
        link(vector, node.inputs["Vector"])
        if isinstance(scale, bpy.types.NodeSocket):
            link(scale, node.inputs["Scale"])
        else:
            node.inputs["Scale"].default_value = scale
        node.inputs["Detail"].default_value = detail
        node.inputs["Roughness"].default_value = roughness
        node.inputs["Distortion"].default_value = distortion
        return node.outputs["Fac"]

    group_in = nodes.new("NodeGroupInput")
    group_in.location = (-1600, 0)
    group_out = nodes.new("NodeGroupOutput")
    group_out.location = (1800, 0)

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (-1400, -320)

    # World-space 3D triplanar / box-mapped coordinates (zero UV stretch across any face angle)
    world_pos = geom.outputs["Position"]
    tri_vec = vec_node("SCALE", world_pos, group_in.outputs["Triplanar Scale"], loc=(-1180, 260))

    # Rain-streak anisotropic coordinates (stretched vertically along Z for exterior runoff stains)
    streak_vec = vec_node("MULTIPLY", tri_vec, (4.2, 4.2, 0.35), loc=(-980, 440))

    # 1. Multi-scale Triplanar / Box-mapped 2K-4K PBR breakup
    # Blender 3D Perlin noise concentrates around 0.34..0.66; expand contrast to full 0..1 range.
    macro_raw = noise_3d(tri_vec, 1.35, 6.0, 0.62, 0.22, loc=(-960, 240))
    medium_raw = noise_3d(tri_vec, 5.8, 8.0, 0.68, 0.10, loc=(-960, 20))
    micro_raw = noise_3d(tri_vec, 24.0, 5.0, 0.72, 0.0, loc=(-960, -180))
    streak_raw = noise_3d(streak_vec, 1.45, 7.0, 0.65, 0.30, loc=(-760, 440))

    macro_noise = map_range(macro_raw, 0.34, 0.66, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-820, 240))
    medium_noise = map_range(medium_raw, 0.34, 0.66, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-820, 20))
    micro_noise = map_range(micro_raw, 0.34, 0.66, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-820, -180))
    streak_noise = map_range(streak_raw, 0.36, 0.64, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-640, 440))

    # Combined mottled stain pattern
    mottle = math_node("ADD",
                       math_node("MULTIPLY", macro_noise, 0.60, loc=(-640, 240)),
                       math_node("MULTIPLY", medium_noise, 0.40, loc=(-640, 80)),
                       clamp=True, loc=(-500, 180))
    streak_mask = map_range(streak_noise, 0.48, 0.88, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-500, 440))

    # Breakup albedo modulation (darkens stains & vertical rain runoff for weathered depth)
    stain_tint = mix_rgb(mottle, (0.48, 0.45, 0.40, 1.0), (1.08, 1.06, 1.02, 1.0), loc=(-320, 260))
    streak_tint = mix_rgb(math_node("MULTIPLY", streak_mask, 0.65, clamp=True, loc=(-320, 440)),
                          stain_tint, (0.28, 0.26, 0.23, 1.0), loc=(-140, 320))
    albedo_breakup = mix_rgb(group_in.outputs["Breakup Strength"],
                             group_in.outputs["Base Color"],
                             mix_rgb(1.0, group_in.outputs["Base Color"], streak_tint, blend="MULTIPLY", loc=(-140, 140)),
                             loc=(80, 220))

    # Breakup roughness modulation (breaks flat specular lobes with organic grit/patches)
    rough_shift = map_range(mottle, 0.15, 0.85, -0.14, 0.20, clamp=True, loc=(-340, 40))
    rough_breakup = math_node("ADD", group_in.outputs["Roughness"],
                              math_node("MULTIPLY", rough_shift, group_in.outputs["Breakup Strength"], loc=(-140, 40)),
                              clamp=True, loc=(80, 40))

    # 2. Crevice Dirt (ShaderNodeAmbientOcclusion, distance=0.45m)
    ao_node = nodes.new("ShaderNodeAmbientOcclusion")
    ao_node.samples = 16
    ao_node.only_local = False
    ao_node.location = (-740, -340)
    link(group_in.outputs["Crevice Distance"], ao_node.inputs["Distance"])

    ao_inv = math_node("SUBTRACT", 1.0, ao_node.outputs["AO"], clamp=True, loc=(-540, -340))
    # Perturb crevice edge with medium noise so grime gathers organically in joints & sills
    ao_noisy = math_node("ADD", ao_inv,
                         math_node("MULTIPLY", math_node("SUBTRACT", medium_noise, 0.50, loc=(-540, -500)),
                                   0.18, loc=(-360, -500)),
                         clamp=True, loc=(-340, -340))
    crevice_raw = map_range(ao_noisy, 0.05, 0.60, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-140, -340))
    crevice_mask = math_node("MULTIPLY", crevice_raw, group_in.outputs["Crevice Strength"], clamp=True, loc=(80, -340))

    albedo_crevice = mix_rgb(crevice_mask, albedo_breakup, group_in.outputs["Crevice Color"], loc=(340, 180))
    # Raise roughness in crevices to 0.85-0.95 (clamped via max with blended crevice roughness)
    crevice_rough_target = lerp_float(crevice_mask, rough_breakup, group_in.outputs["Crevice Roughness"], loc=(340, -40))
    rough_crevice = math_node("MAXIMUM", rough_breakup, crevice_rough_target, clamp=True, loc=(520, -40))

    # 3. Edge Wear (ShaderNodeNewGeometry Pointiness localized to physical convex edges via ShaderNodeBevel)
    bevel_node = nodes.new("ShaderNodeBevel")
    bevel_node.samples = 4
    bevel_node.location = (-740, -1120)
    bevel_node.inputs["Radius"].default_value = 0.045
    edge_dot = vec_node("DOT_PRODUCT", bevel_node.outputs["Normal"], geom.outputs["True Normal"], loc=(-540, -1120))
    edge_prox = map_range(math_node("SUBTRACT", 1.0, edge_dot, clamp=True, loc=(-360, -1120)),
                          0.015, 0.18, 0.0, 1.0, clamp=True, interp="SMOOTHSTEP", loc=(-160, -1120))
    # Use Pointiness to isolate outer convex corners (keeping concave corners dark/grimy)
    convex_mask = map_range(geom.outputs["Pointiness"], 0.498, 0.525, 0.0, 1.0,
                            clamp=True, interp="SMOOTHSTEP", loc=(-160, -1280))
    chip_breakup = map_range(micro_noise, 0.25, 0.80, 0.35, 1.0, clamp=True, loc=(40, -1280))
    edge_raw = math_node("MULTIPLY", math_node("MULTIPLY", edge_prox, convex_mask, clamp=True, loc=(40, -1120)),
                         chip_breakup, clamp=True, loc=(220, -1120))
    edge_unoccluded = math_node("MULTIPLY", edge_raw,
                                math_node("SUBTRACT", 1.0, math_node("MULTIPLY", crevice_raw, 0.75, clamp=True,
                                                                     loc=(380, -1240)),
                                          clamp=True, loc=(540, -1240)),
                                clamp=True, loc=(700, -1120))
    edge_mask = math_node("MULTIPLY", edge_unoccluded, group_in.outputs["Edge Wear Strength"],
                          clamp=True, loc=(880, -1120))

    albedo_edge = mix_rgb(edge_mask, albedo_crevice, group_in.outputs["Edge Wear Color"], loc=(640, 180))
    rough_edge = lerp_float(edge_mask, rough_crevice, group_in.outputs["Edge Wear Roughness"], loc=(680, -40))
    final_metal = math_node("MAXIMUM", group_in.outputs["Metallic"],
                            math_node("MULTIPLY", edge_mask, group_in.outputs["Edge Metallic Boost"],
                                      clamp=True, loc=(980, -340)),
                            clamp=True, loc=(1180, -300))

    # 4. Ground Dampness & Grime Gradient (Z = 0.0m to 1.2m modulated by multi-scale noise)
    sep_xyz = nodes.new("ShaderNodeSeparateXYZ")
    sep_xyz.location = (-1180, -680)
    link(world_pos, sep_xyz.inputs["Vector"])

    rel_z = math_node("SUBTRACT", sep_xyz.outputs["Z"], group_in.outputs["Ground Z"], loc=(-960, -680))
    # Multi-scale noise modulation on the waterline height so splash grime rises unevenly
    damp_noise = math_node("ADD",
                           math_node("MULTIPLY", macro_noise, 0.60, loc=(-960, -860)),
                           math_node("MULTIPLY", streak_noise, 0.40, loc=(-960, -980)),
                           clamp=True, loc=(-760, -880))
    z_jitter = math_node("MULTIPLY", math_node("SUBTRACT", damp_noise, 0.5, loc=(-760, -720)),
                         math_node("MULTIPLY", group_in.outputs["Ground Height"], 0.55, loc=(-760, -600)),
                         loc=(-540, -720))
    modulated_z = math_node("ADD", rel_z, z_jitter, loc=(-340, -700))
    # Smoothstep 0..Ground Height -> 0..1, then invert (1 - t) so Z=0 is max grime and Z>=1.2m is 0
    ground_norm = map_range(modulated_z, 0.0, group_in.outputs["Ground Height"], 0.0, 1.0,
                            clamp=True, interp="SMOOTHSTEP", loc=(-140, -700))
    ground_grad = math_node("SUBTRACT", 1.0, ground_norm, clamp=True, loc=(20, -700))
    ground_shaped = math_node("POWER", ground_grad, 1.15, clamp=True, loc=(160, -700))
    ground_mask = math_node("MULTIPLY", ground_shaped, group_in.outputs["Ground Grime Strength"],
                            clamp=True, loc=(320, -700))

    final_albedo = mix_rgb(ground_mask, albedo_edge, group_in.outputs["Ground Grime Color"], loc=(1140, 180))
    # Damp lower splash zones get mottled wet-vs-silty roughness variation
    damp_rough_val = map_range(medium_noise, 0.25, 0.78, 0.44, 0.90, clamp=True, loc=(520, -880))
    final_rough = lerp_float(math_node("MULTIPLY", ground_mask, 0.65, clamp=True, loc=(820, -700)),
                             rough_edge, damp_rough_val, loc=(1140, -40))

    # 5. Safe Normal Blending + Triplanar Micro-Bump Relief
    in_normal = group_in.outputs["Normal"]
    normal_len = vec_node("LENGTH", in_normal, loc=(520, -520))
    has_normal = math_node("GREATER_THAN", normal_len, 0.001, loc=(720, -520))
    no_normal = math_node("SUBTRACT", 1.0, has_normal, clamp=True, loc=(720, -640))
    base_normal = vec_node("ADD",
                           vec_node("SCALE", in_normal, has_normal, loc=(920, -500)),
                           vec_node("SCALE", geom.outputs["Normal"], no_normal, loc=(920, -640)),
                           loc=(1120, -560))

    bump_height = math_node("ADD",
                            math_node("MULTIPLY", medium_noise, 0.65, loc=(920, -820)),
                            math_node("MULTIPLY", micro_noise, 0.35, loc=(920, -940)),
                            clamp=True, loc=(1120, -860))
    bump = nodes.new("ShaderNodeBump")
    bump.location = (1380, -560)
    bump.inputs["Distance"].default_value = 0.012
    link(group_in.outputs["Micro Bump Strength"], bump.inputs["Strength"])
    link(bump_height, bump.inputs["Height"])
    link(base_normal, bump.inputs["Normal"])

    # Wire Group Outputs
    link(final_albedo, group_out.inputs["Base Color"])
    link(final_rough, group_out.inputs["Roughness"])
    link(final_metal, group_out.inputs["Metallic"])
    link(bump.outputs["Normal"], group_out.inputs["Normal"])
    return tree


def apply_weathering(material, preset="default", **overrides):
    """Wrap any Principled BSDF material with ZP_AAA_Weathering (idempotent)."""
    if material is None or not material.use_nodes or material.node_tree is None:
        return material
    if material.get("foundry_glazing") and not overrides.pop("force", False):
        return material
    overrides.pop("force", None)

    tree = material.node_tree
    shader = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if shader is None:
        return material

    group_tree = ensure_weathering_group()
    node = next((n for n in tree.nodes if n.type == "GROUP" and n.node_tree == group_tree), None)
    if node is None:
        node = tree.nodes.new("ShaderNodeGroup")
        node.node_tree = group_tree
        node.name = GROUP_NAME
        node.label = GROUP_NAME
        node.location = (shader.location.x - 280, shader.location.y)

        for channel in ("Base Color", "Roughness", "Metallic", "Normal"):
            target_socket = shader.inputs[channel]
            group_in_socket = node.inputs[channel]
            if target_socket.is_linked:
                upstream = target_socket.links[0].from_socket
                tree.links.remove(target_socket.links[0])
                tree.links.new(upstream, group_in_socket)
            elif channel != "Normal":
                group_in_socket.default_value = target_socket.default_value
            tree.links.new(node.outputs[channel], target_socket)

    settings = dict(PRESETS.get(preset, PRESETS["default"]))
    settings.update(overrides)
    for key, value in settings.items():
        if key in node.inputs:
            node.inputs[key].default_value = value

    material["foundry_weathered"] = True
    material["foundry_weathering_preset"] = preset
    return material
