"""Pure-Python procedural VFX flipbook and mask PNG generator (zero pip dependencies).

Bakes four lightweight RGBA game-ready VFX textures using only Python's standard library:
  - soft_smoke_4x4.png   : 4x4 procedural curl/fBm wispy steam flipbook with smooth radial alpha
  - spark_streak.png     : High-dynamic-range elongated spark streak sprite
  - ripple_ring.png      : Concentric water impact ring normal (RGB) + alpha mask (A)
  - lens_flare_soft.png  : Subtle anamorphic streetlamp/neon glow halo

Usage:
    python skills/aaa-vfx-foundry/scripts/vfx_texture_baker.py --out workspace/vfx_textures --res 512
"""

import argparse
import json
import math
from pathlib import Path
import struct
import sys
import time
import zlib


VFX_TEXTURE_NAMES = (
    "soft_smoke_4x4.png",
    "spark_streak.png",
    "ripple_ring.png",
    "lens_flare_soft.png",
)


def _png_chunk(tag, data):
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def write_rgba_png(path, width, height, rgba_bytes):
    """Write an 8-bit RGBA PNG using pure Python stdlib (zlib + struct)."""
    stride = width * 4
    if len(rgba_bytes) != stride * height:
        raise ValueError(f"expected {stride * height} RGBA bytes, got {len(rgba_bytes)}")
    raw = bytearray((stride + 1) * height)
    dst = 0
    src = 0
    for _ in range(height):
        raw[dst] = 0  # PNG filter type 0 (None)
        raw[dst + 1:dst + 1 + stride] = rgba_bytes[src:src + stride]
        dst += stride + 1
        src += stride

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
        + _png_chunk(b"IEND", b"")
    )
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(png)
    tmp.replace(out)


def read_png_dimensions(path):
    """Verify PNG signature and return (width, height, color_type) from IHDR."""
    data = Path(path).read_bytes()
    if len(data) < 29 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"invalid PNG header: {path}")
    w, h, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    return w, h, bit_depth, color_type


# Fast deterministic 2D periodic value-noise table for pure-Python speed
_PERM_SIZE = 64
_PERM_MASK = _PERM_SIZE - 1
_GRID_VALS = [0.0] * (_PERM_SIZE * _PERM_SIZE)
for _gy in range(_PERM_SIZE):
    for _gx in range(_PERM_SIZE):
        _h = ((_gx * 374761393 + _gy * 668265263) ^ (_gx * 1274126177)) & 0xFFFFFFFF
        _h = ((_h ^ (_h >> 13)) * 1274126177) & 0xFFFFFFFF
        _GRID_VALS[_gy * _PERM_SIZE + _gx] = ((_h ^ (_h >> 16)) & 0xFFFF) / 65535.0


def _noise2d(x, y):
    vals = _GRID_VALS
    mask = _PERM_MASK
    psize = _PERM_SIZE
    ix = int(math.floor(x))
    iy = int(math.floor(y))
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix & mask
    x1 = (ix + 1) & mask
    y0 = (iy & mask) * psize
    y1 = ((iy + 1) & mask) * psize
    a = vals[y0 + x0]
    b = vals[y0 + x1]
    c = vals[y1 + x0]
    d = vals[y1 + x1]
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def _fbm_curl(x, y, phase):
    """4-octave domain-warped fBm mimicking curl-advected wispy steam."""
    wx = _noise2d(x * 0.9 + phase * 1.7, y * 0.9 - phase * 1.1) - 0.5
    wy = _noise2d(x * 0.9 - phase * 1.3 + 11.3, y * 0.9 + phase * 1.5 + 7.1) - 0.5
    px = x + wx * 1.45
    py = y + wy * 1.45
    v = 0.0
    amp = 0.54
    freq = 1.0
    for _ in range(4):
        v += amp * _noise2d(px * freq + phase * 0.65, py * freq - phase * 0.95)
        freq *= 2.07
        amp *= 0.50
    return v


def bake_soft_smoke_4x4(res):
    """Generate a 4x4 wispy curl/fBm steam flipbook with smooth radial alpha falloff."""
    buf = bytearray(res * res * 4)
    cell = res // 4
    inv_cell = 1.0 / max(cell - 1, 1)
    max_a = 0
    nonzero_a = 0

    for row_tile in range(4):
        for col_tile in range(4):
            frame_idx = row_tile * 4 + col_tile
            t = frame_idx / 15.0
            phase = t * 2.8 + frame_idx * 0.13
            # Gentle swirling expansion across the 16 frames
            ang = (t - 0.5) * 0.65
            ca, sa = math.cos(ang), math.sin(ang)
            y_base = row_tile * cell
            x_base = col_tile * cell

            for ly in range(cell):
                ny = (ly * inv_cell) * 2.0 - 1.0  # -1..+1
                row_off = (y_base + ly) * res * 4
                for lx in range(cell):
                    nx = (lx * inv_cell) * 2.0 - 1.0
                    r2 = nx * nx + ny * ny
                    if r2 >= 0.96:
                        continue
                    r = math.sqrt(r2)
                    # Smooth quintic radial mask -> exact 0 well before tile border
                    falloff = 1.0 - (r / 0.98)
                    falloff = falloff * falloff * (3.0 - 2.0 * falloff)
                    falloff = falloff * falloff

                    rx = nx * ca - ny * sa
                    ry = nx * sa + ny * ca
                    # Rise slightly across flipbook frames
                    n = _fbm_curl(rx * 2.35 + 3.1, ry * 2.35 + t * 1.85 + 1.7, phase)
                    wisp = (n - 0.24) * 1.85
                    if wisp < 0.0:
                        wisp = 0.0
                    elif wisp > 1.0:
                        wisp = 1.0

                    # Subtle billowy density curve that softens near end of flipbook
                    life_env = 0.82 + 0.18 * math.sin(t * math.pi)
                    alpha_f = falloff * (0.28 + 0.72 * wisp) * life_env * 0.92
                    a_byte = int(min(255.0, max(0.0, alpha_f * 255.0)))
                    if a_byte <= 0:
                        continue

                    # Subtle top-lit volumetric shading inside steam puff
                    shade = 0.78 + 0.14 * wisp - 0.08 * ny
                    shade = min(1.0, max(0.65, shade))
                    lum = int(shade * 255.0)
                    idx = row_off + (x_base + lx) * 4
                    buf[idx] = lum
                    buf[idx + 1] = lum
                    buf[idx + 2] = min(255, int(lum * 1.02))
                    buf[idx + 3] = a_byte
                    nonzero_a += 1
                    if a_byte > max_a:
                        max_a = a_byte

    return buf, {"max_alpha": max_a, "nonzero_alpha_pixels": nonzero_a}


def bake_spark_streak(res):
    """Generate an HDR elongated spark streak sprite (vertical velocity axis, hot core + soft tail)."""
    buf = bytearray(res * res * 4)
    inv = 1.0 / max(res - 1, 1)
    max_a = 0
    nonzero_a = 0

    for y in range(res):
        v = 1.0 - y * inv  # 1 at top (leading head), 0 at bottom (trailing tail)
        # Head peaks around v = 0.72, tapers cleanly to 0 at v=0.04 and v=0.96
        if v <= 0.03 or v >= 0.97:
            continue
        if v >= 0.72:
            long_env = math.sin(((0.97 - v) / 0.25) * math.pi * 0.5)
        else:
            long_env = ((v - 0.03) / 0.69) ** 1.35

        # Narrower near tail, slightly plumper near hot head
        half_w = 0.045 + 0.085 * (long_env ** 0.75)
        row_off = y * res * 4
        for x in range(res):
            dx = abs((x * inv) * 2.0 - 1.0)
            if dx > 0.75:
                continue
            core = math.exp(-(dx * dx) / max(half_w * half_w * 0.45, 1e-5)) * long_env
            halo = math.exp(-(dx * dx) / max(half_w * half_w * 3.8, 1e-5)) * (long_env ** 0.85) * 0.48
            intensity = min(1.0, core * 1.15 + halo)
            # Soft edge clamp so outer border is exact zero
            edge_fade = max(0.0, min(1.0, (0.75 - dx) / 0.20))
            alpha_f = intensity * edge_fade
            a_byte = int(min(255.0, max(0.0, alpha_f * 255.0)))
            if a_byte <= 0:
                continue

            # White-hot center -> warm golden glow periphery
            hot = min(1.0, core * 1.4)
            r = int(min(255.0, (0.98 + 0.02 * hot) * 255.0))
            g = int(min(255.0, (0.72 + 0.28 * hot) * 255.0))
            b = int(min(255.0, (0.36 + 0.64 * (hot * hot)) * 255.0))
            idx = row_off + x * 4
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            buf[idx + 3] = a_byte
            nonzero_a += 1
            if a_byte > max_a:
                max_a = a_byte

    return buf, {"max_alpha": max_a, "nonzero_alpha_pixels": nonzero_a}


def bake_ripple_ring(res):
    """Generate a concentric water impact ring texture (RGB = tangent normal, A = ring mask)."""
    buf = bytearray(res * res * 4)
    inv = 1.0 / max(res - 1, 1)
    max_a = 0
    nonzero_a = 0
    two_pi = 2.0 * math.pi

    for y in range(res):
        ny = (y * inv) * 2.0 - 1.0
        row_off = y * res * 4
        for x in range(res):
            nx = (x * inv) * 2.0 - 1.0
            r = math.hypot(nx, ny)
            idx = row_off + x * 4
            if r >= 0.96 or r < 1e-5:
                # Flat neutral normal (128, 128, 255), transparent alpha
                buf[idx] = 128
                buf[idx + 1] = 128
                buf[idx + 2] = 255
                buf[idx + 3] = 0
                continue

            # Two crisp concentric water wave crests (primary outer ring + softer inner echo)
            outer_ring = math.exp(-((r - 0.72) ** 2) / 0.0085)
            inner_ring = math.exp(-((r - 0.44) ** 2) / 0.0095) * 0.55
            wave_env = outer_ring + inner_ring
            edge_fade = max(0.0, min(1.0, (0.96 - r) / 0.14)) * min(1.0, r / 0.12)

            # Analytical radial slope dH/dr for clean tangent-space ripple normals
            d_outer = -2.0 * (r - 0.72) / 0.0085 * outer_ring
            d_inner = -2.0 * (r - 0.44) / 0.0095 * inner_ring
            slope = (d_outer + d_inner) * 0.075 * edge_fade
            inv_r = 1.0 / r
            gx = -slope * (nx * inv_r)
            gy = -slope * (-ny * inv_r)  # OpenGL +Y up
            gz = 1.0
            norm_len = math.sqrt(gx * gx + gy * gy + gz * gz)
            rn = gx / norm_len
            gn = gy / norm_len
            bn = gz / norm_len

            # Subtle angular ripple modulation so impact rings feel organic
            ang = math.atan2(ny, nx)
            organic = 0.92 + 0.08 * math.sin(ang * 3.0 + r * two_pi)
            alpha_f = min(1.0, wave_env * edge_fade * organic)
            a_byte = int(min(255.0, max(0.0, alpha_f * 255.0)))

            buf[idx] = int(min(255.0, max(0.0, (rn * 0.5 + 0.5) * 255.0)))
            buf[idx + 1] = int(min(255.0, max(0.0, (gn * 0.5 + 0.5) * 255.0)))
            buf[idx + 2] = int(min(255.0, max(0.0, (bn * 0.5 + 0.5) * 255.0)))
            buf[idx + 3] = a_byte
            if a_byte > 0:
                nonzero_a += 1
                if a_byte > max_a:
                    max_a = a_byte

    return buf, {"max_alpha": max_a, "nonzero_alpha_pixels": nonzero_a}


def bake_lens_flare_soft(res):
    """Generate a subtle anamorphic horizontal streetlamp/neon glow halo."""
    buf = bytearray(res * res * 4)
    inv = 1.0 / max(res - 1, 1)
    max_a = 0
    nonzero_a = 0

    for y in range(res):
        ny = (y * inv) * 2.0 - 1.0
        ay = abs(ny)
        row_off = y * res * 4
        for x in range(res):
            nx = (x * inv) * 2.0 - 1.0
            ax = abs(nx)
            r = math.hypot(nx, ny)
            if r >= 0.98:
                continue

            # Soft radial core + delicate anamorphic horizontal flare bar + faint halo ring
            core = math.exp(-(r * r) * 18.0) * 0.92
            halo = math.exp(-(r * r) * 4.5) * 0.34
            anamorphic = math.exp(-(ay ** 1.35) * 26.0) * math.exp(-(ax * ax) * 3.4) * 0.52
            ghost_ring = math.exp(-((r - 0.56) ** 2) / 0.008) * 0.09
            border = max(0.0, min(1.0, (0.98 - r) / 0.16))

            val = min(1.0, (core + halo + anamorphic + ghost_ring) * border)
            a_byte = int(min(255.0, max(0.0, val * 255.0)))
            if a_byte <= 0:
                continue

            # Cool-white anamorphic tint with warm luminous center
            c_mix = min(1.0, core * 1.2)
            r_c = int(min(255.0, (0.86 + 0.14 * c_mix) * 255.0))
            g_c = int(min(255.0, (0.92 + 0.08 * c_mix) * 255.0))
            b_c = 255
            idx = row_off + x * 4
            buf[idx] = r_c
            buf[idx + 1] = g_c
            buf[idx + 2] = b_c
            buf[idx + 3] = a_byte
            nonzero_a += 1
            if a_byte > max_a:
                max_a = a_byte

    return buf, {"max_alpha": max_a, "nonzero_alpha_pixels": nonzero_a}


def bake_all_vfx_textures(out_dir, res=512, force=False):
    """Bake all 4 procedural RGBA VFX PNG textures into out_dir."""
    out_path = Path(out_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    generators = (
        ("soft_smoke_4x4.png", bake_soft_smoke_4x4),
        ("spark_streak.png", bake_spark_streak),
        ("ripple_ring.png", bake_ripple_ring),
        ("lens_flare_soft.png", bake_lens_flare_soft),
    )

    results = {}
    for filename, fn in generators:
        target = out_path / filename
        if not force and target.is_file():
            try:
                w, h, depth, ctype = read_png_dimensions(target)
                if (w, h, depth, ctype) == (res, res, 8, 6):
                    results[filename] = {
                        "path": str(target),
                        "bytes": target.stat().st_size,
                        "resolution": [w, h],
                        "rgba": True,
                        "cached": True,
                    }
                    continue
            except Exception:
                pass
        rgba, stats = fn(res)
        write_rgba_png(target, res, res, rgba)
        results[filename] = {
            "path": str(target),
            "bytes": target.stat().st_size,
            "resolution": [res, res],
            "rgba": True,
            "cached": False,
            **stats,
        }

    return {
        "out_dir": str(out_path),
        "resolution": res,
        "textures": results,
        "seconds": round(time.perf_counter() - started, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Output directory for baked VFX PNGs")
    parser.add_argument("--res", type=int, default=512, help="Square texture resolution (128-2048, default 512)")
    parser.add_argument("--force", action="store_true", help="Overwrite cached PNGs of matching resolution")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = parser.parse_args(argv)
    if not 128 <= args.res <= 2048:
        parser.error("--res must be between 128 and 2048")
    summary = bake_all_vfx_textures(args.out, res=args.res, force=args.force)
    print("[VFX_BAKE_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
