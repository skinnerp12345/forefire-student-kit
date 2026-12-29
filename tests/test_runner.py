"""Runner behaviour when ForeFire itself crashes (no pyforefire needed)."""
import json
import subprocess

import yaml

from ffkit import config, runner
from ffkit.case_builder import build_case


def test_forefire_crash_gives_a_crashed_summary(tmp_path, monkeypatch):
    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text(yaml.safe_dump({
        "case_name": "crash", "landfire_tif": "data/example_landfire/landfire_aoi.tif",
        "ignition": {"x_m": 8000, "y_m": 10000}, "wind": {"speed_ms": 8, "direction_deg": 270},
        "run": {"duration_hr": 1, "output_interval_min": 30}}))
    monkeypatch.setattr(config, "case_dir", lambda cfg: tmp_path / "case")
    cfg = config.load_config(cfg_path)
    build_case(cfg)
    # pretend the ForeFire worker died with a segmentation fault
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a[0], -11, stdout="Skipping x\nlast node from nowhere\n", stderr=""))
    summary = runner.run_case(cfg)
    assert summary["status"] == "CRASHED(signal 11)"
    assert json.loads((tmp_path / "case" / "run_summary.json").read_text())["status"] == summary["status"]
