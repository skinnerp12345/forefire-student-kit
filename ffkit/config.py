"""
Load and validate a run configuration (YAML).

The config file is the ONE thing a student normally edits. See
config/example_run.yaml for a fully commented example and
docs/04_config_reference.md for every key.

Relative paths in the config (e.g. `landfire_tif`) are resolved against the
repository root, NOT the current directory, so commands behave the same no
matter where they are run from.
"""
import copy
import warnings
from pathlib import Path

import yaml

from . import ROOT

# Known-good ForeFire settings for this fuel/domain setup (30 m LANDFIRE grid,
# Rothermel model). See docs/05_forefire_parameters.md for what each does.
DEFAULT_FOREFIRE = {
    "perimeterResolution": 10,
    "spatialIncrement": 3,
    "propagationSpeedAdjustmentFactor": 0.6,
    "windReductionFactor": 0.4,
    "minSpeed": 0.009,
}

DEFAULTS = {
    "case_name": None,
    "landfire_tif": None,
    "ignition": None,
    "wind": None,
    "run": {
        "duration_hr": 5.0,
        "output_interval_min": 30,
        "start_time_utc": "2026-05-17T22:00:00Z",
        "timeout_s": 120,
    },
    "fuel": {"dead_fuel_moisture": 0.03},
    "forefire": DEFAULT_FOREFIRE,
}

# Above this 10-m wind speed, ForeFire fronts on this setup have been seen
# to collapse or hang (docs/06_known_issues.md, issue 5).
HIGH_WIND_WARN_MS = 12.5


class ConfigError(ValueError):
    """Raised when a config file is missing a key or has an invalid value."""


def _merge(defaults, user):
    out = copy.deepcopy(defaults)
    for key, val in (user or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], val)
        else:
            out[key] = val
    return out


def resolve_path(p):
    """Absolute paths are kept; relative paths are taken relative to the repo root."""
    p = Path(p).expanduser()
    return p if p.is_absolute() else (ROOT / p)


def case_dir(cfg):
    """Folder holding everything for one case: cases/<case_name>/."""
    return ROOT / "cases" / cfg["case_name"]


def load_config(path):
    """Read a YAML config, fill in defaults, validate it, and return a dict."""
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    with open(path) as f:
        user = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULTS, user)
    validate(cfg)
    cfg["landfire_tif"] = str(resolve_path(cfg["landfire_tif"]))
    return cfg


def validate(cfg):
    """Check required keys and value ranges. Raises ConfigError on problems,
    issues warnings for values that are legal but risky."""
    for key in ("case_name", "landfire_tif", "ignition", "wind"):
        if cfg.get(key) in (None, ""):
            raise ConfigError(f"missing required key '{key}'")

    name = str(cfg["case_name"])
    if not name.replace("_", "").replace("-", "").isalnum():
        raise ConfigError("case_name may only contain letters, digits, '_' and '-'")

    ign = cfg["ignition"]
    has_ll = "lat" in ign and "lon" in ign
    has_xy = "x_m" in ign and "y_m" in ign
    if has_ll == has_xy:
        raise ConfigError("ignition needs EITHER {lat, lon} OR {x_m, y_m} (not both)")

    wind = cfg["wind"]
    for key in ("speed_ms", "direction_deg"):
        if key not in wind:
            raise ConfigError(f"wind.{key} is required")
    if not 0 <= wind["speed_ms"] <= 30:
        raise ConfigError("wind.speed_ms must be between 0 and 30 m/s")
    if not 0 <= wind["direction_deg"] <= 360:
        raise ConfigError("wind.direction_deg must be between 0 and 360")
    if wind["speed_ms"] > HIGH_WIND_WARN_MS:
        warnings.warn(
            f"wind speed {wind['speed_ms']} m/s > {HIGH_WIND_WARN_MS} m/s: runs this windy "
            "have collapsed or hung before (docs/06_known_issues.md, issue 5). The run is "
            "protected by a timeout, but expect a possible FAILED/TIMEOUT status.")

    run = cfg["run"]
    if not 0 < run["duration_hr"] <= 24:
        raise ConfigError("run.duration_hr must be in (0, 24]")
    interval_s = run["output_interval_min"] * 60
    total_s = run["duration_hr"] * 3600
    if interval_s <= 0 or abs(total_s / interval_s - round(total_s / interval_s)) > 1e-9:
        raise ConfigError("run.output_interval_min must divide run.duration_hr evenly")
    if run["timeout_s"] <= 0:
        raise ConfigError("run.timeout_s must be positive")

    md = cfg["fuel"].get("dead_fuel_moisture")
    if md is not None and not 0.01 <= md <= 0.40:
        raise ConfigError("fuel.dead_fuel_moisture must be a FRACTION between 0.01 and 0.40")
    if md is not None and md >= 0.15:
        warnings.warn(
            f"dead_fuel_moisture={md} is at/above the moisture of extinction of most grass "
            "fuels in fuels.csv (0.15): those fuels will not burn.")
