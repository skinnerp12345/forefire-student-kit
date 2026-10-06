#!/usr/bin/env bash
# =============================================================================
# Build ForeFire (external/forefire submodule) and install its Python bindings
# (`pyforefire`) into the ACTIVE conda environment. macOS only.
#
# Usage (from the repo root, with the ffkit env active):
#     conda activate ffkit
#     bash tools/build_forefire_macos.sh
#
# What it does, step by step (docs/01_install_forefire_macos.md explains why):
#   1. sanity checks: macOS, conda env active, submodule present, compiler present
#   2. pip-builds external/forefire against the env's NetCDF libraries
#      (NETCDF_HOME=$CONDA_PREFIX), producing pyforefire/_pyforefire*.so and
#      the `forefire` command-line interpreter
#   3. adds $CONDA_PREFIX/lib to the run-time search path (rpath) of both
#      binaries -- the pip build does not, and without it Python fails with
#      "Library not loaded: @rpath/libnetcdf..."
#   4. imports pyforefire to prove it worked
# =============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FF_SRC="$REPO_ROOT/external/forefire"

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# ---- 1. sanity checks -------------------------------------------------------
[[ "$(uname)" == "Darwin" ]] || die "this script is for macOS only"
[[ -n "${CONDA_PREFIX:-}" ]] || die "no conda env active. Run: conda activate ffkit"
[[ "$(basename "$CONDA_PREFIX")" != "base" ]] || die "you are in the conda 'base' env. Run: conda activate ffkit"
[[ -f "$FF_SRC/CMakeLists.txt" ]] || die "external/forefire is empty. Run: git submodule update --init"
command -v clang++ >/dev/null || die "no C++ compiler. Run: xcode-select --install"
[[ -f "$CONDA_PREFIX/include/ncFile.h" ]] || die "netcdf-cxx4 missing from env. Run: conda env update -f environment.yml"
[[ -n "${DYLD_LIBRARY_PATH:-}" ]] && echo "WARNING: DYLD_LIBRARY_PATH is set; unset it (it breaks rasterio). See docs/06."

say "ForeFire source: $FF_SRC (commit $(git -C "$FF_SRC" rev-parse --short HEAD 2>/dev/null || echo unknown))"
say "conda env: $CONDA_PREFIX  (python arch: $(python -c 'import platform; print(platform.machine())'))"

# ---- 2. build + install pyforefire -----------------------------------------
say "building ForeFire (takes 2-5 minutes)..."
export NETCDF_HOME="$CONDA_PREFIX"
export CMAKE_PREFIX_PATH="$CONDA_PREFIX"
python -m pip install --no-build-isolation "$FF_SRC"

# ---- 3. rpath fix ------------------------------------------------------------
PKG_DIR="$(python -c 'import importlib.util, os; print(os.path.dirname(importlib.util.find_spec("pyforefire").origin))')"
say "adding rpath $CONDA_PREFIX/lib to binaries in $PKG_DIR"
for bin in "$PKG_DIR"/_pyforefire*.so "$PKG_DIR/forefire"; do
    [[ -f "$bin" ]] || continue
    if otool -l "$bin" | grep -q "path $CONDA_PREFIX/lib "; then
        echo "   $(basename "$bin"): rpath already present"
    else
        install_name_tool -add_rpath "$CONDA_PREFIX/lib" "$bin"
        echo "   $(basename "$bin"): rpath added"
    fi
    # install_name_tool invalidates the code signature; re-sign ad hoc so
    # macOS (especially on Apple Silicon) will still load the binary.
    codesign --force --sign - "$bin" 2>/dev/null || true
done

# ---- 4. verify ---------------------------------------------------------------
say "testing import..."
python -c "import pyforefire; ff = pyforefire.ForeFire(); print('pyforefire OK:', pyforefire.__file__)"
say "done. Next: pip install -e . && ffkit-check"
