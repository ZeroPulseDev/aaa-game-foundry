"""Generate an original industrial transit crate in meters using Blender only."""

from itertools import product
import math

import bmesh
import bpy
from mathutils import Matrix


def linear(channel):
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def color(hex_value):
    return tuple(linear(int(hex_value[index:index + 2], 16) / 255) for index in (0, 2, 4)) + (1,)


def finish(name, dark, light, metal, roughness, grain):
    material = bpy.data.materials.new(name)
    material.diffuse_color = color(dark)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Metallic"].default_value = metal
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = grain
    noise.inputs["Detail"].default_value = 3
    noise.inputs["Roughness"].default_value = 0.65
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    pigment = nodes.new("ShaderNodeValToRGB")
    pigment.color_ramp.elements[0].position = 0.18
    pigment.color_ramp.elements[0].color = color(dark)
    pigment.color_ramp.elements[1].position = 0.82
    pigment.color_ramp.elements[1].color = color(light)
    links.new(noise.outputs["Fac"], pigment.inputs[0])
    links.new(pigment.outputs[0], shader.inputs["Base Color"])
    micro = nodes.new("ShaderNodeTexNoise")
    micro.inputs["Scale"].default_value = grain * 4
    links.new(coord.outputs["Object"], micro.inputs["Vector"])
    polish = nodes.new("ShaderNodeMapRange")
    polish.inputs["To Min"].default_value, polish.inputs["To Max"].default_value = roughness
    links.new(micro.outputs["Fac"], polish.inputs["Value"])
    links.new(polish.outputs["Result"], shader.inputs["Roughness"])
    return material


def part(name, center, size, material, radius=0.009, segments=2, shape="box", angle=0):
    bm = bmesh.new()
    if shape == "hex":
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=6,
                              radius1=1, radius2=1, depth=2)
        rotation = Matrix.Rotation(math.pi / 2, 4, "X")
    else:
        bmesh.ops.create_cube(bm, size=2)
        rotation = Matrix.Rotation(angle, 4, "Y")
    # Hex screws face forward and back, with the shank along Y.
    transform = (Matrix.Translation(center) @ rotation @ Matrix.Diagonal(
        (size[0] / 2, size[2] / 2, size[1] / 2, 1)
        if shape == "hex" else (size[0] / 2, size[1] / 2, size[2] / 2, 1)
    ))
    bmesh.ops.transform(bm, matrix=transform, verts=list(bm.verts))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(material)
    obj["foundry_beveled"] = True
    if radius:
        bevel = obj.modifiers.new("Machined edges", "BEVEL")
        bevel.width = radius
        bevel.segments = segments
        bevel.affect = "EDGES"
        bevel.harden_normals = True
    return obj


def stencil(label, position, material):
    glyphs = {
        "F": ("111", "100", "110", "100", "100"),
        "0": ("111", "101", "101", "101", "111"),
        "7": ("111", "001", "010", "010", "010"),
    }
    x, y, z = position
    for letter, glyph in enumerate(label):
        for row, bits in enumerate(glyphs[glyph]):
            for column, bit in enumerate(bits):
                if bit == "1":
                    part(f"Stencil {letter}-{row}-{column}", (x + (letter * 4 + column) * 0.016,
                         y, z - row * 0.016), (0.015, 0.004, 0.015), material, radius=0)


def build():
    shell = finish("Petrol enamel", "245157", "397276", 0.46, (0.32, 0.63), 9)
    plate = finish("Deep blue durable enamel", "203137", "354c54", 0.35, (0.44, 0.70), 18)
    rubber = finish("Vulcanized bumper", "171e21", "30393d", 0.04, (0.65, 0.88), 32)
    alloy = finish("Satin blue steel", "56626a", "9aa6a8", 0.76, (0.32, 0.58), 16)
    saffron = finish("Safety ochre", "906623", "c78d3b", 0.25, (0.38, 0.62), 20)
    bone = finish("Ceramic stencil", "91aa9f", "bcc5a8", 0.08, (0.52, 0.68), 22)
    glass = finish("Inspection lamp", "165b60", "459f9d", 0.18, (0.22, 0.36), 22)
    lamp = glass.node_tree.nodes.get("Principled BSDF")
    lamp.inputs["Emission Color"].default_value = color("49a69f")
    lamp.inputs["Emission Strength"].default_value = 0.7

    part("Deep drawn shell", (0, 0, 0.43), (1.52, 0.92, 0.66), shell, 0.02, 3)
    part("Isolation seam", (0, 0, 0.732), (1.57, 0.962, 0.086), rubber, 0.014)
    part("Beveled hatch", (0, 0, 0.81), (1.56, 0.96, 0.16), shell, 0.02, 3)
    part("Bottom rail", (0, 0, 0.14), (1.50, 0.92, 0.15), plate, 0.017)
    part("Hatch spine", (0, 0, 0.892), (1.13, 0.23, 0.067), plate, 0.014)
    for x, y in product((-1, 1), repeat=2):
        part("Isolator foot", (x * 0.67, y * 0.365, 0.071), (0.25, 0.27, 0.142), rubber, 0.019)
        part("Cast corner post", (x * 0.716, y * 0.418, 0.48), (0.22, 0.20, 0.624), plate, 0.019, 3)
        part("Corner lid pad", (x * 0.71, y * 0.40, 0.871), (0.24, 0.25, 0.117), alloy, 0.018)
        part("Corner wear insert", (x * 0.71, y * 0.40, 0.924), (0.18, 0.18, 0.044), rubber, 0.012)
        part("Corner impact block", (x * 0.71, y * 0.476, 0.245), (0.21, 0.111, 0.19), rubber, 0.017)
        part("Safety latch tray", (x * 0.49, y * 0.48, 0.711), (0.18, 0.075, 0.235), plate, 0.013)
        part("Safety latch", (x * 0.49, y * 0.522, 0.729), (0.116, 0.044, 0.188), saffron, 0.009)
        for z in (0.31, 0.64):
            part("Hex fastener", (x * 0.716, y * 0.526, z), (0.052, 0.022, 0.052), alloy, 0.005,
                 shape="hex")

    for y in (-1, 1):
        part("Recessed service panel", (0, y * 0.462, 0.453), (0.82, 0.076, 0.34), plate, 0.019)
        part("Inset panel field", (0, y * 0.503, 0.456), (0.73, 0.026, 0.268), shell, 0.012)
        part("Label field", (-0.099, y * 0.518, 0.453), (0.30, 0.015, 0.151), rubber, 0.006)
        part("Lamp grommet", (0.224, y * 0.523, 0.478), (0.135, 0.028, 0.065), rubber, 0.008)
        part("Lamp lens", (0.224, y * 0.542, 0.478), (0.101, 0.017, 0.030), glass, 0.005)
        for stripe in range(3):
            part("Safety chevron", (0.097 + 0.063 * stripe, y * 0.523, 0.395),
                 (0.035, 0.011, 0.055), saffron, 0.005, angle=math.radians(26))

    stencil("F07", (-0.18, -0.528, 0.487), bone)
    for x in (-1, 1):
        part("Carry handle pocket", (x * 0.775, 0, 0.519), (0.066, 0.435, 0.23), rubber, 0.015)
        for y in (-1, 1):
            part("Carry handle lug", (x * 0.814, y * 0.148, 0.537), (0.061, 0.084, 0.134), alloy, 0.012)
        part("Carry handle grip", (x * 0.845, 0, 0.546), (0.071, 0.276, 0.074), saffron, 0.014)
    for i in range(-2, 3):
        part("Hatch spine rib", (i * 0.173, 0, 0.931), (0.081, 0.188, 0.037), alloy, 0.008)
    for y in (-1, 1):
        part("Hatch rail", (0, y * 0.304, 0.887), (0.84, 0.10, 0.059), plate, 0.009)
        part("Hatch rail locator", (0, y * 0.304, 0.92), (0.24, 0.058, 0.018), saffron, 0.005)


if __name__ == "__main__":
    build()
