"""Fuel tables: every code in the example raster is known, unknown codes are caught."""
import csv

import numpy as np
import pytest
import rasterio

from ffkit import ROOT, fuels

TIF = ROOT / "data" / "example_landfire" / "landfire_aoi.tif"


def test_tables_have_same_codes():
    _, rows = fuels.read_fuel_table()
    assert {int(r["Index"]) for r in rows} == set(fuels.read_fuel_styles())


def test_example_raster_codes_known():
    with rasterio.open(TIF) as src:
        codes = np.unique(src.read(4)).tolist()
    fuels.check_codes(codes)   # must not raise


def test_unknown_code_is_reported():
    with pytest.raises(ValueError, match=r"\[165\]"):
        fuels.check_codes([102, 165])


def test_moisture_override_only_touches_burnable(tmp_path):
    out = tmp_path / "fuels.csv"
    fuels.write_case_fuel_table(out, 0.08)
    with open(out) as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    for r in rows:
        if float(r["e"]) > 0:
            assert float(r["Md"]) == 0.08
        else:
            assert float(r["Md"]) != 0.08


def test_no_override_is_identical_copy(tmp_path):
    out = tmp_path / "fuels.csv"
    fuels.write_case_fuel_table(out, None)
    assert out.read_text() == fuels.FUEL_TABLE.read_text()
