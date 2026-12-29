"""
Wind-convention helpers: meteorological speed/direction <-> (u, v) components.

ForeFire wants the wind as Cartesian components:
    u = eastward component  (m/s, positive = blowing TOWARD the east)
    v = northward component (m/s, positive = blowing TOWARD the north)

Meteorologists (and this kit's config file) describe wind by the direction it
blows FROM, in degrees clockwise from north. The two conventions point in
OPPOSITE directions, which is the classic source of sign errors:

    direction_deg | wind blows FROM | fire is pushed TOWARD |   u  |   v
    --------------+-----------------+-----------------------+------+-----
          0       |     north       |        south          |   0  |  -S
         90       |     east        |        west           |  -S  |   0
        180       |     south       |        north          |   0  |  +S
        270       |     west        |        east           |  +S  |   0
        225       |   southwest     |      northeast        | +.71S| +.71S

Formulas:  u = -S * sin(theta),  v = -S * cos(theta)
"""
import math

import numpy as np


def speed_dir_to_uv(speed_ms, direction_deg):
    """Convert speed (m/s) + meteorological direction (deg FROM, clockwise
    from north) to (u, v) in m/s."""
    theta = math.radians(direction_deg)
    return -speed_ms * math.sin(theta), -speed_ms * math.cos(theta)


def uv_to_speed_dir(u, v):
    """Inverse of `speed_dir_to_uv`. Returns (speed_ms, direction_deg) with
    direction in [0, 360)."""
    speed = math.hypot(u, v)
    direction = (270.0 - math.degrees(math.atan2(v, u))) % 360.0
    return speed, direction


# ---------------------------------------------------------------------------
# Time-varying wind (config `wind.schedule`)
#
# ForeFire reads `windU`/`windV` once, when the case is loaded: changing them
# mid-run has no effect. A wind that changes in time therefore goes INTO
# data.nc as 4-D (time, z, y, x) `windU`/`windV` layers, which ForeFire's
# Rothermel model reads at every step (XYZTDataLayer, NCXYZTDataLayer.h).
# Two quirks of that layer, both handled here:
#   * Its time interpolation is reversed within each slice interval, so
#     slices are written every SCHEDULE_DT_S (5 min): the error is at most the
#     change in wind over 5 minutes.
#   * It returns NaN in the outer half-cell of its grid, so the grid uses
#     ~1 km cells: only the outer ~500 m of the domain is affected, which the
#     fire never reaches in a valid run anyway.
# ---------------------------------------------------------------------------
SCHEDULE_DT_S = 300.0
SCHEDULE_CELL_M = 1000.0


def schedule_uv(schedule, t_s):
    """(u, v) at time(s) t_s (seconds since start) for a list of
    {t_hr, speed_ms, direction_deg}: linear in u and v between entries (so
    direction turns the short way), held constant before the first entry and
    after the last."""
    times = np.array([e["t_hr"] for e in schedule], float) * 3600
    uv = np.array([speed_dir_to_uv(e["speed_ms"], e["direction_deg"]) for e in schedule])
    t = np.asarray(t_s, float)
    return np.interp(t, times, uv[:, 0]), np.interp(t, times, uv[:, 1])


def mean_uv(schedule, duration_s, step_s=60.0):
    """Time-mean (u, v) over [0, duration_s]."""
    u, v = schedule_uv(schedule, np.arange(0, duration_s + step_s / 2, step_s))
    return float(u.mean()), float(v.mean())


def schedule_layers(schedule, Lt_s, Lx_m, Ly_m):
    """Spatially uniform windU, windV arrays of shape (nt, 1, ny, nx) covering
    [0, Lt_s] in SCHEDULE_DT_S slices, for data.nc."""
    nt = int(round(Lt_s / SCHEDULE_DT_S)) + 1
    u, v = schedule_uv(schedule, np.linspace(0, Lt_s, nt))   # ForeFire: dt = Lt / (nt - 1)
    nx = max(3, int(np.ceil(Lx_m / SCHEDULE_CELL_M)))
    ny = max(3, int(np.ceil(Ly_m / SCHEDULE_CELL_M)))
    ones = np.ones((1, ny, nx), dtype="f4")
    return (u[:, None, None, None] * ones).astype("f4"), (v[:, None, None, None] * ones).astype("f4")


def schedule_table(schedule, duration_hr, start_time_utc=None, step_min=30):
    """The wind a schedule gives every `step_min` minutes of a run, as a list
    of dicts: t_hr, utc ("06:30Z", if the start time is known), speed_ms,
    speed_kt, direction_deg, and `how` = "schedule entry", "between entries"
    (blended linearly in u/v) or "held" (before the first / after the last
    entry)."""
    from datetime import datetime, timedelta

    start = (datetime.fromisoformat(start_time_utc.replace("Z", "+00:00"))
             if start_time_utc else None)
    entry_t = [e["t_hr"] for e in schedule]
    rows = []
    n = int(round(duration_hr * 60 / step_min))
    for h in (i * step_min / 60 for i in range(n + 1)):
        u, v = schedule_uv(schedule, h * 3600.0)
        speed, direction = uv_to_speed_dir(float(u), float(v))
        if any(abs(h - t) < 1e-9 for t in entry_t):
            how = "schedule entry"
        elif h < entry_t[0] or h > entry_t[-1]:
            how = "held"
        else:
            how = "between entries"
        rows.append({"t_hr": h,
                     "utc": (start + timedelta(hours=h)).strftime("%H:%MZ") if start else "",
                     "speed_ms": round(speed, 2), "speed_kt": round(speed * 1.943844, 1),
                     "direction_deg": round(direction) % 360, "how": how})
    return rows
