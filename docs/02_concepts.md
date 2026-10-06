# 2. Concepts

This page covers the background needed to use the kit sensibly. No prior
fire-modelling knowledge is assumed.

## 2.1 What ForeFire does

ForeFire is a **front-tracking** fire-spread model. It does not simulate
flames or burning cells. It tracks only the **fire perimeter**: a closed
polygon made of points called **markers** (or "nodes"). At each step:

1. For every marker, ForeFire looks up the local fuel, slope and wind.
2. A **rate-of-spread (ROS) model** turns those into a speed (m/s) at which
   the fire edge moves outward, perpendicular to the front at that point.
3. Each marker moves outward by a small distance. Markers are added where
   they spread apart and removed where they bunch up.

The output is the perimeter polygon at the times you ask for. Everything
inside it has burned.

This kit uses ForeFire's **Rothermel** ROS model (`propagationModel =
Rothermel`). This is the classic U.S. surface-fire model (Rothermel 1972),
also used in BehavePlus, FARSITE and FlamMap. Roughly:

```
R = R0 × (1 + φ_wind + φ_slope)
```

- `R0` is the no-wind, no-slope spread rate. It depends on fuel load,
  particle size, fuel-bed depth and **fuel moisture**.
- `φ_wind` grows with the **wind component pushing across the front** at that
  point. That is why the head of the fire, where it runs with the wind,
  moves fastest, and the back barely moves.
- `φ_slope` grows with the square of the terrain slope.

Rothermel models **surface fire only**: grass, shrubs and litter. There is
no crown fire and no spotting (embers starting new fires ahead of the front).

## 2.2 Fuels: the 40 Scott & Burgan fuel models (FBFM40)

Real vegetation is grouped into **standard fuel models**. Each describes a
typical fuel bed: how much fine dead material there is, how deep the bed is,
and how fine the particles are. The U.S. standard is the set of **40 fuel
models of Scott & Burgan (2005)**, "FBFM40". Each has a code and a short
name:

| code range | family | examples |
|---|---|---|
| 91–99 | NB: non-burnable | 91 urban, 93 agriculture, 98 water, 99 bare ground |
| 101–109 | GR: grass | 101 GR1 short sparse grass, 102 GR2 low-load grass |
| 121–124 | GS: grass-shrub | 122 GS2 moderate-load grass-shrub |
| 141–149 | SH: shrub | 147 SH7 very high-load shrub |
| 161–165 | TU: timber understory | 161 TU1 |
| 181–189 | TL: timber litter | 188 TL8 long-needle litter |
| 201–204 | SB: slash/blowdown | |

ForeFire needs physical numbers for each code, not just names.
`fuel_tables/fbfm40_forefire.csv` has one row per code. Only **7 columns** are
actually used by the Rothermel model:

| column | meaning | unit |
|---|---|---|
| `Rhod` | oven-dry particle density | kg/m³ |
| `Md` | **dead fuel moisture content** (fraction of dry weight) | – |
| `sd` | surface-area-to-volume ratio of dead fine fuel | 1/m |
| `e` | fuel-bed depth (0 = non-burnable) | m |
| `Sigmad` | total fuel load (fully cured) | kg/m² |
| `DeltaH` | heat content | J/kg |
| `me` | moisture of extinction (above this moisture, no spread) | – |

[fuel_tables/README.md](../fuel_tables/README.md) shows how each value was
converted from the Scott & Burgan tables. Two important assumptions:

- **Fully cured:** all live herbaceous and woody fuel is counted as dead fuel,
  because ForeFire's Rothermel code has no live-fuel moisture term.
- **Dead fuel moisture defaults to 3 %**, which is very dry. This is set by
  `fuel.dead_fuel_moisture` in the config. It is a weather-driven quantity,
  not a fuel property.

## 2.3 LANDFIRE

[LANDFIRE](https://landfire.gov) is a U.S. federal program that maps
vegetation, fuels and terrain for the whole country on a **30 m grid**. The
kit uses an 8-layer ("8-band") GeoTIFF, as produced by the LANDFIRE Product
Service (LFPS):

| band | layer | used by ForeFire? |
|---|---|---|
| 1 | Elev: elevation (m) | **yes**, gives slope |
| 2 | SlpD: slope (degrees) | no (ForeFire computes slope from elevation) |
| 3 | Asp: aspect | no |
| 4 | **FBFM40: fuel model code** | **yes** |
| 5 | CC: canopy cover | no |
| 6 | CH: canopy height | no |
| 7 | CBH: canopy base height | no |
| 8 | CBD: canopy bulk density | no |

Bands 2, 3 and 5–8 aren't used yet. They're downloaded so the data are
ready for future crown-fire work.

**The bundled example** (`data/example_landfire/landfire_aoi.tif`) is a
25.5 × 25.0 km area centred at 35.10 °N, 104.03 °W in east-central New Mexico.
It is 834 × 851 cells in UTM zone 13N (EPSG:32613), with elevation
1255–1693 m and a median slope of 2° (95th percentile 16°). Fuels:

| fuel | share of area |
|---|---|
| 102 GR2 low-load grass | 72.4 % |
| 122 GS2 moderate grass-shrub | 15.3 % |
| 101 GR1 short sparse grass | 11.3 % |
| all non-burnable (91, 93, 98, 99) | 0.8 % |
| 8 other codes | 0.1 % combined |

## 2.4 Coordinate frames

Three coordinate systems are in play. Mixing them up is the most common way
to put a fire in the wrong place.

```
                                 (Lx, Ly)
   ┌───────────────────────────────┐   N edge
   │                               │
   │       ★ ignition (x, y)       │   LOCAL frame: meters from the SW corner
   │                               │   x = east, y = north, 0 ≤ x ≤ Lx, 0 ≤ y ≤ Ly
   │                               │
   └───────────────────────────────┘   S edge
 (0, 0) = SW corner of the LANDFIRE raster
```

1. **Projected (UTM) meters.** The GeoTIFF's own coordinates, e.g.
   x ≈ 580,000 m, y ≈ 3,870,000 m in UTM 13N.
2. **Local domain meters.** This is what ForeFire computes in. It is the UTM
   coordinate minus the raster's south-west corner, so the domain runs from
   (0, 0) to (Lx, Ly). Ignition `x_m`/`y_m` in the config are in this frame.
3. **Longitude/latitude (WGS84).** ForeFire writes its output perimeters in
   lon/lat. Ignition `lat`/`lon` in the config are in this frame, and the kit
   converts them to local meters for you (`ffkit/geo.py`).

ForeFire converts local meters to lon/lat with a **simple linear stretch**
over the bounding box stored in `data.nc`. It is not a true map projection.
Over the 25 km example domain it differs from the true UTM projection by
**105 m on average and up to 371 m** near the corners, because UTM grid lines
are not exactly aligned with lines of longitude. The kit deals with this as
follows:

- To read ForeFire's output back into local meters, it applies the exact
  inverse of ForeFire's own stretch (`geo.forefire_lonlat_to_local`), so the
  fire lands precisely where ForeFire computed it. Plots and metrics all use
  the local frame.
- For use in a GIS (QGIS, ArcGIS, Google Earth), `ffkit-run` also writes
  `output/perimeters.geojson` with **correctly projected** lon/lat. Use that
  file, not ForeFire's raw `perimeter_t*.geojson`, whenever real-world
  position matters.

## 2.5 Wind

The config describes wind the way meteorologists do:

- `speed_ms`: wind speed at **10 m above ground**, in m/s. This is the
  standard height for weather-station and weather-model wind.
- `direction_deg`: the direction the wind blows **FROM**, in degrees clockwise
  from north. A "west wind" (270°) blows from the west **toward the east**,
  so the fire runs east.

| direction_deg | wind from | fire runs toward |
|---|---|---|
| 0 / 360 | north | south |
| 90 | east | west |
| 180 | south | north |
| 225 | south-west | north-east |
| 270 | west | east |

Internally this becomes `u` (eastward) and `v` (northward) components:
`u = −S sin θ`, `v = −S cos θ` (`ffkit/wind.py`, with tests in
`tests/test_wind.py`).

**The wind is uniform:** the same speed and direction everywhere in the
domain for the whole run. Real wind varies with terrain and time. This is
the main simplification of the kit (see [08_extending.md](08_extending.md)).

**10 m wind to midflame wind.** Fire responds to the wind at flame height,
which is weaker than at 10 m. Rothermel multiplies the 10-m wind by
`windReductionFactor` (0.4 here, typical for unsheltered grass). See
[05_forefire_parameters.md](05_forefire_parameters.md).

Units: 1 m/s = 3.6 km/h = 2.24 mph = 1.94 kt. In the plots, wind barbs are
in knots.

## 2.6 What "rate of spread" numbers to expect

Spread rates from the reference runs on the example area (mostly GR2 grass,
3 % dead fuel moisture), over 22 runs with 10-m winds of 8.3–13.8 m/s:

| 10-m wind | fastest perimeter point over 5 h |
|---|---|
| 8.3 m/s | 2.4 km/h |
| 10.8 m/s | 3.2–4.3 km/h (depends on ignition point and therefore fuels) |
| 13.75 m/s | 5.2 km/h |

That is **at most about 0.40 km/h per m/s of 10-m wind** in this fuel. Other
fuels, moisture values or parameters will give different numbers.
