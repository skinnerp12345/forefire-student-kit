"""Wind convention: direction is where the wind blows FROM (meteorological)."""
import pytest

from ffkit.wind import schedule_layers, schedule_table, schedule_uv, speed_dir_to_uv, uv_to_speed_dir


@pytest.mark.parametrize("direction, expected_uv", [
    (0, (0.0, -10.0)),     # north wind blows toward the south
    (90, (-10.0, 0.0)),    # east wind blows toward the west
    (180, (0.0, 10.0)),    # south wind blows toward the north
    (270, (10.0, 0.0)),    # west wind blows toward the east
])
def test_cardinal_directions(direction, expected_uv):
    u, v = speed_dir_to_uv(10.0, direction)
    assert u == pytest.approx(expected_uv[0], abs=1e-9)
    assert v == pytest.approx(expected_uv[1], abs=1e-9)


@pytest.mark.parametrize("speed, direction", [(5, 10), (10.7635, 225.9034), (13.75, 300), (2, 359.5)])
def test_round_trip(speed, direction):
    s, d = uv_to_speed_dir(*speed_dir_to_uv(speed, direction))
    assert s == pytest.approx(speed)
    assert d == pytest.approx(direction)


def test_example_matches_reference_run():
    # The reference run used u=7.73, v=7.49 m/s directly.
    u, v = speed_dir_to_uv(10.7635, 225.9034)
    assert u == pytest.approx(7.73, abs=1e-3)
    assert v == pytest.approx(7.49, abs=1e-3)


SCHED = [{"t_hr": 1, "speed_ms": 10, "direction_deg": 270},   # from west
         {"t_hr": 2, "speed_ms": 10, "direction_deg": 180}]   # from south


def test_schedule_holds_and_interpolates_in_uv():
    u, v = schedule_uv(SCHED, [0, 3600, 5400, 7200, 9000])
    assert u == pytest.approx([10, 10, 5, 0, 0], abs=1e-9)    # held before / after
    assert v == pytest.approx([0, 0, 5, 10, 10], abs=1e-9)    # vector blend at half-way


def test_schedule_layers_shape_and_spacing():
    U, V = schedule_layers(SCHED, 10800, 25000, 24000)
    assert U.shape == (37, 1, 24, 25)                         # 5-min slices, ~1 km cells
    assert U[0].max() == pytest.approx(10) and V[-1].min() == pytest.approx(10)


def test_schedule_table_labels_held_blended_and_entries():
    rows = schedule_table(SCHED, 3, "2026-08-25T03:00:00Z")      # every 30 min, 0..3 h
    assert [r["utc"] for r in rows[:3]] == ["03:00Z", "03:30Z", "04:00Z"]
    how = {r["t_hr"]: r["how"] for r in rows}
    assert how[0.5] == "held" and how[1.0] == "schedule entry"
    assert how[1.5] == "between entries" and how[3.0] == "held"
    mid = rows[3]                                                  # 1.5 h: halfway W -> S
    assert mid["direction_deg"] == 225 and mid["speed_ms"] == pytest.approx(7.07, abs=0.01)
