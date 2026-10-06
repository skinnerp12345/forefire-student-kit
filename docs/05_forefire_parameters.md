# 5. ForeFire parameters

These live under `forefire:` in the config. The defaults were the settings
that ran reliably in the project this kit came from: a 30 m LANDFIRE grid,
grass fuels, 10-m winds of 8–14 m/s and 5-h runs. Source-file references
are to `external/forefire/src/`.

Fixed settings (set in `ffkit/worker.py`, not configurable):
`propagationModel = Rothermel`, `dumpMode = geojson`,
`fuelsTableFile = fuels.csv`.

## `windReductionFactor` = 0.4  (ForeFire default 0.4)

Multiplies the 10-m wind to get the **midflame** wind that Rothermel's
formula expects (`propagation/Rothermel.cpp`, `normal_wind *=
windReductionFactor`). Typical values: 0.4–0.5 for open, unsheltered grass
and shrub; 0.1–0.3 under a forest canopy.

Side effect: any value below 1 also switches on a **wind limit**: the
effective wind is capped at `96.81 × I_R^(1/3)` ft/min, where I_R is the
reaction intensity (Andrews, Cruz & Rothermel 2013,
doi:10.1071/WF12122). At very high winds spread therefore stops increasing.

## `propagationSpeedAdjustmentFactor` = 0.6  (ForeFire default 1)

A plain multiplier on every computed spread rate (`FireDomain.cpp`,
`getSpeedForNode(...) * propagationSpeedAdjustmentFactor`). With 0.6, every
spread rate is 40 % lower than raw Rothermel.

**Caveat:** 0.6 was carried over from the original project's known-good
settings. It has **not** been calibrated against observed fires for these
fuels. Treat it as a tuning knob, and state its value when you report
results. Spread distance scales roughly linearly with it.

## `perimeterResolution` = 10 m  (ForeFire default 40)

The target spacing between neighbouring markers on the fire front. Where
markers spread farther apart than this, ForeFire inserts new ones. Smaller
values give a more detailed perimeter (more vertices) but run slower. 10 m is
a third of the 30 m fuel cell, so the front "sees" every fuel cell.

## `spatialIncrement` = 3 m  (ForeFire default 2)

How far each marker moves per update. Its time step is
`spatialIncrement / speed`, so a marker spreading at 1 m/s updates every
3 s. ForeFire prints a warning if `spatialIncrement / perimeterResolution >
0.3` (`FireDomain.cpp`); the defaults sit exactly at 0.3. If you lower
`perimeterResolution`, lower `spatialIncrement` in proportion.

## `minSpeed` = 0.009 m/s  (ForeFire default 0.005)

A marker whose spread rate falls to or below this (0.009 m/s ≈ 32 m/h) is
frozen permanently (`FireNode.cpp`, `setState(final)`). This stops ForeFire
wasting time on parts of the front that have effectively stopped, such as a
backing fire or the edge of a non-burnable patch.

Raising it makes runs faster but stops slow flanks earlier, so burned area
is smaller. Lowering it toward 0 makes slow edges keep creeping, and runs
get slower.

## Sensitivity: how much do small changes matter?

The front tracker is sensitive to tiny input changes. When the wind changed
by 3 × 10⁻⁶ m/s and the ignition moved by 3 cm, burned area changed by up to
±1.0 % and head run by up to 0.1 km. Running the same inputs on an Intel and
an Apple Silicon Mac gave differences of the same size: 0.88 % area, 0.11 km
head run. Identical inputs on the same machine give **bit-identical** results.

So **differences of about 1–2 % in area between two runs are noise**, not
signal. Don't interpret them physically.

## Changing parameters: checklist

1. Change one parameter at a time, and record its value in your notes.
   `run_summary.json` stores all of them.
2. Re-run the example config and look at `ffkit-compare` against the
   reference. This tells you the size of the effect on a known case.
3. If you lower `perimeterResolution`, keep `spatialIncrement ≤ 0.3 ×
   perimeterResolution`, and expect longer run times; raise `run.timeout_s`.
