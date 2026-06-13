"""Build pufferlib with the _C extension compiled at wheel-build time.

The _C extension statically links one ocean environment via build.sh
(default: nmmo3, CPU training backend), so installing this package from
source produces a working engine without any manual build step.

Configuration (environment variables read at build time):

  PUFFERLIB_C_ENV   ocean env to bind into _C (default "nmmo3")
  PUFFERLIB_C_MODE  "cpu" (default) or "cuda" (build.sh default mode)
  PUFFERLIB_SKIP_C  "1" skips the extension and ships a pure-Python wheel

The compile is mandatory unless explicitly skipped: a toolchain failure
fails the build instead of silently shipping a wheel without _C. The
build host needs bash, clang, g++, libomp, and network access (build.sh
downloads the raylib release archive on first build).
"""

import os
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.dist import Distribution

ROOT = Path(__file__).resolve().parent


def _skip_c() -> bool:
    return os.environ.get("PUFFERLIB_SKIP_C") == "1"


class BuildPyWithC(build_py):
    def run(self):
        super().run()
        if _skip_c():
            print(
                "PUFFERLIB_SKIP_C=1: skipping the _C extension build",
                file=sys.stderr,
            )
            return

        env_name = os.environ.get("PUFFERLIB_C_ENV", "nmmo3")
        mode = os.environ.get("PUFFERLIB_C_MODE", "cpu")
        if mode not in ("cpu", "cuda"):
            raise ValueError(f"PUFFERLIB_C_MODE must be 'cpu' or 'cuda', got {mode!r}")

        ext_suffix = sysconfig.get_config_var("EXT_SUFFIX")
        so_path = ROOT / "pufferlib" / f"_C{ext_suffix}"

        env = os.environ.copy()
        # build.sh resolves the include paths and EXT_SUFFIX from whatever
        # `python` is on PATH; pin it to the interpreter running this build
        # so the extension always matches the target environment.
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
        # The CPU path uses CUDA_HOME only as a harmless include dir, but
        # build.sh's `which nvcc` fallback aborts under `set -e` on hosts
        # without nvcc; preset it so the probe never runs.
        env.setdefault("CUDA_HOME", "/usr/local/cuda")

        args = ["bash", str(ROOT / "build.sh"), env_name]
        if mode == "cpu":
            args.append("--cpu")
        subprocess.run(args, cwd=ROOT, env=env, check=True)

        if not so_path.exists():
            raise RuntimeError(f"build.sh succeeded but {so_path} was not produced")
        dest_dir = Path(self.build_lib) / "pufferlib"
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(so_path, dest_dir / so_path.name)


class BinaryDistribution(Distribution):
    def has_ext_modules(self):
        # Tag the wheel for the concrete interpreter/platform so a cached
        # wheel is never reused across Python versions or machines.
        return not _skip_c()


setup(cmdclass={"build_py": BuildPyWithC}, distclass=BinaryDistribution)
