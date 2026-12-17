# 6. Known issues and how the kit handles them

ForeFire is research software. These six problems were each found the hard
way and confirmed by reading ForeFire's C++ source and by testing. The kit
works around all of them. **Read this before changing `ffkit/worker.py`,
`runner.py` or `case_builder.py`**, because the workarounds there are easy to
"simplify" away by accident.

Source references are to `external/forefire/src/` at the pinned commit
`0c0fa26`.

---

## Issue 1: the wind `trigger` command does nothing

**Symptom.** ForeFire's documented way to set wind,
`trigger[wind;loc=(x,y,0);vel=(u,v,0)]`, runs without error, but the fire
grows as a circle and ignores the wind completely.

**Cause.** That command sets internal layers called `PwindULayer` and
`PwindVLayer`. The Rothermel model reads its wind from `windU`/`windV`
(through `DataBroker::getNormalWind()`), which the command never touches.

**Kit's handling.** `worker.py` sets the wind as plain parameters:
`ff.setDouble("windU", u)` and `ff.setDouble("windV", v)`. `ffkit-check`
fails if the fire doesn't move downwind, so this bug can't come back
unnoticed.

## Issue 2: igniting by lon/lat creates no fire

**Symptom.** `startFire[lonlat=(lon,lat,0);t=0]` produces a fire front with
zero markers. The output is empty from the first step.

**Kit's handling.** `worker.py` always ignites with **local meters**,
`startFire[loc=(x,y,0);t=0]`. If you give the ignition as lat/lon in the
config, `geo.py` converts it to local meters first, using the raster's
true map projection.

## Issue 3: two ForeFire objects in one Python process share state

**Symptom.** Creating several `pyforefire.ForeFire()` objects in one
Python process, for example a loop over 19 different wind scenarios,
produced **byte-identical** output for every scenario despite very different
winds. There was no error message.

**Cause.** ForeFire keeps global ("singleton") state inside the C++
library, such as `SimulationParameters::GetInstance()`. A new Python
object doesn't get a fresh copy.

**Kit's handling.** Every ForeFire run happens in a **new operating-system
process** (`runner.py` launches `python -m ffkit.worker`). Never call
`pyforefire.ForeFire()` more than once per process. To run many scenarios,
call `ffkit.runner.run_case` in a loop; it starts a fresh process each time.

## Issue 4: the fire reaches the domain edge

**Symptom.** The run reports `FAILED@t=...(NaN)`. Perimeter files from that
time on contain `NaN` coordinates.

**Cause.** When a front marker moves outside the domain, the fuel and
elevation lookups aren't bounds-checked. They return NaN, which then spreads
to the whole front.

**Kit's handling.**
- Before running, `geo.edge_clearance_warning` estimates how far the fire
  could travel: 0.40 km/h per m/s of wind × duration, the fastest rate seen
  in the reference runs. It warns if the downwind edge is closer than that.
- The worker stops as soon as a NaN appears. Perimeters saved before the
  failure are kept and are valid.
- To fix it: move the ignition upwind, shorten `duration_hr`, or fetch a
  larger area.

## Issue 5: ForeFire can hang forever

**Symptom.** The run never finishes, using 100 % of a CPU core. Or the
front collapses to an empty perimeter, `FAILED@t=...(EMPTY)`.

**Cause.** This is not fully understood. Once the front has no markers left
(after NaN or collapse), further `goTo[]` calls can spin endlessly inside
ForeFire's event scheduler. Sometimes the hang starts *inside* a single
`goTo[]` call, before anything is written. In an 18-member ensemble (plus
its mean) at 10-m winds of 8.3–13.8 m/s, from the same ignition as the
example config, **6 of 19 runs failed or hung**:

| 10-m wind | runs | clean |
|---|---|---|
| < 11.1 m/s | 10 | 10 |
| 11.1–11.9 m/s | 5 | 3 (failed at 5 h: 11.15 and 11.63 m/s) |
| ≥ 12.6 m/s | 4 | 0 (failed at 3 h and 4 h; **hung** at 13.31 and 13.75 m/s) |

Some of the "failed" runs may simply have reached the domain edge (issue 4).
At these speeds the head fire runs 20–26 km in 5 h, which is about the
distance to the north edge.

**Kit's handling.**
- The worker stops calling `goTo[]` as soon as a step is NaN or empty.
- The runner kills the worker after `run.timeout_s` seconds (default 120;
  healthy runs take 5–25 s) and reports `TIMEOUT`. Steps already on disk are
  kept and summarised.
- The config loader warns when `wind.speed_ms > 12.5`.

## Issue 6: ForeFire looks for its input files in `$PWD`, then crashes

**Symptom.** The worker dies with exit code −11 (segmentation fault) and
prints `File /some/other/folder/./data.nc doesn't exist or no longer
available`.

**Cause.** ForeFire builds every input path as
`caseDirectory + "/" + ForeFireDataDirectory + "/" + file`, and
`caseDirectory` defaults to the **`PWD` environment variable**
(`SimulationParameters.cpp`, `getenv("PWD")`), not the process's real
working directory. A subprocess started with a different working directory
inherits the parent's `PWD`, so ForeFire looks in the wrong folder. When the
file isn't there, it segfaults instead of raising an error.

**Kit's handling.** `worker.py` sets `caseDirectory` explicitly to the
case folder's absolute path. This also explains why ForeFire scripts
sometimes "work from one folder but not another".

---

## Also worth knowing (not bugs, but surprising)

- **Coordinate frame: `SWx`/`SWy` must be 0.** ForeFire's local↔lon/lat
  conversion (`FFPoint::projectLon/projectLat`) adds `x / metersPerDegree`
  to the reference longitude **without subtracting the domain origin**.
  Writing true UTM coordinates (hundreds of km) into `SWx`/`SWy` puts the
  fire in the Arctic. `case_builder.py` always uses `SWx = SWy = 0`.
- **ForeFire's output lon/lat is approximate** (a linear stretch, up to
  371 m off in the example domain). Use `output/perimeters.geojson` for GIS
  work. See [07_outputs.md](07_outputs.md).
- **Slope works in both directions.** In `propagation/Rothermel.cpp` the
  slope factor is `5.275 β^-0.3 tan²(slope)`. Squaring drops the sign, so
  fire is pushed **downhill as much as uphill**. Standard Rothermel applies
  the slope effect only upslope. On the gentle example terrain (median slope
  2°) this hardly matters; in steep terrain it would.
- **Small input changes give ~1 % differences** in burned area
  ([05](05_forefire_parameters.md#sensitivity-how-much-do-small-changes-matter)).

## Issue 7: wind cannot be changed during a run

**Symptom.** Calling `ff.setDouble("windU", ...)` / `"windV"` between
`goTo[]` steps has no effect: the run is identical to one with the original
wind (tested: a west wind switched to a south wind after 30 min gave exactly
the same perimeter).

**Cause.** `loadData[]` turns the `windU`/`windV` parameters into constant
data layers once (`DataBroker.cpp`); the propagation model then reads only
those layers.

**Kit's handling.** A `wind.schedule` is written into `data.nc` as 4-D
(time, z, y, x) `windU`/`windV` variables, which ForeFire loads as
time-varying layers and reads at every step (`ffkit/wind.py`,
`schedule_layers`). Two quirks of those layers (`NCXYZTDataLayer.h`):

- The time interpolation inside each slice interval is reversed (it returns
  the next slice's value at the start of an interval). Slices are written
  every 5 minutes, so the error is at most the wind change over 5 minutes.
- The layer returns NaN in the outer half-cell of its grid. The grid uses
  ~1 km cells, so only the outer ~500 m of the domain is affected.

`tests/test_forefire_smoke.py::test_wind_schedule_turns_the_fire` checks
that a scheduled wind change really turns the fire.

## Issue 8: ForeFire occasionally crashes while merging fronts

**Symptom.** A run stops partway with a segmentation fault (signal 11; exit
code 139 from a shell). The last output reads like
`error getting numFN from ... FireNode[...loc=(0,0,0);...t=inf;state=final]`
and `last node from nowhere, returning no node in front - likely out of
physical domain`, even though the fire is far from the domain edge. Seen once
in 22 eight-hour runs: Ross fire sweep, factor 0.6, alpha 0.1, between 1.5 and 2 h.
Runs with alpha 0.0 and 0.2 were fine.

**Cause.** A bug in ForeFire's bookkeeping of front markers when parts of the
front merge or split. It depends on the exact numbers: rerunning the same case
crashes at the same place, but a tiny change to a numerical setting avoids it.
For the case above, `spatialIncrement` 3 -> 2.9 and `perimeterResolution`
10 -> 11 both finished cleanly and agreed within 1 % in final area (and with
the crashed run up to the crash); `minSpeed` 0.009 -> 0.0089 still crashed.

**Kit's handling.** `ffkit-run` no longer stops with an error: the summary gets
status `CRASHED(signal 11)` and keeps the perimeters saved before the crash
(`tests/test_runner.py`). `ffkit.sweep` retries a crashed run once with
`perimeterResolution` + 1 m and records that in the `note` column of
`sweep_results.csv`. For a single run, add the same 1 m to
`forefire.perimeterResolution` in its config and run it again.
