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

from . import ROOT, fuels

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
    "case_group": None,
    "landfire_tif": None,
    "ignition": None,
    "wind": None,
    "run": {
        "duration_hr": 5.0,
        "output_interval_min": 30,
        "start_time_utc": "2026-05-17T22:00:00Z",
        "timeout_s": 120,
        "local_time": None,
    },
    "fuel": {"dead_fuel_moisture": 0.03, "nonburnable_fill": None, "spread_factors": None},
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
    """Folder holding everything for one case: cases/<case_name>/, or
    cases/<case_group>/<case_name>/ when `case_group` is set (e.g. a sweep)."""
    if cfg.get("case_group"):
        return ROOT / "cases" / cfg["case_group"] / cfg["case_name"]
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
    if "perimeter" in cfg["ignition"]:
        cfg["ignition"]["perimeter"] = str(resolve_path(cfg["ignition"]["perimeter"]))
    return cfg


def validate(cfg):
    """Check required keys and value ranges. Raises ConfigError on problems,
    issues warnings for values that are legal but risky."""
    for key in ("case_name", "landfire_tif", "ignition", "wind"):
        if cfg.get(key) in (None, ""):
            raise ConfigError(f"missing required key '{key}'")

    for key in ("case_name", "case_group"):
        name = cfg.get(key)
        if name is not None and not str(name).replace("_", "").replace("-", "").replace(".", "").isalnum():
            raise ConfigError(f"{key} may only contain letters, digits, '_', '-' and '.'")

    ign = cfg["ignition"]
    has_ll = "lat" in ign and "lon" in ign
    has_xy = "x_m" in ign and "y_m" in ign
    has_perim = "perimeter" in ign
    if has_ll + has_xy + has_perim != 1:
        raise ConfigError("ignition needs exactly ONE of {lat, lon}, {x_m, y_m} or "
                          "{perimeter: path/to/polygon.geojson}")
    if has_perim and not resolve_path(ign["perimeter"]).exists():
        raise ConfigError(f"ignition.perimeter file not found: {ign['perimeter']}")

    wind = cfg["wind"]
    if "schedule" in wind:
        if "speed_ms" in wind or "direction_deg" in wind:
            raise ConfigError("wind needs EITHER speed_ms + direction_deg OR schedule, not both")
        sched = wind["schedule"]
        if not isinstance(sched, list) or not sched:
            raise ConfigError("wind.schedule must be a list of {t_hr, speed_ms, direction_deg}")
        for i, entry in enumerate(sched):
            if not isinstance(entry, dict) or set(entry) != {"t_hr", "speed_ms", "direction_deg"}:
                raise ConfigError(f"wind.schedule[{i}] needs exactly t_hr, speed_ms, direction_deg")
        times = [e["t_hr"] for e in sched]
        if any(b <= a for a, b in zip(times, times[1:])) or times[0] < 0:
            raise ConfigError("wind.schedule t_hr values must be >= 0 and increasing")
        speeds = [(e["speed_ms"], e["direction_deg"]) for e in sched]
    else:
        for key in ("speed_ms", "direction_deg"):
            if key not in wind:
                raise ConfigError(f"wind.{key} is required (or give wind.schedule)")
        speeds = [(wind["speed_ms"], wind["direction_deg"])]
    for speed, direction in speeds:
        if not 0 <= speed <= 30:
            raise ConfigError("wind speeds must be between 0 and 30 m/s")
        if not 0 <= direction <= 360:
            raise ConfigError("wind directions must be between 0 and 360")
    top = max(s for s, _ in speeds)
    if top > HIGH_WIND_WARN_MS:
        warnings.warn(
            f"wind speed {top} m/s > {HIGH_WIND_WARN_MS} m/s: runs this windy "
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
    lt = run.get("local_time")
    if lt is not None and (not isinstance(lt, dict) or set(lt) != {"name", "utc_offset_hr"}):
        raise ConfigError("run.local_time must be {name: CDT, utc_offset_hr: -5} (labels only)")

    md = cfg["fuel"].get("dead_fuel_moisture")
    if md is not None and not 0.01 <= md <= 0.40:
        raise ConfigError("fuel.dead_fuel_moisture must be a FRACTION between 0.01 and 0.40")
    if md is not None and md >= 0.15:
        warnings.warn(
            f"dead_fuel_moisture={md} is at/above the moisture of extinction of most grass "
            "fuels in fuels.csv (0.15): those fuels will not burn.")

    validate_fill_rules(cfg["fuel"].get("nonburnable_fill"))
    validate_spread_factors(cfg["fuel"].get("spread_factors"))


def validate_fill_rules(rules):
    """Check fuel.nonburnable_fill: a list of {codes, fill, max_width_m, spread_factor}."""
    if rules is None:
        return
    if not isinstance(rules, list):
        raise ConfigError("fuel.nonburnable_fill must be a list of rules (each starting with '- ')")
    burnable = fuels.burnable_codes()
    for i, rule in enumerate(rules):
        where = f"fuel.nonburnable_fill[{i}]"
        if not isinstance(rule, dict) or "codes" not in rule or "fill" not in rule:
            raise ConfigError(f"{where} needs 'codes' and 'fill'")
        unknown = set(rule) - {"codes", "fill", "max_width_m", "spread_factor"}
        if unknown:
            raise ConfigError(f"{where}: unknown key(s) {sorted(unknown)}")
        codes = rule["codes"]
        if not isinstance(codes, list) or not codes or not all(isinstance(c, int) for c in codes):
            raise ConfigError(f"{where}.codes must be a list of FBFM40 codes, e.g. [91, 93]")
        fill = rule["fill"]
        if fill != "neighbors" and fill not in burnable:
            raise ConfigError(f"{where}.fill must be 'neighbors' or a burnable fuel code "
                              f"in fbfm40_forefire.csv, got {fill!r}")
        width = rule.get("max_width_m")
        if width is not None and not (isinstance(width, (int, float)) and width > 0):
            raise ConfigError(f"{where}.max_width_m must be a positive number of meters or null")
        sf = rule.get("spread_factor")
        if sf is not None and not (isinstance(sf, (int, float)) and 0 < sf <= 1):
            raise ConfigError(f"{where}.spread_factor must be > 0 and <= 1 (1 = normal speed)")


def validate_spread_factors(factors):
    """Check fuel.spread_factors: {burnable FBFM40 code: factor}."""
    if factors is None:
        return
    if not isinstance(factors, dict) or not factors:
        raise ConfigError("fuel.spread_factors must be a mapping {fuel code: factor}, e.g. {101: 0.5}")
    burnable = fuels.burnable_codes()
    for code, f in factors.items():
        if not isinstance(code, int) or code not in burnable:
            raise ConfigError(f"fuel.spread_factors: {code!r} is not a burnable fuel code in "
                              "fbfm40_forefire.csv")
        if not (isinstance(f, (int, float)) and 0 < f <= 5):
            raise ConfigError(f"fuel.spread_factors[{code}] must be > 0 and <= 5, got {f!r}")
