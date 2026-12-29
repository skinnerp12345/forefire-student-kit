# HRRR wind profiles

Used to make `config/ross_fire/hrrr_profiles_*`. Needs `eccodes` (not in the
ffkit environment), e.g. a separate env:

```bash
conda create -p ./hrrr_env -c conda-forge python=3.11 eccodes python-eccodes numpy
./hrrr_env/bin/python tools/hrrr/download.py RAW_DIR 03 04 05 06 07 08 09 10 11
./hrrr_env/bin/python tools/hrrr/extract.py RAW_DIR profiles_native.csv
```

`download.py` fetches only HGT/UGRD/VGRD on native (hybrid) levels 1-25, the
surface height and the 10 m wind from the HRRR f00 analyses for 2026-08-25 in
NOAA's public AWS archive (`noaa-hrrr-bdp-pds`), using byte ranges from the
`.idx` files (~110 MB per hour). `extract.py` takes the nearest grid point to
each location in `POINTS`, rotates the grid-relative winds to true east/north
(Lambert conformal, LoV 262.5, Latin1 38.5) and writes height above ground
(level height minus surface height), speed, direction and u/v per level.
Edit the date in `BASE` and the points in `POINTS` for other cases.
