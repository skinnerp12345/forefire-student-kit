"""Wind convention: direction is where the wind blows FROM (meteorological)."""
import pytest

from ffkit.wind import speed_dir_to_uv, uv_to_speed_dir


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
