"""Config loading and validation."""
import pytest
import yaml

from ffkit import ROOT
from ffkit.config import ConfigError, load_config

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
