"""Config loading and validation."""
import pytest
import yaml

from ffkit import ROOT
from ffkit.config import ConfigError, case_dir, load_config

EXAMPLE = ROOT / "config" / "example_run.yaml"


def write(tmp_path, **overrides):
    cfg = yaml.safe_load(EXAMPLE.read_text())
    cfg.update(overrides)
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


def test_example_loads():
    cfg = load_config(EXAMPLE)
    assert cfg["case_name"] == "example_25km"
    assert cfg["landfire_tif"].startswith(str(ROOT))
    assert cfg["forefire"]["minSpeed"] == 0.009


def test_defaults_fill_in(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump({
        "case_name": "x", "landfire_tif": "data/example_landfire/landfire_aoi.tif",
        "ignition": {"x_m": 4000, "y_m": 10000}, "wind": {"speed_ms": 5, "direction_deg": 270}}))
    cfg = load_config(p)
    assert cfg["run"]["duration_hr"] == 5.0
    assert cfg["forefire"]["windReductionFactor"] == 0.4


@pytest.mark.parametrize("overrides", [
    {"ignition": {"lat": 35.0}},                                         # incomplete
    {"ignition": {"lat": 35, "lon": -104, "x_m": 1, "y_m": 1}},          # both forms
    {"wind": {"speed_ms": 50, "direction_deg": 0}},                     # too fast
    {"wind": {"speed_ms": 5, "direction_deg": 400}},                    # bad direction
    {"run": {"duration_hr": 5, "output_interval_min": 7}},              # doesn't divide
    {"fuel": {"dead_fuel_moisture": 3}},                                # percent, not fraction
    {"case_name": "bad name/with slash"},
])
def test_invalid(tmp_path, overrides):
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, **overrides))


def test_high_wind_warns(tmp_path):
    with pytest.warns(UserWarning, match="collapsed or hung"):
        load_config(write(tmp_path, wind={"speed_ms": 14, "direction_deg": 270}))


@pytest.mark.parametrize("rules", [
    {"codes": [91], "fill": 102},                                  # not a list
    [{"codes": [91]}],                                             # no fill
    [{"codes": [91], "fill": 98}],                                 # fill is non-burnable
    [{"codes": 91, "fill": "neighbors"}],                          # codes not a list
    [{"codes": [91], "fill": "neighbors", "max_width_m": -5}],     # bad width
    [{"codes": [91], "fill": "neighbors", "width": 90}],           # typo'd key
])
def test_bad_nonburnable_fill_rejected(tmp_path, rules):
    cfg = yaml.safe_load(EXAMPLE.read_text())
    cfg["fuel"]["nonburnable_fill"] = rules
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(ConfigError, match="nonburnable_fill"):
        load_config(p)


def test_perimeter_ignition(tmp_path):
    perim = tmp_path / "p.geojson"
    perim.write_text('{"type": "Polygon", "coordinates": [[[-104.1, 35.08], [-104.09, 35.08], '
                     '[-104.09, 35.09], [-104.1, 35.08]]]}')
    cfg = load_config(write(tmp_path, ignition={"perimeter": str(perim)}))
    assert cfg["ignition"]["perimeter"] == str(perim)
    with pytest.raises(ConfigError, match="exactly ONE"):
        load_config(write(tmp_path, ignition={"perimeter": str(perim), "lat": 35.1, "lon": -104.1}))
    with pytest.raises(ConfigError, match="not found"):
        load_config(write(tmp_path, ignition={"perimeter": "nope.geojson"}))


def test_wind_schedule_and_case_group(tmp_path):
    sched = [{"t_hr": 0, "speed_ms": 5, "direction_deg": 180},
             {"t_hr": 2, "speed_ms": 8, "direction_deg": 200}]
    cfg = load_config(write(tmp_path, wind={"schedule": sched}, case_group="my_sweep"))
    assert cfg["wind"]["schedule"][1]["speed_ms"] == 8
    assert str(case_dir(cfg)).endswith("cases/my_sweep/example_25km")
    for bad in ({"schedule": sched, "speed_ms": 5},                                  # both forms
                {"schedule": list(reversed(sched))},                                 # not increasing
                {"schedule": [{"t_hr": 0, "speed_ms": 50, "direction_deg": 0}]},     # too fast
                {"schedule": [{"t_hr": 0, "speed_ms": 5}]}):                         # missing key
        with pytest.raises(ConfigError, match="wind"):
            load_config(write(tmp_path, wind=bad))


@pytest.mark.parametrize("factors", [{98: 0.5}, {101: 0}, {101: "half"}, [101]])
def test_bad_spread_factors_rejected(tmp_path, factors):
    cfg = yaml.safe_load(EXAMPLE.read_text())
    cfg["fuel"]["spread_factors"] = factors
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(ConfigError, match="spread_factors"):
        load_config(p)


def test_wind_blend_becomes_schedule(tmp_path):
    low = [{"t_hr": 3, "speed_ms": 6.9, "direction_deg": 185}, {"t_hr": 5, "speed_ms": 6.3, "direction_deg": 207}]
    high = [{"t_hr": 3, "speed_ms": 17.9, "direction_deg": 194}, {"t_hr": 5, "speed_ms": 19.0, "direction_deg": 208}]
    with pytest.warns(UserWarning):
        cfg = load_config(write(tmp_path, wind={"blend": {"alpha": 0.8, "low": low, "high": high}}))
    assert [e["t_hr"] for e in cfg["wind"]["schedule"]] == [3, 5]
    assert 15 < cfg["wind"]["schedule"][0]["speed_ms"] < 16
    for bad in ({"blend": {"alpha": 2, "low": low, "high": high}},
                {"blend": {"alpha": 0.5, "low": low, "high": high[:1]}},
                {"blend": {"alpha": 0.5, "low": low, "high": high}, "speed_ms": 5}):
        with pytest.raises(ConfigError, match="blend"):
            load_config(write(tmp_path, wind=bad))


@pytest.mark.parametrize("plot", [
    {"spread_maps": "yes"}, {"background": "satellite"},
    {"spread_maps": True, "background": "basemap"},          # no basemap_dir
    {"spread_scale": "log"}, {"title": 3}, {"reference_perimeter": "nope.geojson"}])
def test_bad_plot_options_rejected(tmp_path, plot):
    with pytest.raises(ConfigError, match="plot"):
        load_config(write(tmp_path, plot=plot))
