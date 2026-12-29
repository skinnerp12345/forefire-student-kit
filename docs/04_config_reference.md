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
| `case_name` | yes | text | Output folder name: `cases/<case_name>/`. Letters, digits, `_`, `-` and `.` only. Reusing a name overwrites that case. |
| `case_group` | no | text | Put the case in a subfolder: `cases/<case_group>/<case_name>/`. Used by the sweep tool; same characters as `case_name`. |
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
| perimeter | `perimeter` | path | A GeoJSON file holding ONE polygon in lon/lat (WGS84): an existing fire perimeter to start from. Relative paths are relative to the repo root. |

With a point, the fire starts as a tiny circle at that point at t = 0.
Ignitions on non-burnable cells (water, urban, bare ground) don't spread.

### Starting from a perimeter

```yaml
ignition:
  perimeter: config/ross_fire/perimeter_10pm_estimate.geojson
```

The polygon's outer ring (holes are ignored) becomes ForeFire's starting
front: it is projected to local meters, resampled to one marker every
2 × `perimeterResolution` (20 m), and put in **clockwise** order, which
ForeFire requires (a counter-clockwise front spreads inward and collapses).
Every part of the edge starts as an active front, including flanks that may
have gone out in reality. The whole polygon must lie inside the LANDFIRE
area, otherwise the run stops with an error.

In `run_summary.json`, `start_perimeter` records the file, starting area and
number of markers; each step adds `area_growth_ha` (area minus the starting
area); and `head_run_km` / `max_dist_km` are measured from the starting
perimeter's most downwind point (stored as `ignition`). The fire map draws
the starting perimeter in grey.

## `wind`

| key | default | range | meaning |
|---|---|---|---|
| `speed_ms` | (required) | 0–30 | 10-m wind speed, m/s. A warning is printed above 12.5 m/s: runs that windy have failed before ([issue 5](06_known_issues.md#issue-5-forefire-can-hang-forever)). |
| `direction_deg` | (required) | 0–360 | Direction the wind blows **FROM**, clockwise from north (270 = west wind, which pushes the fire east). |

The wind is the same everywhere. It is constant in time unless you give a
schedule instead of `speed_ms` / `direction_deg`:

```yaml
wind:
  schedule:                 # t_hr = hours since the start of the run
    - {t_hr: 3, speed_ms: 6.9, direction_deg: 185}
    - {t_hr: 4, speed_ms: 6.1, direction_deg: 191}
    - {t_hr: 5, speed_ms: 6.3, direction_deg: 207}
```

Between entries the wind changes linearly in u and v (so the direction turns
the short way and speed and direction change together); before the first
entry and after the last it is held constant. The schedule is written into
`data.nc` by `ffkit-build` as time-varying `windU`/`windV` layers in 5-minute
slices, because ForeFire ignores `windU`/`windV` changes made during a run
([issue 7](06_known_issues.md#issue-7-wind-cannot-be-changed-during-a-run)).
The fire map of a scheduled run has a table at the bottom with the wind at
every whole hour (speed in m/s and kt, direction, and whether that hour is a
schedule entry or held). `run_summary.json` stores the schedule, and its `speed_ms` /
`direction_deg` / `u_ms` / `v_ms` are the time-mean wind, which is also the
"downwind" direction for `head_run_km`.

**`wind.blend`** builds the schedule for you from two schedules with the same
`t_hr` values, e.g. the surface wind and the low-level jet:

```yaml
wind:
  blend:
    alpha: 0.7              # 0 = all `low`, 1 = all `high`
    low:  [{t_hr: 3, speed_ms: 6.9, direction_deg: 185}, {t_hr: 5, speed_ms: 6.3, direction_deg: 207}]
    high: [{t_hr: 3, speed_ms: 17.9, direction_deg: 194}, {t_hr: 5, speed_ms: 19.0, direction_deg: 208}]
```

Each entry becomes `low + alpha × (high − low)` in u and v, exactly what
`ffkit.sweep` does for one alpha (use it to rerun a sweep's best member on
its own). Give `blend` INSTEAD of `schedule` or `speed_ms`/`direction_deg`.

## `run`

| key | default | range | meaning |
|---|---|---|---|
| `duration_hr` | 5 | (0, 24] | Simulated time after ignition. |
| `output_interval_min` | 30 | must divide the duration evenly | How often a perimeter is saved. |
| `start_time_utc` | `"2026-05-17T22:00:00Z"` | ISO 8601, quoted | Clock time of ignition. Only labels the output (`valid_at` in ForeFire's GeoJSON); it does **not** affect the physics, since there is no diurnal cycle. |
| `timeout_s` | 120 | > 0 | Real (wall-clock) seconds before a stuck ForeFire is stopped. A healthy 5-h run on the example takes 5–25 s. Raise it for long runs or large domains. |
| `local_time` | `null` | `{name: CDT, utc_offset_hr: -5}` | Optional. Adds local clock times to the wind table on maps of runs with a `wind.schedule`. Labels only. |

## `fuel`

| key | default | range | meaning |
|---|---|---|---|
| `dead_fuel_moisture` | 0.03 | 0.01–0.40 | Dead fine-fuel moisture as a **fraction** of dry weight (0.03 = 3 %). Overrides the `Md` column for every burnable fuel. A warning is printed at ≥ 0.15, the moisture of extinction of most grass models; above it they stop burning. Set it to `null` to keep the table's own values. |
| `nonburnable_fill` | `null` (off) | list of rules | Replace non-burnable cells in **this case's** fuel grid. See below. |
| `spread_factors` | `null` (off) | `{code: f}`, 0 < f ≤ 5 | Scale a fuel type's spread rate everywhere it occurs (its heat content × f). See "Slower fuels" below. |

Rough guide to dead fuel moisture: 2–4 % is critically dry (red-flag
afternoon), 6–8 % is moderate, and ≥ 12 % means fire barely spreads in grass.

Changing `dead_fuel_moisture`, `nonburnable_fill`, `spread_factors`, `start_time_utc` or
`duration_hr` requires `ffkit-build` again.

### `fuel.nonburnable_fill`

LANDFIRE marks roads as NB1 (91, urban/developed), and farmland as NB3 (93).
Both stop the fire completely, because this kit has no spotting. This option
replaces them in the fuel grid of one case only; the LANDFIRE file and the
fuel tables are not changed. Rules are applied in order:

```yaml
fuel:
  nonburnable_fill:
    - codes: [93]            # agriculture -> GR2 grass
      fill: 102
    - codes: [91]            # roads only: features narrower than 90 m
      max_width_m: 90
      fill: neighbors
```

| key | meaning |
|---|---|
| `codes` | list of FBFM40 codes to replace |
| `fill` | `neighbors`: each cell takes the most common burnable fuel among its 8 neighbours, working inward. Or a burnable code from `fbfm40_forefire.csv`, e.g. `102`. |
| `max_width_m` | optional. Only replace the parts of features narrower than this (a morphological opening with a square of this width, rounded to an odd number of cells). Roads go; towns and lakes stay. Leave out to replace every cell. |
| `spread_factor` | optional, 0 < f ≤ 1. The replaced cells burn at f × the speed of their new fuel, instead of normally. Use it to let fire cross roads, towns or creeks **slowly** rather than freely: ForeFire has no embers or spotting, so a non-burnable cell is otherwise a wall. |

### Slower fuels: `spread_factor` and `fuel.spread_factors`

ForeFire's Rothermel spread rate is proportional to a fuel's heat content
(`DeltaH`), so a copy of a fuel row with `DeltaH` × f spreads at f × the
speed. `fuel.spread_factors: {code: f}` scales a fuel type everywhere it
occurs. A rule's `spread_factor` gives the cells THAT rule replaced
"slowed copy" codes (600, 601, ...: a copy of the base fuel with `DeltaH`
× f), so the same fuel elsewhere is unaffected. Both only change the case's
own `fuels.csv`.

```yaml
fuel:
  nonburnable_fill:
    - codes: [93]              # farmland -> GR2 grass at half speed
      fill: 102
      spread_factor: 0.5
    - codes: [91]              # roads AND towns -> surrounding fuel at 0.1x
      fill: neighbors
      spread_factor: 0.1
    - codes: [98]              # creeks / narrow rivers at 0.1x; lakes stay walls
      max_width_m: 90
      fill: neighbors
      spread_factor: 0.1
```

Things to know:
- Light grasses in strong wind slow a little more than f: with
  `windReductionFactor` < 1, Rothermel caps the wind effect at
  96.81 I_R^(1/3), and I_R falls with `DeltaH`.
- A strongly slowed strip can stop slow flanks for good: a front point
  slower than `minSpeed` freezes ([05](05_forefire_parameters.md)), while a
  fast head crosses a thin strip in minutes. Roads need a very small factor
  (~0.01–0.05) to hold a head fire.
- The factors are tuning values, not measurements: report them.

`ffkit-build` prints how many cells each rule changed. Cells with no burnable
neighbour at all (e.g. a causeway between two lakes) are left unchanged. The
fire map shows the replaced fuels, and `run_summary.json` records the rules.

## `plot`

Spread maps (`ffkit/spreadmap.py`): appearance only, never changes the fire.
The classic `fire_map.png` is always made; these are extra.

| key | default | meaning |
|---|---|---|
| `spread_maps` | `false` | `true`: `ffkit-all` / `ffkit-plot` also write `t{H}h_spread.png` every whole hour and `spread_animation.gif` ([07](07_outputs.md#spread-maps)). |
| `background` | `basemap` | `basemap` (Census state/county lines, towns, roads, lakes and streams, with a scale bar and a locator map; needs `basemap_dir`), `fuels` (LANDFIRE fuel colours) or `none`. |
| `basemap_dir` | `null` | Folder made once (needs internet) with `python -m ffkit.basemap --landfire <landfire_tif> --tag <tag>`, e.g. `data/basemap/<tag>`. |
| `reference_perimeter` | `null` | A polygon file (GeoJSON, lon/lat) drawn on every map as a wide pale band, e.g. an observed perimeter; `reference_label` names it in the legend. `python -m ffkit.score` scores the run against it. |
| `spread_scale` | `fixed` | `fixed`: the same km/h colour scale on every map; `percentile`: rank within each perimeter (red = its fastest points). |
| `spread_max_kmh` | 3 | `fixed` scale: full red at this local spread rate or faster. |
| `animation` | `true` | Also write `spread_animation.gif` (one frame per output step). Use a short `run.output_interval_min` (e.g. 5). |
| `animation_frame_ms` | 150 | Time per GIF frame (the last frame is held 2 s). |
| `wind_barbs`, `barb_spacing_km` | `true`, 5 | Wind barbs (the wind at that time), one about every this many km. |
| `title` | `null` | Bold first line of every title (default: `case_name`). Below it come `subtitle`, the time (since the start, UTC and `run.local_time`) and the run's parameters (spread factor, dead fuel moisture, which non-burnables burn slowed and how much). |
| `subtitle` | `null` | Optional second title line, e.g. how the wind was made. |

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
