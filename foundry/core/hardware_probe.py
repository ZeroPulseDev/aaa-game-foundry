"""Local-first hardware, game engine, C++ compiler, and dependency detector.

Runs before benchmark or production execution with zero mandatory pip packages.
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import glob
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any

from foundry.core.schema_validator import assert_valid_schema


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "hardware_manifest.schema.json"


def _run_text(cmd: list[str], timeout: float = 8.0) -> str | None:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=timeout)
        return out.strip()
    except Exception:
        return None


def _probe_cpu() -> dict[str, Any]:
    model = platform.processor() or "Unknown CPU"
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\Description\System\CentralProcessor\0",
            ) as key:
                model = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except Exception:
            pass
    elif sys.platform.startswith("linux") and Path("/proc/cpuinfo").is_file():
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    elif sys.platform == "darwin":
        brand = _run_text(["sysctl", "-n", "machdep.cpu.brand_string"])
        if brand:
            model = brand
    return {
        "model": model,
        "logical_cores": max(1, int(os.cpu_count() or 1)),
    }


def _probe_memory() -> dict[str, float]:
    if sys.platform == "win32":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return {
                "total_gb": round(mem.ullTotalPhys / (1024 ** 3), 2),
                "available_gb": round(mem.ullAvailPhys / (1024 ** 3), 2),
            }
    elif sys.platform.startswith("linux") and Path("/proc/meminfo").is_file():
        info: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                info[parts[0].rstrip(":")] = int(parts[1]) * 1024
        return {
            "total_gb": round(info.get("MemTotal", 0) / (1024 ** 3), 2),
            "available_gb": round(info.get("MemAvailable", 0) / (1024 ** 3), 2),
        }
    return {"total_gb": 0.0, "available_gb": 0.0}


def _probe_gpus(*, allow_exec: bool = True) -> list[dict[str, Any]]:
    gpus: list[dict[str, Any]] = []
    if sys.platform == "win32":
        try:
            import winreg
            cls_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cls_path) as base:
                for idx in range(16):
                    try:
                        with winreg.OpenKey(base, f"{idx:04d}") as gk:
                            desc = str(winreg.QueryValueEx(gk, "DriverDesc")[0]).strip()
                            drv = str(winreg.QueryValueEx(gk, "DriverVersion")[0]).strip()
                            vram_bytes = 0
                            for vname in (
                                "HardwareInformation.qwMemorySize",
                                "HardwareInformation.MemorySize",
                            ):
                                try:
                                    val, _ = winreg.QueryValueEx(gk, vname)
                                    if isinstance(val, int):
                                        vram_bytes = val
                                        break
                                    if isinstance(val, bytes):
                                        vram_bytes = int.from_bytes(val, "little")
                                        break
                                except OSError:
                                    pass
                            gpus.append({
                                "name": desc,
                                "driver_version": drv,
                                "vram_gb": round(max(0, vram_bytes) / (1024 ** 3), 2),
                            })
                    except OSError:
                        continue
        except Exception:
            pass
    if not gpus and allow_exec:
        smi = shutil.which("nvidia-smi")
        if smi:
            raw = _run_text([smi, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"])
            if raw:
                for line in raw.splitlines():
                    parts = [p.strip() for p in line.split(",")]
                    if len(parts) >= 3:
                        gpus.append({
                            "name": parts[0],
                            "driver_version": parts[1],
                            "vram_gb": round(float(parts[2]) / 1024.0, 2),
                        })
    return gpus


def _probe_blender() -> dict[str, Any]:
    candidates: list[str] = []
    env_b = os.environ.get("BLENDER_EXECUTABLE")
    if env_b:
        candidates.append(env_b)
    which_b = shutil.which("blender")
    if which_b:
        candidates.append(which_b)
    if sys.platform == "win32":
        candidates.extend(
            sorted(
                glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe"),
                reverse=True,
            )
        )
    for exe in candidates:
        if exe and Path(exe).is_file():
            ver_out = _run_text([exe, "--version"], timeout=10.0)
            first = ver_out.splitlines()[0].strip() if ver_out else "Blender (unknown version)"
            return {"installed": True, "executable": str(Path(exe)), "version": first}
    return {"installed": False, "executable": None, "version": None}


def _probe_unreal() -> dict[str, Any]:
    candidates: list[Path] = []
    env_u = os.environ.get("UE5_EDITOR_CMD")
    if env_u:
        candidates.append(Path(env_u))
    if sys.platform == "win32":
        for match in sorted(
            glob.glob(r"C:\Program Files\Epic Games\UE_*\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"),
            reverse=True,
        ):
            candidates.append(Path(match))
    for cmd in candidates:
        if cmd.is_file():
            build_ver = cmd.parents[2] / "Build" / "Build.version"
            version_str = None
            changelist = None
            if build_ver.is_file():
                try:
                    ver_json = json.loads(build_ver.read_text(encoding="utf-8"))
                    version_str = (
                        f"{ver_json.get('MajorVersion')}.{ver_json.get('MinorVersion')}."
                        f"{ver_json.get('PatchVersion')}"
                    )
                    changelist = int(ver_json.get("Changelist", 0))
                except Exception:
                    pass
            return {
                "installed": True,
                "editor_cmd": str(cmd),
                "version": version_str,
                "changelist": changelist,
            }
    return {"installed": False, "editor_cmd": None, "version": None, "changelist": None}


def _first_existing(paths: list[str | None]) -> str | None:
    for p in paths:
        if p and Path(p).is_file():
            return str(Path(p))
    return None


def _probe_cpp_toolchains() -> dict[str, str | None]:
    vs_cl: list[str] = []
    vs_cmake: list[str] = []
    vs_ninja: list[str] = []
    if sys.platform == "win32":
        for root in (r"C:\Program Files\Microsoft Visual Studio", r"C:\Program Files (x86)\Microsoft Visual Studio"):
            vs_cl.extend(sorted(glob.glob(rf"{root}\*\*\VC\Tools\MSVC\*\bin\Hostx64\x64\cl.exe"), reverse=True))
            vs_cmake.extend(sorted(glob.glob(rf"{root}\*\*\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"), reverse=True))
            vs_ninja.extend(sorted(glob.glob(rf"{root}\*\*\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"), reverse=True))

    vulkan_candidates: list[str | None] = []
    if os.environ.get("VULKAN_SDK"):
        vulkan_candidates.append(os.environ["VULKAN_SDK"])
    if sys.platform == "win32":
        vulkan_candidates.extend(sorted(glob.glob(r"C:\VulkanSDK\*"), reverse=True))
    vulkan_dir = next((str(Path(p)) for p in vulkan_candidates if p and Path(p).exists()), None)

    return {
        "msvc_cl": _first_existing([shutil.which("cl"), *vs_cl]),
        "clangxx": _first_existing([shutil.which("clang++")]),
        "gxx": _first_existing([shutil.which("g++")]),
        "cmake": _first_existing([shutil.which("cmake"), *vs_cmake]),
        "ninja": _first_existing([shutil.which("ninja"), *vs_ninja]),
        "vulkan_sdk": vulkan_dir,
    }


def probe_environment() -> dict[str, Any]:
    """Detect local hardware, engines, compilers, browsers, and optional Python modules."""
    optional_pkgs = {
        pkg: importlib.util.find_spec(pkg) is not None
        for pkg in ("PIL", "numpy", "scipy", "cv2", "playwright", "pytest")
    }
    node_exe = shutil.which("node")
    npm_exe = shutil.which("npm.cmd" if sys.platform == "win32" else "npm") or shutil.which("npm")
    node_ver = _run_text([node_exe, "--version"]) if node_exe else None
    npm_ver = _run_text([npm_exe, "--version"]) if npm_exe else None

    blender = _probe_blender()
    unreal = _probe_unreal()
    cpp = _probe_cpp_toolchains()

    chrome = _first_existing([
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe" if sys.platform == "win32" else None,
    ])
    msedge = _first_existing([
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" if sys.platform == "win32" else None,
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe" if sys.platform == "win32" else None,
    ])
    ffmpeg = _first_existing([shutil.which("ffmpeg")])

    has_compiler = any(cpp[k] is not None for k in ("msvc_cl", "clangxx", "gxx"))
    has_browser = optional_pkgs["playwright"] or chrome is not None or msedge is not None

    manifest = {
        "schema_version": "2.0.0",
        "probed_at_utc": datetime.now(timezone.utc).isoformat(),
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "cpu": _probe_cpu(),
        "memory": _probe_memory(),
        "gpus": _probe_gpus(),
        "python": {
            "executable": sys.executable,
            "version": platform.python_version(),
            "optional_packages": optional_pkgs,
        },
        "node": {
            "node_version": node_ver,
            "npm_version": npm_ver,
        },
        "engines": {
            "blender": blender,
            "unreal_engine": unreal,
        },
        "cpp_toolchains": cpp,
        "media_and_browser": {
            "ffmpeg": ffmpeg,
            "chrome": chrome,
            "msedge": msedge,
            "playwright_python": optional_pkgs["playwright"],
        },
        "readiness": {
            "local_first_compliant": True,
            "can_build_blender_assets": bool(blender["installed"]),
            "can_run_webgl_benchmarks": bool(node_ver and npm_ver and has_browser),
            "can_run_ue5_benchmarks": bool(unreal["installed"]),
            "can_compile_native_cpp": bool(has_compiler and cpp["cmake"]),
            "can_record_gameplay_video": bool(has_browser and ffmpeg),
        },
    }
    assert_valid_schema(manifest, SCHEMA_PATH)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Optional JSON output file path")
    args = parser.parse_args()
    manifest = probe_environment()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        from foundry.core.redact import redact_paths
        args.out.write_text(json.dumps(redact_paths(manifest), indent=2) + "\n", encoding="utf-8")
    print("[HARDWARE_PROBE_OK]", json.dumps({
        "cpu": manifest["cpu"]["model"],
        "gpus": [g["name"] for g in manifest["gpus"]],
        "ram_gb": manifest["memory"]["total_gb"],
        "blender": manifest["engines"]["blender"]["version"],
        "ue5": manifest["engines"]["unreal_engine"]["version"],
        "readiness": manifest["readiness"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
