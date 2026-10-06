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
