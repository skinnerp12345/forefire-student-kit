# 4. Config file reference

A run is described by one YAML file. Start from `config/example_run.yaml`.
Any key you leave out takes the default shown here. Values are checked when
the file is loaded (`ffkit/config.py`); invalid values stop the run with a
message naming the key.

YAML basics: `key: value`, indentation (spaces, not tabs) marks nesting, and
`#` starts a comment.

## Top level

| key | required | type | meaning |
|---|---|---|---|
| `case_name` | yes | text | Output folder name: `cases/<case_name>/`. Letters, digits, `_` and `-` only. Reusing a name overwrites that case. |
| `landfire_tif` | yes | path | 8-band LANDFIRE GeoTIFF. Relative paths are relative to the repo root. |
| `ignition` | yes | mapping | Where the fire starts. See below. |
| `wind` | yes | mapping | Constant wind. See below. |
| `run` | no | mapping | Duration and output timing. |
| `fuel` | no | mapping | Fuel moisture. |
| `forefire` | no | mapping | Model parameters ([05_forefire_parameters.md](05_forefire_parameters.md)). |

## `ignition`

Give **one** of these two forms:

| form | keys | units | notes |
|---|---|---|---|
| geographic | `lat`, `lon` | degrees, WGS84 | West longitudes are negative (New Mexico ≈ −104). Converted with the raster's true map projection. |
| local | `x_m`, `y_m` | meters | Distance east/north of the raster's SW corner; must be strictly inside `0 < x < Lx`, `0 < y < Ly`. |

The fire starts as a tiny circle at this point at t = 0. Ignitions on
non-burnable cells (water, urban, bare ground) don't spread.

## `wind`

| key | default | range | meaning |
|---|---|---|---|
| `speed_ms` | (required) | 0–30 | 10-m wind speed, m/s. A warning is printed above 12.5 m/s: runs that windy have failed before ([issue 5](06_known_issues.md#issue-5-forefire-can-hang-forever)). |
| `direction_deg` | (required) | 0–360 | Direction the wind blows **FROM**, clockwise from north (270 = west wind, which pushes the fire east). |

The wind is the same everywhere and constant in time.

## `run`

| key | default | range | meaning |
|---|---|---|---|
| `duration_hr` | 5 | (0, 24] | Simulated time after ignition. |
| `output_interval_min` | 30 | must divide the duration evenly | How often a perimeter is saved. |
| `start_time_utc` | `"2026-05-17T22:00:00Z"` | ISO 8601, quoted | Clock time of ignition. Only labels the output (`valid_at` in ForeFire's GeoJSON); it does **not** affect the physics, since there is no diurnal cycle. |
| `timeout_s` | 120 | > 0 | Real (wall-clock) seconds before a stuck ForeFire is stopped. A healthy 5-h run on the example takes 5–25 s. Raise it for long runs or large domains. |

## `fuel`

| key | default | range | meaning |
|---|---|---|---|
| `dead_fuel_moisture` | 0.03 | 0.01–0.40 | Dead fine-fuel moisture as a **fraction** of dry weight (0.03 = 3 %). Overrides the `Md` column for every burnable fuel. A warning is printed at ≥ 0.15, the moisture of extinction of most grass models; above it they stop burning. Set it to `null` to keep the table's own values. |

Rough guide to dead fuel moisture: 2–4 % is critically dry (red-flag
afternoon), 6–8 % is moderate, and ≥ 12 % means fire barely spreads in grass.

Changing `dead_fuel_moisture`, `start_time_utc` or `duration_hr` requires
`ffkit-build` again.

## `forefire`

Numerical and physics settings, passed straight to ForeFire. Defaults:

```yaml
forefire:
  perimeterResolution: 10
  spatialIncrement: 3
  propagationSpeedAdjustmentFactor: 0.6
  windReductionFactor: 0.4
  minSpeed: 0.009
```

Meanings, units and the consequences of changing them are in
[05_forefire_parameters.md](05_forefire_parameters.md). Any other ForeFire
numeric parameter can be added here too; it is passed through with
`setDouble`.

## Complete minimal example

```yaml
case_name: west_wind_test
landfire_tif: data/example_landfire/landfire_aoi.tif
ignition: {lat: 35.10, lon: -104.12}
wind: {speed_ms: 8, direction_deg: 270}
```

Everything else takes its default value.
