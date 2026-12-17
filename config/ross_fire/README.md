# Ross fire low-level-jet (LLJ) substitution runs

**Hypothesis:** the Ross fire (Texas, ignited ~1:30 pm CDT 24 Aug 2026) blew up
overnight because momentum from the nocturnal low-level jet was mixed down to
the surface.

**Method (idealized):** ForeFire only uses one 10-m wind. For each hour, the
baseline run uses the surface wind; each other run substitutes the wind
*speed* from one level aloft, as if that level were mixed down to the fire.
The direction is held at that hour's **surface** direction, so speed is the
only thing that changes. Fuels, ignition, duration (5 h), fuel moisture (3 %)
and ForeFire settings are identical in every run.

## Winds

Read by eye from the DFW HRRR hodographs valid 06, 07, 08Z 25 Aug 2026
(about ±2–3 kt, ±5°). Checked against the 0–0.5 km and 0–1 km bulk wind
difference printed on the plots (within 1–3 kt).

| level | 06Z | 07Z | 08Z |
|---|---|---|---|
| surface | 6.9 m/s (13 kt) from 185° | 6.1 m/s (12 kt) from 191° | 6.3 m/s (12 kt) from 207° |
| 0.5 km | 17.9 m/s (35 kt) from 194° | 17.6 m/s (34 kt) from 201° | 19.0 m/s (37 kt) from 208° |
| 1 km | 15.0 m/s (29 kt) from 199° | 15.1 m/s (29 kt) from 207° | 17.3 m/s (34 kt) from 215° |
| 2 km | 5.2 m/s (10 kt) from 220° | 6.4 m/s (12 kt) from 216° | 4.7 m/s (9 kt) from 219° |
| 3 km (not run) | 5.6 m/s (11 kt) from 0° | 4.9 m/s (10 kt) from 4° | 8.2 m/s (16 kt) from 4° |

Runs use the speed from this table and the **surface** direction for the hour
(06Z: 185°, 07Z: 191°, 08Z: 207°).

## Files

`ross_<hour>_<level>.yaml`, with hour ∈ {06z, 07z, 08z} and level ∈ {sfc,
0p5km, 1km, 2km}. Twelve runs in all.

## No-roads variants

`ross_06z_sfc_noroads.yaml` and `ross_06z_0p5km_noroads.yaml` are identical to
their originals except `fuel.nonburnable_fill`: narrow (< 90 m) NB1 features,
i.e. roads, take the surrounding fuel, and NB3 agriculture becomes GR2
grass. Water and wider developed areas stay non-burnable. In the ross60
area this changes 112,113 road cells (77 % of NB1) and 22,741 farmland cells.

## Spread-factor test (`_psaf0p2`)

Every 06Z config (including the no-roads ones) has a `_psaf0p2` copy that is
identical except `forefire.propagationSpeedAdjustmentFactor: 0.2` (instead of
0.6), i.e. every spread rate is one third of the standard runs. Note that
`minSpeed` (0.009 m/s) is compared with the *adjusted* rate, so slow flanks
freeze sooner too.

## Start from the 10 pm perimeter (`_from10pm`)

The four standard 06Z runs again, but starting from a point at the northern
(head) edge of the 10 pm CDT 24 Aug perimeter (~10,000 acres, read off a
Watch Duty map): 32.857880, -98.349928. The fire reached ~50,000 acres by
6 am CDT 25 Aug. These use a LANDFIRE area shifted north:

```bash
ffkit-fetch --lat 33.0382 --lon -98.3178 --size-km 60 --email YOUR_EMAIL --tag ross60n
```

## Start from the 10 pm perimeter polygon (`_perim10pm`)

`perimeter_10pm_estimate.geojson` is the 10 pm CDT 24 Aug perimeter traced
from a Watch Duty screenshot and fitted to LANDFIRE water by scale and offset
(84 % of the screenshot's river pixels within 30 m of LANDFIRE water). It is
~12 km N–S, ~2,700 ha (6,700 acres; the screenshot label said 10,000 acres).
The bottom tip was hidden under the map icon and is estimated.
`perimeter_10pm_estimate.png` shows the fit.

`ross_06z_0p5km_perim10pm_noroads_psaf0p2.yaml` starts from that polygon
(`ignition: perimeter:`) on a 66 km area that contains all of it:

```bash
ffkit-fetch --lat 33.015 --lon -98.32 --size-km 66 --email YOUR_EMAIL --tag ross66p
```

## Chained 08Z run

`perimeter_08z_from_06z_0p5km_run.geojson` is the final (t = 5 h, ~3 am CDT =
08Z) perimeter of `ross_06z_0p5km_perim10pm_noroads_psaf0p2`, copied from
that case's `output/perimeters.geojson` (~18,300 ha).
`ross_08z_0p5km_from06zrun_noroads_psaf0p2_3h.yaml` continues from it for 3 h
with the 08Z 0.5 km wind speed (19.0 m/s) from the 08Z surface direction
(207°), no roads, factor 0.2, on ross66p. If the 06Z run is re-run with
different settings, copy its new final perimeter again.

The same pair WITH roads (no `nonburnable_fill`):
`ross_06z_0p5km_perim10pm_psaf0p2.yaml`, then
`ross_08z_0p5km_from06zrun_psaf0p2_3h.yaml`, linked by
`perimeter_08z_from_06z_0p5km_roads_run.geojson`, which you create after the
06Z run with:

```bash
python tools/final_perimeter.py ross_06z_0p5km_perim10pm_psaf0p2 config/ross_fire/perimeter_08z_from_06z_0p5km_roads_run.geojson
```

## 8-hour wind-mixing sweep (10 pm -> 6 am)

How much of the low-level jet has to mix down to explain the growth from the
10 pm perimeter to ~50,000 acres at 6 am? `ross_8h_alpha_sweep.yaml` runs
`ross_8h_alpha_base.yaml` (10 pm perimeter, roads kept, factor 0.2, 8 h,
ross66p) for alpha = 0, 0.1, ... 1 with an hourly wind

    wind(t) = surface(t) + alpha * (0.5 km(t) - surface(t))     (in u, v)

using the 06, 07, 08Z hodographs (held before 06Z and after 08Z). Each run
is scored against `perimeter_6am_fox4_adjusted.geojson` and the 50,000-acre
size. That perimeter was traced from a FOX 4 graphic (`perimeter_6am_fox4.geojson`:
perspective fit to 7 town labels + the start-of-fire marker, RMS ~0.8 km,
~49,400 acres), then rotated 4.3° counter-clockwise and stretched ×1.05 so its
southern tip and easternmost point match the NIFC final perimeter's
(~54,500 acres; 92 % inside the final perimeter vs 86 % before).

```bash
python -m ffkit.sweep config/ross_fire/ross_8h_alpha_sweep.yaml
```

Results: `cases/ross_8h_alpha_sweep/` (`sweep_results.csv`, `sweep_results.png`,
one folder per alpha with its map and `log.txt`).

**No-roads version:** `ross_8h_alpha_sweep_noroads.yaml` (base
`ross_8h_alpha_base_noroads.yaml`) is identical except that narrow NB1
(roads) take the surrounding fuel and NB3 (farmland) becomes GR2 grass, the
same `nonburnable_fill` rules as the other `_noroads` runs. Results go to
`cases/ross_8h_alpha_sweep_noroads/`.

```bash
python -m ffkit.sweep config/ross_fire/ross_8h_alpha_sweep_noroads.yaml
```

**Spread factor 0.6:** `ross_8h_alpha_sweep_psaf0p6.yaml` and
`ross_8h_alpha_sweep_noroads_psaf0p6.yaml` (bases `*_psaf0p6.yaml`) repeat the
two sweeps with `propagationSpeedAdjustmentFactor: 0.6`. Fire spreads ~3x
faster, so higher alphas reach the north edge of the ross66p map before 6 am
and stop (`FAILED`); the sweep leaves runs that did not finish out of its
best-alpha picks and chart.

## Best run (`ross_best_a0p7.yaml`)

The one Ross run to show: 10 pm CDT 24 Aug -> 6 am CDT 25 Aug (8 h) from the
10 pm perimeter, alpha = 0.7, spread factor 0.2, 5-minute outputs. It uses the
non-burnable treatment of the Smokehouse Creek run in forefire-wofs:
non-burnable cells burn as a slowed copy of a burnable fuel (heat content x
f), farmland -> GR2 grass x 0.5, roads and towns, narrow (< 90 m) bare ground
and narrow creeks -> the surrounding fuel x 0.1, lakes stay walls. These
stack with the spread factor (a road through grass: 0.2 x 0.1 = 0.02 x the
plain Rothermel rate). Maps: `plot.spread_maps` (hourly spread maps and
`spread_animation.gif` on a Census background) with the adjusted 6 am
perimeter as the overlay.

alpha was chosen from three candidates run with exactly these settings (in
forefire-wofs, where the wind schedule is swapped in every 5 minutes rather
than stored in data.nc, so this kit's numbers can differ slightly), scored
against the adjusted 6 am perimeter (~54,500 ac) and the reported ~50,000 ac:

| alpha | acres at 6 am | vs 50,000 | % of 6 am area burned | % of run inside 6 am perimeter | Jaccard | head run |
|---|---|---|---|---|---|---|
| 0.6 | 50,615 | +1% | 79% | 85% | 0.69 | 15.1 km |
| **0.7** | **58,130** | +16% | 86% | 81% | **0.71** | 17.0 km |
| 0.8 | 66,101 | +32% | 92% | 76% | 0.71 | 19.2 km |

alpha = 0.7 ties 0.8 for the best shape, is ~7 % larger than the 6 am
perimeter itself, and puts less area outside it; 0.6 matches the reported
size but falls short of the north end.

```bash
python -m ffkit.basemap --landfire data/landfire_ross66p/landfire_aoi.tif --tag ross   # once
ffkit-all config/ross_fire/ross_best_a0p7.yaml
python -m ffkit.score config/ross_fire/ross_best_a0p7.yaml --target-acres 50000
```

## How to run

```bash
conda activate ffkit
cd ~/forefire-student-kit

# once: download the 60 x 60 km LANDFIRE area (centred ~20 km N, 8 km E of ignition)
ffkit-fetch --lat 32.9400 --lon -98.2568 --size-km 60 --email YOUR_EMAIL --tag ross60

# one run
ffkit-all config/ross_fire/ross_07z_sfc.yaml

# all twelve
for f in config/ross_fire/ross_*.yaml; do ffkit-all "$f"; done
```

Outputs go to `cases/ross_<hour>_<level>/output/` (`fire_map.png`,
`perimeter_t*.geojson`, `run_summary.json`).

## Caveats

- The 0.5 km and 1 km speeds (15–19 m/s) are above the ~12.5 m/s where
  ForeFire has hung or failed on the example setup (docs/06, issue 5). The
  config loader will warn. `timeout_s: 900` stops a hung run; perimeters saved
  before a failure are kept.
- Substituting a level's wind assumes full downward mixing. There is no
  fire–atmosphere coupling, spotting or crown fire in this kit.
- The hodographs are for DFW (~110 km east of the ignition), so the winds are
  representative, not site-specific.

## HRRR wind profiles (03-11Z)

Real HRRR analysis profiles at DFW and the fire site (nearest grid points
32.894,-97.026 and 32.757,-98.336), every hour 03Z-11Z (10 pm-6 am CDT),
made with `tools/hrrr/`:

- `hrrr_profiles_native_03-11z.csv`: the 10 m wind + HRRR native levels 1-25
  (real model levels: ~11, 42, 95, 182, 310, 476, 675, 901 m, ...).
- `hrrr_profiles_10m_03-11z.csv`: the same interpolated (linear in u/v) every
  10 m from 10 to 3,000 m above ground.
- `hrrr_profiles_03-11z.png`: speed and direction profiles.

At DFW 06-08Z they agree with the hodograph readings within ~1 m/s and 6
degrees at 0.5, 1 and 2 km, but HRRR's true 10 m wind is weaker (4.2-5.7 vs
6.1-6.9 m/s): the hodograph "surface" point is not the 10 m wind.
