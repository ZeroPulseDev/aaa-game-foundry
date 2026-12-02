"""Bake a virtual room and a two-triangle parallax window using Blender alone."""

import argparse
from array import array
import json
import math
from pathlib import Path
import re
import shutil
import sys

import bpy
from mathutils import Matrix, Vector


FACES = {
    "+X": ((1, 0, 0), (0, 0, 1), (2, 1), (2, 2)),
    "-X": ((-1, 0, 0), (0, 0, 1), (0, 1), (0, 2)),
    "+Y": ((0, 1, 0), (0, 0, 1), (1, 1), (1, 2)),
    "-Y": ((0, -1, 0), (0, 0, 1), (3, 1), (1, 0)),
    "+Z": ((0, 0, 1), (0, -1, 0), (1, 2), (1, 3)),
    "-Z": ((0, 0, -1), (0, 1, 0), (1, 0), (1, 1)),
}
FACE_FILENAMES = {key: ("positive_" if key[0] == "+" else "negative_") + key[1].lower() for key in FACES}
PRESETS = {
    "office": ((4.5, 5.5, 2.9), (0.26, 0.30, 0.32), (0.07, 0.105, 0.13)),
    "apartment": ((4.2, 4.8, 2.8), (0.42, 0.34, 0.25), (0.13, 0.24, 0.22)),
    "cyber_loft": ((5.0, 5.4, 3.2), (0.12, 0.15, 0.20), (0.13, 0.30, 0.43)),
}


def material(name, rgb, roughness=0.62, emission=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Emission Color"].default_value = (*rgb, 1)
    bsdf.inputs["Emission Strength"].default_value = emission
    return mat


def box(name, position, size, mat, collection, bevel=0.018):
    bpy.ops.mesh.primitive_cube_add(size=1, location=position)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    for owner in list(obj.users_collection):
        owner.objects.unlink(obj)
    collection.objects.link(obj)
    if bevel:
        modifier = obj.modifiers.new("Machined edges", "BEVEL")
        modifier.width = bevel
        modifier.segments = 2
    return obj


def look(camera, forward, up):
    u, v = Vector(forward), Vector(up)
    camera.rotation_euler = Matrix((u.cross(v).normalized(), v, -u)).transposed().to_euler()


def area(name, location, target, power, color, size, size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.color, data.size = power, color, size
    if size_y is not None:
        data.shape = "RECTANGLE"
        data.size_y = size_y
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    return obj


def setup(samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if hasattr(bpy.context.preferences.filepaths, "file_preview_type"):
        bpy.context.preferences.filepaths.file_preview_type = "NONE"
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "AgX"
    scene.render.resolution_percentage = 100
    scene.render.image_settings.color_mode = "RGB"
    camera = bpy.data.objects.new("Room capture", bpy.data.cameras.new("Room capture"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    return scene, camera


def build_room(preset, scene):
    dims, paint, accent = PRESETS[preset]
    w, d, h = dims
    shell = bpy.data.collections.new("Room Shell")
    assets = bpy.data.collections.new("Assets")
    scene.collection.children.link(shell)
    scene.collection.children.link(assets)
    plaster = material("Warm plaster", paint)
    charcoal = material("Dark metal", (0.037, 0.045, 0.05), 0.35)
    upholstery = material("Woven upholstery", accent, 0.85)
    trim = material("Oiled walnut", (0.22, 0.115, 0.051), 0.44)
    white = material("Lamp linen", (0.85, 0.53, 0.25), emission=3.2)
    art = material("Print ochre", (0.65, 0.30, 0.10))
    box("Floor substrate", (0, d / 2, -0.055), (w + 0.12, d + 0.12, 0.11), trim, shell)
    boards = [material(f"Oak tone {i}", (0.18 + i * 0.025, 0.08 + i * 0.014, 0.035 + i * 0.008))
              for i in range(5)]
    for i in range(13):
        box("Oak floorboard", ((i + 0.5) * w / 13 - w / 2, d / 2, 0.003),
            (w / 13 - 0.004, d - 0.012, 0.013), boards[(i * 3) % len(boards)], shell, 0.003)
    box("Ceiling", (0, d / 2, h + 0.06), (w + 0.15, d + 0.15, 0.12), plaster, shell)
    for x, y, width, depth in ((0, -0.055, w + 0.12, 0.11), (0, d + 0.055, w + 0.12, 0.11),
                               (-w / 2 - 0.055, d / 2, 0.11, d), (w / 2 + 0.055, d / 2, 0.11, d)):
        box("Plaster wall", (x, y, h / 2), (width, depth, h), plaster, shell)
        box("Walnut skirting", (x, y, 0.08), (width + 0.05, depth + 0.05, 0.16), trim, shell)
    box("Ceiling cove", (0, d - 0.25, h - 0.13), (w * 0.84, 0.095, 0.05), white, shell)
    box("Ceiling pelmet", (0, d - 0.34, h - 0.194), (w * 0.88, 0.18, 0.08), plaster, shell)
    area("Ceiling bounce", (0, d - 0.55, h - 0.34), (0, d * 0.52, h), 220, (1, 0.66, 0.39), w * 0.64, 0.24)
    area("Window bounce", (0.0, 0.45, h * 0.66), (0, d * 0.62, h * 0.36),
         195, (0.57, 0.72, 1), min(w * 0.40, h * 0.40))
    area("Pendant fill", (w * 0.14, d * 0.54, h - 0.24), (w * 0.14, d * 0.54, 0), 130, (1, 0.83, 0.60), 0.90)
    box("Woven floor rug", (-w * 0.10, d * 0.69, 0.027), (w * 0.58, d * 0.38, 0.035), upholstery, assets, 0.012)
    if preset == "office":
        box("Executive desk", (-0.72, d - 0.92, 0.77), (2.12, 0.78, 0.09), trim, assets)
        for x in (-1.58, 0.13):
            box("Desk pedestal", (x, d - 0.92, 0.37), (0.31, 0.73, 0.74), charcoal, assets)
        box("Monitor", (-0.84, d - 0.79, 1.12), (0.73, 0.09, 0.38), charcoal, assets)
    else:
        box("Sofa plinth", (-0.53, d - 0.57, 0.20), (2.40, 0.86, 0.32), trim, assets, 0.05)
        box("Sofa back", (-0.53, d - 0.24, 0.69), (2.38, 0.24, 0.68), upholstery, assets, 0.074)
        for x in (-1.54, 0.48):
            box("Sofa arm", (x, d - 0.62, 0.54), (0.25, 0.86, 0.42), upholstery, assets, 0.06)
        for x in (-1.20, -0.53, 0.14):
            box("Sofa seat cushion", (x, d - 0.68, 0.42), (0.65, 0.59, 0.18), upholstery, assets, 0.05)
        box("Throw pillow", (0.14, d - 0.44, 0.71), (0.39, 0.23, 0.38), art, assets, 0.10)
        box("Coffee table", (-0.55, d - 1.68, 0.43), (1.22, 0.64, 0.08), trim, assets)
        for x in (-1.02, -0.08):
            box("Coffee table leg", (x, d - 1.68, 0.22), (0.10, 0.45, 0.42), charcoal, assets)
    lamp_x = w / 2 - 0.48
    box("Floor lamp stem", (lamp_x, d - 0.65, 0.77), (0.047, 0.047, 1.54), charcoal, assets)
    box("Floor lamp diffuser", (lamp_x, d - 0.65, 1.63), (0.40, 0.40, 0.31), white, assets, 0.065)
    for i, x in enumerate((-1.28, -0.55, 0.18)):
        box("Wall art frame", (x, d - 0.046, 1.73 + 0.09 * (i % 2)), (0.59, 0.06, 0.70), charcoal, assets)
        box("Printed art", (x, d - 0.080, 1.73 + 0.09 * (i % 2)), (0.51, 0.014, 0.60),
            art if i % 2 else upholstery, assets, 0.002)
    if preset == "cyber_loft":
        neon = material("Loft cyan neon", (0.09, 0.64, 0.85), emission=4.0)
        box("Neon wall uplight", (w / 2 - 0.09, d - 1.55, 1.42), (0.055, 1.10, 0.055), neon, assets)
    return dims, (0.5, 0.5, 0.52)


def capture(scene, width, height, path, hdr=None):
    scene.render.resolution_x, scene.render.resolution_y = width, height
    if "FINISHED" not in bpy.ops.render.render():
        raise RuntimeError(f"render failed for {path}")
    image = bpy.data.images["Render Result"]
    scene.render.image_settings.file_format = "PNG"
    image.save_render(str(path), scene=scene)
    if hdr is not None:
        scene.render.image_settings.file_format = "HDR"
        image.save_render(str(hdr), scene=scene)
        scene.render.image_settings.file_format = "PNG"


def perspective(camera, angle):
    camera.data.type = "PERSP"
    camera.data.lens_unit = "FOV"
    camera.data.angle = angle


def load_pixels(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    data = array("f", [0]) * len(image.pixels)
    image.pixels.foreach_get(data)
    size = tuple(image.size)
    bpy.data.images.remove(image)
    return size, data


def write_pixels(path, width, height, pixels, hdr=None):
    image = bpy.data.images.new(path.stem, width=width, height=height, alpha=False)
    image.pixels.foreach_set(pixels)
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)
    if hdr:
        # Generated byte images store display sRGB. Convert it explicitly for Radiance.
        linear = array("f", (value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                             for value in pixels))
        image = bpy.data.images.new(hdr.stem, width=width, height=height, alpha=False, float_buffer=True)
        image.pixels.foreach_set(linear)
        image.filepath_raw = str(hdr)
        image.file_format = "HDR"
        image.save()
        bpy.data.images.remove(image)


def atlas(faces, path, resolution, vertical=False):
    columns, rows = (3, 4) if vertical else (4, 3)
    row_width = columns * resolution * 4
    pixels = array("f", (0, 0, 0, 1)) * (columns * rows * resolution * resolution)
    for key, data in faces.items():
        col, row = FACES[key][3 if vertical else 2]
        for y in range(resolution):
            at = (row * resolution + y) * row_width + col * resolution * 4
            line = data[y * resolution * 4:(y + 1) * resolution * 4]
            if vertical and key == "-Y":
                other = resolution - 1 - y
                line = data[other * resolution * 4:(other + 1) * resolution * 4]
                line = array("f", (component for x in reversed(range(resolution))
                                   for component in line[x * 4:x * 4 + 4]))
            pixels[at:at + resolution * 4] = line
    write_pixels(path, columns * resolution, rows * resolution, pixels)


def calibration(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    corners = data["floor_corners"]
    if len(corners) != 4:
        raise ValueError("calibration needs four floor corners")
    rays = []
    for u, v in corners:
        if not (0 <= u <= 1 and 0 < v < 1):
            raise ValueError("floor coordinates use normalized image-top-origin UVs")
        az, tilt = (u - 0.5) * math.tau, (0.5 - v) * math.pi
        horizontal = math.cos(tilt)
        rays.append(Vector((math.sin(az) * horizontal, math.cos(az) * horizontal, math.sin(tilt))))
    a, b, c, d = rays
    # Each opposite pair defines a vanishing direction by intersecting its two ray planes.
    horizontal_axis = a.cross(b).cross(d.cross(c))
    depth_axis = a.cross(d).cross(b.cross(c))
    up = horizontal_axis.cross(depth_axis).normalized()
    if up.length < 0.5:
        raise ValueError("floor corners do not define a stable room plane")
    if sum(ray.dot(up) for ray in rays) > 0:
        up.negate()
    drops = [ray.dot(up) for ray in rays]
    if max(drops) >= -0.0001:
        raise ValueError("the camera must be above all four calibrated floor corners")
    points = [ray / -drop for ray, drop in zip(rays, drops)]
    a, b, c, d = points
    right = ((b - a).normalized() + (c - d).normalized()).normalized()
    if not right.length:
        raise ValueError("floor corners do not define a right axis")
    forward = up.cross(right).normalized()
    xmin, xmax = (a.dot(right) + d.dot(right)) / 2, (b.dot(right) + c.dot(right)) / 2
    ymin, ymax = (a.dot(forward) + b.dot(forward)) / 2, (c.dot(forward) + d.dot(forward)) / 2
    w, depth = xmax - xmin, ymax - ymin
    ratio = float(data["ceiling_height_ratio"])
    height = w * ratio
    if min(w, depth) <= 1e-5 or not (xmin < 0 < xmax and ymin < 0 < ymax and height > 1
                                      and math.isfinite(height)):
        raise ValueError("corners must surround the camera and the calibrated ceiling must be above it")
    if max(abs((p - q).normalized().dot(axis)) for p, q, axis in
           ((a, b, forward), (c, d, forward), (b, c, right), (a, d, right))) > 0.28:
        raise ValueError("floor corners do not approximate an upright rectangular room")
    return (1.0, depth / w, ratio), (-xmin / w, -ymin / depth, 1 / height), (right, forward, up)


def photo_sampler(path, basis):
    (w, h), source = load_pixels(path)
    if abs(w / h - 2) > 0.025:
        raise ValueError("expected a full 2:1 equirectangular panorama")
    right, forward, up = basis
    rx, ry, rz = right
    fx, fy, fz = forward
    ux, uy, uz = up

    def sample(x, y, z, target, index):
        # Rotate from the calibrated room basis into the panorama's original camera frame.
        px = rx * x + fx * y + ux * z
        py = ry * x + fy * y + uy * z
        pz = rz * x + fz * y + uz * z
        u = (0.5 + math.atan2(px, py) / math.tau) % 1
        v = 0.5 + math.atan2(pz, math.hypot(px, py)) / math.pi
        col, row = u * w - 0.5, max(0, min(h - 1, v * h - 0.5))
        x0, y0 = math.floor(col), int(row)
        sub_x, sub_y = col - x0, row - y0
        next_y = min(y0 + 1, h - 1)
        a, b = (y0 * w + x0 % w) * 4, (y0 * w + (x0 + 1) % w) * 4
        c, d = (next_y * w + x0 % w) * 4, (next_y * w + (x0 + 1) % w) * 4
        for channel in range(3):
            p = source[a + channel] * (1 - sub_x) + source[b + channel] * sub_x
            q = source[c + channel] * (1 - sub_x) + source[d + channel] * sub_x
            target[index + channel] = p * (1 - sub_y) + q * sub_y
        target[index + 3] = 1

    return sample


def sample_photo(args, equirect, hdr, face_paths):
    dims, fraction, basis = calibration(args.calibration)
    sample = photo_sampler(args.photo, basis)
    size = args.res
    coordinate = [(i + 0.5) * 2 / size - 1 for i in range(size)]
    output = {}
    for key, (forward, up, _, _) in FACES.items():
        right = tuple(Vector(forward).cross(Vector(up)))
        pixels = array("f", [0]) * (size * size * 4)
        for row, v in enumerate(coordinate):
            for col, u in enumerate(coordinate):
                sample(forward[0] + right[0] * u + up[0] * v,
                       forward[1] + right[1] * u + up[1] * v,
                       forward[2] + right[2] * u + up[2] * v, pixels, (row * size + col) * 4)
        output[key] = pixels
        write_pixels(face_paths[key], size, size, pixels)
    w = size * 2
    pixels = array("f", [0]) * (w * size * 4)
    trigonometry = [(math.sin(math.pi * u), math.cos(math.pi * u))
                    for u in ((i + 0.5) * 2 / w - 1 for i in range(w))]
    for row, v in enumerate(coordinate):
        horizontal, z = math.cos(v * math.pi / 2), math.sin(v * math.pi / 2)
        for col, (x, y) in enumerate(trigonometry):
            sample(x * horizontal, y * horizontal, z, pixels, (row * w + col) * 4)
    write_pixels(equirect, w, size, pixels, hdr)
    return dims, fraction, output


def capture_room(args, equirect, hdr, face_paths, scene, camera):
    dims, fraction = build_room(args.preset, scene)
    w, d, h = dims
    camera.location = ((fraction[0] - 0.5) * w, d * fraction[1], h * fraction[2])
    look(camera, (0, 1, 0), (0, 0, 1))
    camera.data.type = "PANO"
    camera.data.panorama_type = "EQUIRECTANGULAR"
    capture(scene, args.res * 2, args.res, equirect, hdr)
    perspective(camera, math.pi / 2)
    faces = {}
    for key, (direction, up, _, _) in FACES.items():
        look(camera, direction, up)
        capture(scene, args.res, args.res, face_paths[key])
        _, faces[key] = load_pixels(face_paths[key])
    return dims, fraction, faces


class Graph:
    def __init__(self, tree):
        self.tree = tree
        self.levels = {}
        self.rows = {}

    def node(self, kind):
        return self.tree.nodes.new(kind)

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def place(self, node, sources=()):
        column = max((self.levels.get(value.node, 0) + 1 for value in sources
                      if isinstance(value, bpy.types.NodeSocket)), default=0)
        row = self.rows.get(column, 0)
        node.location = column * 180, -row * 165
        self.levels[node] = column
        self.rows[column] = row + 1

    def math(self, operation, a, b=0):
        node = self.node("ShaderNodeMath")
        node.operation = operation
        self.set(node.inputs[0], a)
        self.set(node.inputs[1], b)
        self.place(node, (a, b))
        return node.outputs[0]

    def vector(self, operation, a, b=None):
        node = self.node("ShaderNodeVectorMath")
        node.operation = operation
        self.set(node.inputs[0], a)
        sources = [a]
        if b is not None:
            self.set(node.inputs["Scale"] if operation == "SCALE" else node.inputs[1], b)
            sources.append(b)
        self.place(node, tuple(sources))
        return node.outputs["Value" if operation in ("DOT_PRODUCT", "LENGTH") else "Vector"]

    def split(self, value):
        node = self.node("ShaderNodeSeparateXYZ")
        self.set(node.inputs[0], value)
        self.place(node, (value,))
        return tuple(node.outputs)

    def join(self, x, y, z=0):
        node = self.node("ShaderNodeCombineXYZ")
        for socket, value in zip(node.inputs, (x, y, z)):
            self.set(socket, value)
        self.place(node, (x, y, z))
        return node.outputs[0]

    def texture(self, path, uv):
        node = self.node("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(path), check_existing=True)
        node.extension = "EXTEND"
        self.set(node.inputs["Vector"], uv)
        self.place(node, (uv,))
        return node.outputs["Color"], node.outputs["Alpha"]

    def mix(self, factor, first, second, mode="MIX"):
        node = self.node("ShaderNodeMixRGB")
        node.blend_type = mode
        for socket, value in zip(node.inputs, (factor, first, second)):
            self.set(socket, value)
        self.place(node, (factor, first, second))
        return node.outputs[0]


def ray_box(graph, uv, direction, dims):
    m = graph.math
    u_raw, v_raw, _ = graph.split(uv)
    u = m("MINIMUM", m("MAXIMUM", u_raw, 0.001), 0.999)
    v = m("MINIMUM", m("MAXIMUM", v_raw, 0.001), 0.999)
    height, depth = dims[2] / dims[0], dims[1] / dims[0]
    x = m("SUBTRACT", u, 0.5)
    z = m("MULTIPLY", m("SUBTRACT", v, 0.5), height)
    # Normalize and clamp tangent-space ray inward normal so grazing angles cannot invert or seam
    unit_dir = graph.vector("NORMALIZE", direction)
    dx, dy, dz = graph.split(unit_dir)
    dx = m("MINIMUM", m("MAXIMUM", dx, -0.998), 0.998)
    dy = m("MAXIMUM", dy, 0.05)
    dz = m("MINIMUM", m("MAXIMUM", dz, -0.998), 0.998)
    clamped_dir = graph.vector("NORMALIZE", graph.join(dx, dy, dz))
    dx, dy, dz = graph.split(clamped_dir)
    dy = m("MAXIMUM", dy, 0.05)

    def exit_distance(coordinate, component, half):
        sign = m("SUBTRACT", m("MULTIPLY", m("GREATER_THAN", component, 0), 2), 1)
        edge = m("MULTIPLY", sign, half)
        safe = m("MULTIPLY", sign, m("MAXIMUM", m("ABSOLUTE", component), 0.0001))
        return m("DIVIDE", m("SUBTRACT", edge, coordinate), safe)

    distance = m("MAXIMUM",
                 m("MINIMUM", m("MINIMUM", exit_distance(x, dx, 0.5), exit_distance(z, dz, height / 2)),
                   m("DIVIDE", depth, dy)),
                 0.0001)
    origin = graph.join(x, 0, z)
    direction = graph.join(dx, dy, dz)
    hit = graph.vector("ADD", origin, graph.vector("SCALE", direction, distance))
    return origin, direction, hit, distance, dy


def atlas_uv(graph, direction, resolution):
    m = graph.math
    x, y, z = graph.split(direction)
    ax, ay, az = (m("ABSOLUTE", value) for value in (x, y, z))
    choose_x = m("MULTIPLY", m("LESS_THAN", ay, ax), m("LESS_THAN", az, ax))
    choose_y = m("MULTIPLY", m("SUBTRACT", 1, choose_x), m("SUBTRACT", 1, m("LESS_THAN", ay, az)))
    chosen = {"X": choose_x, "Y": choose_y, "Z": m("SUBTRACT", 1, m("ADD", choose_x, choose_y))}
    values = dict(zip("XYZ", (x, y, z)))
    extent = (resolution - 2) / (2 * resolution)
    divisor = m("MAXIMUM", m("MAXIMUM", ax, ay), m("MAXIMUM", az, 0.0001))
    u = v = 0
    for key, (forward, up, (col, row), _) in FACES.items():
        sign = m("GREATER_THAN" if key[0] == "+" else "LESS_THAN", values[key[1]], 0)
        mask = m("MULTIPLY", chosen[key[1]], sign)
        right = tuple(Vector(forward).cross(Vector(up)))
        horizontal = m("MINIMUM", m("MAXIMUM", m("DIVIDE", graph.vector("DOT_PRODUCT", direction, right), divisor), -1.0), 1.0)
        vertical = m("MINIMUM", m("MAXIMUM", m("DIVIDE", graph.vector("DOT_PRODUCT", direction, up), divisor), -1.0), 1.0)
        u = m("ADD", u, m("MULTIPLY", mask, m("ADD", (col + 0.5) / 4, m("MULTIPLY", horizontal, extent / 4))))
        v = m("ADD", v, m("MULTIPLY", mask, m("ADD", (row + 0.5) / 3, m("MULTIPLY", vertical, extent / 3))))
    return graph.join(u, v)


def apply_cards(graph, color, origin, ray, exit_distance, dy, dims, cards, directory):
    m = graph.math
    h, d = dims[2] / dims[0], dims[1] / dims[0]
    for card in sorted(cards, key=lambda item: item["position"][1], reverse=True):
        cx, depth, cz = card["position"]
        w, height = card["size"]
        distance = m("DIVIDE", depth * d, dy)
        point = graph.vector("ADD", origin, graph.vector("SCALE", ray, distance))
        x, _, z = graph.split(point)
        u = m("ADD", m("DIVIDE", m("SUBTRACT", x, cx - 0.5), w), 0.5)
        v = m("ADD", m("DIVIDE", m("SUBTRACT", z, (cz - 0.5) * h), height * h), 0.5)
        inside = m("MULTIPLY", m("MULTIPLY", m("GREATER_THAN", u, 0), m("LESS_THAN", u, 1)),
                   m("MULTIPLY", m("GREATER_THAN", v, 0), m("LESS_THAN", v, 1)))
        inside = m("MULTIPLY", inside, m("LESS_THAN", distance, exit_distance))
        rgb, alpha = graph.texture(directory / card["path"], graph.join(u, v))
        color = graph.mix(m("MULTIPLY", inside, alpha), color, rgb)
    return color


def make_group(path, meta):
    tree = bpy.data.node_groups.new("ZP_ParallaxInterior", "ShaderNodeTree")
    tree["parallax_bundle"] = str(path)
    for name, socket in (("UV", "NodeSocketVector"), ("Into Room", "NodeSocketVector")):
        tree.interface.new_socket(name=name, in_out="INPUT", socket_type=socket)
    tree.interface.new_socket(name="Room Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    graph = Graph(tree)
    inputs = graph.node("NodeGroupInput")
    graph.place(inputs)
    dims = meta["room_size"]
    origin, ray, hit, distance, dy = ray_box(graph, inputs.outputs["UV"], inputs.outputs["Into Room"], dims)
    w, d, h = dims
    cx, cy, cz = meta["capture_fraction"]
    direction = graph.vector("SUBTRACT", hit, (cx - 0.5, cy * d / w, (cz - 0.5) * h / w))
    uv = atlas_uv(graph, direction, meta["face_resolution"])
    color, _ = graph.texture(path.parent / meta["cubemap_path"], uv)
    color = apply_cards(graph, color, origin, ray, distance, dy, dims, meta["prop_cards"], path.parent)
    output = graph.node("NodeGroupOutput")
    graph.set(output.inputs["Room Color"], color)
    graph.place(output, (color,))
    return tree


def apply_parallax_material(obj, metadata_path, *, brightness=1.0, tint=(1.0, 1.0, 1.0)):
    """Give a facade plane with ParallaxUV a virtual room and a dielectric glass surface."""
    path = Path(metadata_path).resolve()
    group = next((node for node in bpy.data.node_groups if node.get("parallax_bundle") == str(path)), None)
    if group is None:
        group = make_group(path, json.loads(path.read_text(encoding="utf-8-sig")))
    mat = material("Parallax room behind glass", (0.022, 0.027, 0.032), 0.05)
    # Disable exterior backface shadow bleed on the interior plane
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = True
    if hasattr(mat, "use_backface_culling_shadow"):
        mat.use_backface_culling_shadow = True
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    tree = mat.node_tree
    graph = Graph(tree)
    uv = graph.node("ShaderNodeUVMap")
    uv.uv_map = "ParallaxUV"
    geom = graph.node("ShaderNodeNewGeometry")
    light_path = graph.node("ShaderNodeLightPath")
    graph.place(geom)
    graph.place(light_path)
    local = graph.node("ShaderNodeVectorTransform")
    local.vector_type = "VECTOR"
    local.convert_from, local.convert_to = "WORLD", "OBJECT"
    graph.set(local.inputs["Vector"], geom.outputs["Incoming"])
    direction = graph.vector("NORMALIZE", graph.vector("SCALE", local.outputs["Vector"], -1))
    room = graph.node("ShaderNodeGroup")
    room.node_tree = group
    graph.set(room.inputs["UV"], uv.outputs["UV"])
    graph.set(room.inputs["Into Room"], direction)
    room.location = (200, 0)
    color = graph.mix(1, room.outputs["Room Color"], (*tint, 1), "MULTIPLY")
    # Suppress backface emission and exterior shadow-ray bleed on the interior plane
    front_mask = graph.math("SUBTRACT", 1.0, geom.outputs["Backfacing"])
    no_shadow_bleed = graph.math("SUBTRACT", 1.0, light_path.outputs["Is Shadow Ray"])
    emit_strength = graph.math("MULTIPLY", brightness, graph.math("MULTIPLY", front_mask, no_shadow_bleed))
    shader = tree.nodes.get("Principled BSDF")
    shader.location = (560, 0)
    shader.inputs["IOR"].default_value = 1.52
    graph.set(shader.inputs["Emission Strength"], emit_strength)
    graph.set(shader.inputs["Emission Color"], color)
    # Lock surface normal to true geometric plane normal to prevent oblique shading seams
    graph.set(shader.inputs["Normal"], geom.outputs["True Normal"])
    tree.nodes.get("Material Output").location = (900, 0)
    obj.data.materials.append(mat)
    return mat


def window_plane(name, width, height, location=(0, 0, 0), collection=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-width / 2, 0, 0), (width / 2, 0, 0),
                      (width / 2, 0, height), (-width / 2, 0, height)], [], [(0, 1, 2), (0, 2, 3)])
    uv = mesh.uv_layers.new(name="ParallaxUV")
    coordinates = ((0, 0), (1, 0), (1, 1), (0, 1))
    for loop in mesh.loops:
        uv.uv[loop.index].vector = coordinates[loop.vertex_index]
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj["foundry_beveled"] = True
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def export_carrier(plane, path, metadata_path, face):
    preview = material("Window frontal preview", (0.022, 0.027, 0.032), 0.05)
    tree = preview.node_tree
    image = tree.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(face), check_existing=True)
    shader = tree.nodes.get("Principled BSDF")
    tree.links.new(image.outputs["Color"], shader.inputs["Base Color"])
    tree.links.new(image.outputs["Color"], shader.inputs["Emission Color"])
    shader.inputs["Emission Strength"].default_value = 0.6
    shader.inputs["IOR"].default_value = 1.52
    plane.data.materials.append(preview)
    plane["parallax_metadata"] = metadata_path.name
    bpy.ops.object.select_all(action="DESELECT")
    plane.select_set(True)
    bpy.context.view_layer.objects.active = plane
    glb = bpy.ops.export_scene.gltf(filepath=str(path.with_suffix(".glb")), export_format="GLB",
                                    use_selection=True, export_extras=True)
    fbx = bpy.ops.export_scene.fbx(filepath=str(path.with_suffix(".fbx")), use_selection=True,
                                   use_custom_props=True, bake_anim=False, path_mode="COPY", embed_textures=True)
    if "FINISHED" not in glb or "FINISHED" not in fbx:
        raise RuntimeError("failed to export the window plane")
    plane.data.materials.clear()


def window_qa(args, scene, camera, path, width, height):
    frame = material("Graphite frame", (0.029, 0.039, 0.047), 0.36)
    floor = material("Studio base", (0.022, 0.030, 0.044))
    for x in (-width / 2 - 0.023, width / 2 + 0.023):
        box("Jamb", (x, -0.010, height / 2), (0.052, 0.13, height + 0.10), frame, scene.collection, 0.008)
    for z in (-0.023, height + 0.023):
        box("Window rail", (0, -0.010, z), (width, 0.13, 0.052), frame, scene.collection, 0.008)
    box("Studio plinth", (0, 0.25, -0.105), (30, 30, 0.09), floor, scene.collection, 0)
    area("Soft window reflection", (0.05, -2.5, 2.6), (0, 0, height / 2), 120, (0.66, 0.78, 1), 1.1)
    area("Warm studio side", (-2.8, -1.2, 2.9), (0, 0, height / 2), 75, (1, 0.65, 0.42), 1.7)
    perspective(camera, math.radians(36))
    size = min(768, args.res)
    images = []
    for side, sign in (("left", -1), ("right", 1)):
        camera.location = (sign * 1.55, -2.55, height * 0.68)
        aim = (Vector((0, 0, height / 2)) - camera.location).normalized()
        camera.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
        frame_path = path.with_name(path.stem + f"_qa_{side}.png")
        capture(scene, size, size, frame_path)
        _, pixels = load_pixels(frame_path)
        images.append(pixels)
    sheet = array("f", [0]) * (size * size * 8)
    stride = size * 4
    for row in range(size):
        start = row * stride
        sheet[start * 2:(start + stride) * 2] = images[0][start:start + stride] + images[1][start:start + stride]
    write_pixels(path.with_name(path.stem + "_qa.png"), size * 2, size, sheet)


def package_cards(args, out):
    cards = []
    if args.calibration:
        source = json.loads(args.calibration.read_text(encoding="utf-8-sig"))
        cards = [{**item, "path": args.calibration.parent / item["path"]} for item in source.get("prop_cards", [])]
    if args.prop_png:
        cards.append({"path": args.prop_png, "position": args.prop_pos})
    packaged = []
    for index, definition in enumerate(cards):
        source = Path(definition["path"]).resolve()
        position = [float(value) for value in definition["position"]]
        size = [float(value) for value in definition.get("size", (0.35, 0.47))]
        if (len(position) != 3 or not all(0 <= value <= 1 for value in position) or not 0 < position[1] < 1
                or len(size) != 2 or not all(0 < value <= 1 for value in size)):
            raise ValueError("prop cards need normalized X, depth, Z coordinates and a positive normalized size")
        if not source.is_file() or source.suffix.lower() != ".png":
            raise ValueError(f"expected a PNG prop card: {source}")
        target = out / f"{args.name}_prop_{index + 1}.png"
        if source != target:
            shutil.copyfile(source, target)
        packaged.append({"path": target.name, "position": position, "size": size})
    return packaged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--preset", choices=PRESETS)
    source.add_argument("--photo", type=Path)
    parser.add_argument("--calibration", type=Path)
    parser.add_argument("--res", choices=(512, 1024, 2048), type=int, default=1024)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--name", help="asset prefix for photo or preset bundles")
    parser.add_argument("--samples", type=int, default=24)
    parser.add_argument("--prop-png", type=Path)
    parser.add_argument("--prop-pos", help="normalized x,depth,z (0..1)")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    args.name = args.name or args.preset or "photo_room"
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.name):
        parser.error("--name must use letters, numbers, hyphens or underscores")
    if bool(args.photo) != bool(args.calibration):
        parser.error("--photo and --calibration must be provided together")
    if args.samples < 1 or bool(args.prop_png) != bool(args.prop_pos):
        parser.error("provide positive --samples and pair --prop-png with --prop-pos")
    if args.prop_pos:
        args.prop_pos = args.prop_pos.split(",")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    base = out / args.name
    def product(suffix):
        return out / (args.name + suffix)

    equirect, unreal, horizontal, vertical = map(
        product, ("_equirect.png", "_unreal.hdr", "_cubemap.png", "_cubemap_vertical.png")
    )
    face_paths = {key: product(f"_{FACE_FILENAMES[key]}.png") for key in FACES}
    cards = package_cards(args, out)
    scene, camera = setup(args.samples)
    if args.preset:
        dims, fraction, faces = capture_room(args, equirect, unreal, face_paths, scene, camera)
        bpy.ops.wm.save_as_mainfile(filepath=str(product("_room.blend")), copy=True)
    else:
        dims, fraction, faces = sample_photo(args, equirect, unreal, face_paths)
    atlas(faces, horizontal, args.res)
    atlas(faces, vertical, args.res, vertical=True)
    del faces
    metadata_path = product(".json")
    metadata = {
        "aspect_ratio": dims[0] / dims[2], "room_depth": dims[1], "room_size": dims,
        "room_units": "meters" if args.preset else "relative_to_room_width",
        "capture_fraction": fraction, "face_resolution": args.res, "face_axes": {
            key: {"forward": axes[0], "up": axes[1], "horizontal_tile_from_bottom": axes[2]}
            for key, axes in FACES.items()
        },
        "cubemap_path": horizontal.name, "vertical_cubemap_path": vertical.name, "equirect_path": equirect.name,
        "unreal_path": unreal.name, "face_paths": {key: path.name for key, path in face_paths.items()},
        "prop_cards": cards, "glb_path": product(".glb").name, "fbx_path": product(".fbx").name,
        "blend_path": product("_window.blend").name, "qa_path": product("_qa.png").name,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    scene, camera = setup(max(24, args.samples))
    width = 1.42
    height = width / metadata["aspect_ratio"]
    plane = window_plane("Parallax window", width, height)
    export_carrier(plane, base, metadata_path, face_paths["+Y"])
    apply_parallax_material(plane, metadata_path)
    window_qa(args, scene, camera, base, width, height)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(product("_window.blend")))
    print("[PARALLAX_OK]", json.dumps({"metadata": str(metadata_path), "qa": str(product("_qa.png")),
                                      "triangles": 2, "face_resolution": args.res}), flush=True)


if __name__ == "__main__":
    main()
