"""
Fuel-table helpers.

Two files in fuel_tables/ describe fuels, keyed by the FBFM40 code found in
LANDFIRE band 4:

  fbfm40_forefire.csv  -- physical properties ForeFire's Rothermel model reads
                          (';'-separated, `Index` column = FBFM40 code).
                          See fuel_tables/README.md for how each value was derived.
  fuel_styles.csv      -- display name + map color for each code (plotting only).

Every code present in a LANDFIRE raster MUST have a row in both files.
`check_codes` enforces this before a case is built.
"""
import csv

from . import ROOT

FUEL_TABLE = ROOT / "fuel_tables" / "fbfm40_forefire.csv"
FUEL_STYLES = ROOT / "fuel_tables" / "fuel_styles.csv"


def read_fuel_table(path=FUEL_TABLE):
    """Return (header list, list of row dicts) from the ';'-separated table."""
    with open(path) as f:
        reader = csv.DictReader(f, delimiter=";")
        return reader.fieldnames, list(reader)


def read_fuel_styles(path=FUEL_STYLES):
    """Return {code: (name, color)}."""
    with open(path) as f:
        return {int(r["code"]): (r["name"], r["color"]) for r in csv.DictReader(f)}


def check_codes(codes_present):
    """Raise ValueError listing any FBFM40 code missing from either table."""
    _, rows = read_fuel_table()
    in_table = {int(r["Index"]) for r in rows}
    in_styles = set(read_fuel_styles())
    problems = []
    missing_table = sorted(set(codes_present) - in_table)
    missing_styles = sorted(set(codes_present) - in_styles)
    if missing_table:
        problems.append(f"  not in {FUEL_TABLE.name}: {missing_table}")
    if missing_styles:
        problems.append(f"  not in {FUEL_STYLES.name}: {missing_styles}")
    if problems:
        raise ValueError(
            "The LANDFIRE raster contains FBFM40 fuel codes this kit doesn't know yet:\n"
            + "\n".join(problems)
            + "\nAdd a row for each (see docs/08_extending.md, 'Adding a fuel code') and rebuild.")


def write_case_fuel_table(out_path, dead_fuel_moisture=None):
    """Copy the master fuel table into a case folder, optionally overriding
    the dead fuel moisture `Md` for every BURNABLE fuel (fuel depth e > 0).
    Non-burnable rows (e = 0) are left untouched: ForeFire never spreads
    fire through them regardless of moisture."""
    header, rows = read_fuel_table()
    if dead_fuel_moisture is not None:
        for r in rows:
            if float(r["e"]) > 0:
                r["Md"] = repr(float(dead_fuel_moisture))
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header, delimiter=";", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
