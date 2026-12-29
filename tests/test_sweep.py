"""Wind-mixing sweep helpers."""
import pytest

from ffkit.sweep import alpha_matching_area, mixed_schedule
from ffkit.wind import speed_dir_to_uv

LOW = [{"t_hr": 3, "speed_ms": 6.9, "direction_deg": 185}, {"t_hr": 5, "speed_ms": 6.3, "direction_deg": 207}]
HIGH = [{"t_hr": 3, "speed_ms": 17.9, "direction_deg": 194}, {"t_hr": 5, "speed_ms": 19.0, "direction_deg": 208}]


def test_alpha_ends_reproduce_the_two_schedules():
    for alpha, ref in ((0, LOW), (1, HIGH)):
        for got, want in zip(mixed_schedule(LOW, HIGH, alpha), ref):
            assert got["speed_ms"] == pytest.approx(want["speed_ms"], abs=1e-3)
            assert got["direction_deg"] == pytest.approx(want["direction_deg"], abs=0.01)


def test_alpha_half_is_the_vector_midpoint():
    mid = mixed_schedule(LOW, HIGH, 0.5)[0]
    ul, vl = speed_dir_to_uv(6.9, 185)
    uh, vh = speed_dir_to_uv(17.9, 194)
    u, v = speed_dir_to_uv(mid["speed_ms"], mid["direction_deg"])
    assert (u, v) == pytest.approx(((ul + uh) / 2, (vl + vh) / 2), abs=1e-3)


def test_schedules_must_share_times():
    with pytest.raises(ValueError, match="same t_hr"):
        mixed_schedule(LOW, HIGH[:1], 0.5)


def test_alpha_matching_area():
    rows = [{"alpha": a, "status": "CLEAN", "area_acres": acres}
            for a, acres in ((0.0, 20000), (0.5, 40000), (1.0, 60000))]
    assert alpha_matching_area(rows, 50000) == pytest.approx(0.75)
    assert alpha_matching_area(rows, 90000) is None


def test_unfinished_runs_are_not_used_for_matching():
    rows = [{"alpha": 0.0, "status": "CLEAN", "area_acres": 20000},
            {"alpha": 0.5, "status": "FAILED@t=14400s(NaN)", "area_acres": 60000},   # stopped early
            {"alpha": 1.0, "status": "CLEAN", "area_acres": 80000}]
    assert alpha_matching_area(rows, 50000) == pytest.approx(0.5)   # 20k -> 80k, not via 60k
