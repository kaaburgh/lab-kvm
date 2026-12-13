#!/usr/bin/env python3
"""Compare two independent, time-separated native EFI builds with the same tools."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time

MAKE_TARGETS = ("eject", "build/eject-sim.efi", "build/eject-return-sim.efi",
                "build/probe-native-sim.efi")
OBJECTS = ("eject.obj", "eject-sim.obj", "eject-return-sim.obj",
           "payload-native-sim.obj", "probe-native-sim.obj")
OUTPUTS = ("eject.efi", "eject-sim.efi", "eject-return-sim.efi",
           "probe-native-sim.efi", "probe-native.efi")


def verify_compile_stamp(uefi, clang, lld):
    """Reuse a build directory; only changed compiler inputs invalidate objects."""
    build = uefi / "build"
    def mtimes():
        return {name: (build / name).stat().st_mtime_ns for name in OBJECTS + OUTPUTS[:-1]}
    def run(extra=""):
        subprocess.run(["make", "-C", str(uefi), *MAKE_TARGETS,
                        f"CLANG={clang}", f"LLD_LINK={lld}",
                        f"NATIVE_CPPFLAGS={extra}"], check=True, timeout=120)
    original = mtimes()
    run()
    assert mtimes() == original, "unchanged compile inputs rebuilt native outputs"
    time.sleep(1.1)
    run("-DLABKVM_REPRO_STAMP_TEST=1")
    changed = mtimes()
    assert all(changed[name] > original[name] for name in original), "stale native compile outputs"
    run("-DLABKVM_REPRO_STAMP_TEST=1")
    assert mtimes() == changed, "unchanged modified flags rebuilt native outputs"
    time.sleep(1.1)
    run()
    restored = mtimes()
    assert all(restored[name] > changed[name] for name in changed), "restoring flags reused stale outputs"
    return {"unchanged_no_rebuild": True, "changed_recompiled_objects": len(OBJECTS),
            "restored_recompiled_objects": len(OBJECTS), "relinked_outputs": len(OUTPUTS)-1}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--clang", default="clang")
    p.add_argument("--lld-link", default="lld-link")
    a = p.parse_args()
    if not __debug__:
        p.error("assertions must be enabled")
    repo = a.repo.resolve(strict=True)
    clang, lld = shutil.which(a.clang), shutil.which(a.lld_link)
    if not clang or not lld:
        p.error("clang and lld-link required")
    help_text = subprocess.run([lld, "/?"], capture_output=True, text=True,
                               check=True, timeout=30)
    assert "/Brepro" in help_text.stdout + help_text.stderr, "LLD lacks /Brepro"
    versions = {tool: subprocess.check_output([exe, "--version"], text=True).strip()
                for tool, exe in (("clang", clang), ("lld", lld))}
    sys.path.insert(0, str(repo / "uefi"))
    from build_native import pe_check

    with tempfile.TemporaryDirectory(prefix="labkvm-repro-") as td:
        root = Path(td)
        builds = []
        starts = []
        for name in ("first clean build", "second clean build"):
            uefi = root / name / "uefi"
            shutil.copytree(repo / "uefi", uefi,
                            ignore=shutil.ignore_patterns("build", "__pycache__"))
            assert not (uefi / "build").exists()
            starts.append(time.time_ns())
            subprocess.run(["make", "-C", str(uefi), *MAKE_TARGETS,
                            f"CLANG={clang}", f"LLD_LINK={lld}"], check=True, timeout=120)
            subprocess.run([sys.executable, str(uefi / "build_native.py"),
                            "--source", str(uefi / "probe_native.c"),
                            "--output", str(uefi / "build/probe-native.efi"),
                            "--clang", clang, "--lld-link", lld], check=True, timeout=120)
            builds.append(uefi / "build")
            if len(builds) == 1:
                time.sleep(2)
        assert starts[1] - starts[0] >= 2_000_000_000
        results = {}
        for name in OUTPUTS:
            a_file, b_file = (d / name for d in builds)
            pe_check(a_file)
            pe_check(b_file)
            data = a_file.read_bytes()
            assert data == b_file.read_bytes(), f"Non-reproducible: {name}"
            offset = struct.unpack_from("<I", data, 0x3c)[0]
            results[name] = {"sha256": hashlib.sha256(data).hexdigest(),
                             "bytes": len(data),
                             "coff_timestamp": struct.unpack_from("<I", data, offset+8)[0]}
        stamp = verify_compile_stamp(builds[0].parent, clang, lld)
        print(json.dumps({"pass": True, "scope": "same-toolchain BUILD, not execution",
                          "incremental_compile_stamp": stamp,
                          "versions": versions, "build_start_ns": starts,
                          "outputs": results}, indent=2), flush=True)


if __name__ == "__main__":
    main()
