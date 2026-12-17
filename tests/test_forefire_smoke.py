"""End-to-end ForeFire smoke test (same as `ffkit-check`). Skipped if
pyforefire is not installed, e.g. in CI."""
import pytest

pytest.importorskip("pyforefire")


def test_install_check():
    from ffkit.check import run_check
    assert run_check()


def test_fire_grows_outward_from_a_perimeter(tmp_path, monkeypatch):
    """A 1 km square start perimeter on the bundled example: after 30 min the
    fire must contain the square and have run downwind (NE)."""
    import json

    import numpy as np
    import yaml
    from matplotlib.path import Path as MplPath

    from ffkit import ROOT, config, geo
    from ffkit.case_builder import build_case
    from ffkit.runner import read_perimeter, run_case

    ring = [[-104.105, 35.080], [-104.105, 35.089], [-104.094, 35.089], [-104.094, 35.080]]
    perim = tmp_path / "start.geojson"
    perim.write_text(json.dumps({"type": "Polygon", "coordinates": [ring + [ring[0]]]}))
    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text(yaml.safe_dump({
        "case_name": "pytest_perimeter_start",
        "landfire_tif": "data/example_landfire/landfire_aoi.tif",
        "ignition": {"perimeter": str(perim)},
        "wind": {"speed_ms": 8, "direction_deg": 225},
        "run": {"duration_hr": 0.5, "output_interval_min": 30}}))
    monkeypatch.setattr(config, "case_dir", lambda cfg: tmp_path / "case")
    cfg = config.load_config(cfg_path)
    build_case(cfg)
    summary = run_case(cfg)
    assert summary["status"] == "CLEAN"
    domain = geo.load_domain(tmp_path / "case" / "domain.json")
    start = geo.resolve_perimeter(cfg, domain)
    end = read_perimeter(tmp_path / "case" / "output" / "perimeter_t01800.geojson", domain)
    assert MplPath(end).contains_points(start).mean() > 0.95      # grew outward, not inward
    assert summary["steps"][-1]["area_growth_ha"] > 50
    assert summary["steps"][-1]["head_run_km"] > 0.3              # moved downwind


def test_wind_schedule_turns_the_fire(tmp_path, monkeypatch):
    """Wind from the west for 30 min, then from the south: by 1 h the fire
    must have grown north much more than in a constant west wind."""
    import yaml

    from ffkit import config
    from ffkit.case_builder import build_case
    from ffkit.runner import read_perimeter, run_case
    from ffkit import geo

    def run(wind, name):
        p = tmp_path / f"{name}.yaml"
        p.write_text(yaml.safe_dump({
            "case_name": name, "landfire_tif": "data/example_landfire/landfire_aoi.tif",
            "ignition": {"x_m": 8000, "y_m": 10000}, "wind": wind,
            "run": {"duration_hr": 1, "output_interval_min": 30}}))
        monkeypatch.setattr(config, "case_dir", lambda cfg: tmp_path / cfg["case_name"])
        cfg = config.load_config(p)
        build_case(cfg)
        assert run_case(cfg)["status"] == "CLEAN"
        dom = geo.load_domain(tmp_path / name / "domain.json")
        return read_perimeter(tmp_path / name / "output" / "perimeter_t03600.geojson", dom)

    const = run({"speed_ms": 8, "direction_deg": 270}, "const")
    turned = run({"schedule": [{"t_hr": 0.49, "speed_ms": 8, "direction_deg": 270},
                               {"t_hr": 0.51, "speed_ms": 8, "direction_deg": 180}]}, "turned")
    north_const, north_turned = const[:, 1].max() - 10000, turned[:, 1].max() - 10000
    assert north_turned > north_const + 500


def test_spread_factor_slows_the_fire(tmp_path, monkeypatch):
    """A flat area of farmland turned into GR2 grass at full speed vs at 0.25x:
    the head must run about 4x less far (Rothermel spread ~ DeltaH)."""
    import yaml

    from ffkit import config, landfire
    from ffkit.case_builder import build_case
    from ffkit.runner import run_case

    monkeypatch.setattr(landfire, "ROOT", tmp_path)
    tif = landfire.synthetic(35.0, -101.0, 6, "farm", fuel_code=93)
    heads = {}
    for f in (1.0, 0.25):
        name = f"farm_{f:g}".replace(".", "p")
        p = tmp_path / f"{name}.yaml"
        p.write_text(yaml.safe_dump({
            "case_name": name, "landfire_tif": str(tif),
            "ignition": {"x_m": 1500, "y_m": 3000}, "wind": {"speed_ms": 6, "direction_deg": 270},
            "run": {"duration_hr": 0.5, "output_interval_min": 30},
            "fuel": {"nonburnable_fill": [{"codes": [93], "fill": 102, "spread_factor": f}]}}))
        monkeypatch.setattr(config, "case_dir", lambda cfg: tmp_path / cfg["case_name"])
        cfg = config.load_config(p)
        build_case(cfg)
        s = run_case(cfg)
        assert s["status"] == "CLEAN"
        heads[f] = s["steps"][-1]["head_run_km"]
    assert 0.15 < heads[0.25] / heads[1.0] < 0.4


def test_spread_maps_with_blended_schedule(tmp_path, monkeypatch):
    """wind.blend -> schedule run from a start perimeter; plot.spread_maps
    writes hourly spread maps and the GIF, with a reference perimeter."""
    import json

    import numpy as np
    import yaml

    from ffkit import config, geo, landfire
    from ffkit.case_builder import build_case
    from ffkit.runner import run_case
    from ffkit.spreadmap import plot_spread

    monkeypatch.setattr(landfire, "ROOT", tmp_path)
    monkeypatch.setattr(config, "case_dir", lambda cfg: tmp_path / cfg["case_name"])
    tif = landfire.synthetic(35.0, -101.0, 8, "grass", fuel_code=102)
    dom = geo.read_domain(str(tif))

    def square(x0, y0, s):
        xy = np.array([[x0, y0], [x0 + s, y0], [x0 + s, y0 + s], [x0, y0 + s], [x0, y0]], float)
        lon, lat = geo.local_to_lonlat(dom, xy[:, 0], xy[:, 1])
        p = tmp_path / f"sq_{x0}_{s}.geojson"
        p.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature",
                     "properties": {}, "geometry": {"type": "Polygon",
                     "coordinates": [[[a, b] for a, b in zip(lon, lat)]]}}]}))
        return str(p)

    p = tmp_path / "blend.yaml"
    p.write_text(yaml.safe_dump({
        "case_name": "blend", "landfire_tif": str(tif),
        "ignition": {"perimeter": square(2500, 2500, 500)},
        "wind": {"blend": {"alpha": 0.5,
                           "low": [{"t_hr": 0, "speed_ms": 2, "direction_deg": 270}],
                           "high": [{"t_hr": 0, "speed_ms": 8, "direction_deg": 270}]}},
        "run": {"duration_hr": 1, "output_interval_min": 15},
        "plot": {"spread_maps": True, "background": "fuels", "title": "Blend test",
                 "reference_perimeter": square(2000, 2000, 2500), "reference_label": "observed"}}))
    cfg = config.load_config(p)
    assert cfg["wind"]["schedule"][0]["speed_ms"] == pytest.approx(5)
    build_case(cfg)
    assert run_case(cfg)["status"] == "CLEAN"
    names = {w.name for w in plot_spread(cfg)}
    assert names == {"t1h_spread.png", "spread_animation.gif"}

    from ffkit.score import score_case
    sc = score_case(cfg, target_acres=500)
    assert 0 < sc["jaccard"] <= 1 and sc["pct_sim_in_obs"] > 50
