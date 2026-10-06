"""Coordinate conversions and domain checks on the bundled example raster."""
import numpy as np
import pytest

from ffkit import ROOT, geo
from ffkit.wind import speed_dir_to_uv

TIF = ROOT / "data" / "example_landfire" / "landfire_aoi.tif"


@pytest.fixture(scope="module")
def domain():
    return geo.read_domain(TIF)


def test_domain_size(domain):
    assert domain["Lx"] == pytest.approx(25530.0)
    assert domain["Ly"] == pytest.approx(25020.0)
    W, S, E, N = domain["bbox_wsen"]
    assert W < E and S < N


def test_lonlat_round_trip(domain):
    for x, y in [(1.0, 1.0), (4000.0, 10000.0), (20000.0, 24000.0)]:
        lon, lat = geo.local_to_lonlat(domain, x, y)
        x2, y2 = geo.lonlat_to_local(domain, lon, lat)
        assert abs(x2 - x) < 1.0 and abs(y2 - y) < 1.0


def test_forefire_linear_map_corners(domain):
    W, S, E, N = domain["bbox_wsen"]
    x, y = geo.forefire_lonlat_to_local(domain, np.array([W, E]), np.array([S, N]))
    assert x == pytest.approx([0.0, domain["Lx"]])
    assert y == pytest.approx([0.0, domain["Ly"]])


def test_linear_map_error_is_bounded(domain):
    # ForeFire's linear lon/lat map is only approximate: measured error over
    # this domain is 105 m median, 371 m max (docs/07_outputs.md). Guard the
    # documented bound so a change in either map is noticed.
    errs = []
    for x in np.linspace(0, domain["Lx"], 15):
        for y in np.linspace(0, domain["Ly"], 15):
            lon, lat = geo.local_to_lonlat(domain, x, y)
            xl, yl = geo.forefire_lonlat_to_local(domain, lon, lat)
            errs.append(np.hypot(xl - x, yl - y))
    assert 50 < np.median(errs) < 200
    assert max(errs) < 400


def test_ignition_outside_domain_rejected(domain):
    with pytest.raises(ValueError):
        geo.resolve_ignition({"ignition": {"x_m": -5, "y_m": 100}}, domain)
    with pytest.raises(ValueError):
        geo.resolve_ignition({"ignition": {"lat": 40.0, "lon": -104.0}}, domain)


def test_downwind_clearance(domain):
    u, v = speed_dir_to_uv(10, 270)       # blows toward the east
    dist, edge = geo.downwind_clearance_m(domain, 1000, 12000, u, v)
    assert edge == "east" and dist == pytest.approx(domain["Lx"] - 1000)


def test_edge_warning(domain):
    u, v = speed_dir_to_uv(12, 270)
    assert geo.edge_clearance_warning(domain, 1000, 12000, u, v, 5) is None      # 24.5 km clear
    assert geo.edge_clearance_warning(domain, 20000, 12000, u, v, 5) is not None  # 5.5 km clear
