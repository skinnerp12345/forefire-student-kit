"""End-to-end ForeFire smoke test (same as `ffkit-check`). Skipped if
pyforefire is not installed, e.g. in CI."""
import pytest

pytest.importorskip("pyforefire")


def test_install_check():
    from ffkit.check import run_check
    assert run_check()
