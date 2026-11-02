"""
Shared settings: folder paths and the dates every stage agrees on.

If a path or a date is used by more than one file, it lives here and nowhere else.
"""
from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------------
# Folders
# ---------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent          # the repo root (the folder this file is in)
RAW_DIR = ROOT / "data" / "raw"                 # the challenge files, exactly as given
EXTERNAL_DIR = ROOT / "data" / "external"       # data from outside the challenge (see its README)
CACHE_DIR = ROOT / "cache"                      # every stage's output
OUTPUT_DIR = ROOT / "outputs"                   # the files we hand in and the report


# ---------------------------------------------------------------------
# Raw files
# ---------------------------------------------------------------------

FLIGHT_FILE = RAW_DIR / "flight_data.xlsx"
HOTEL_INTERNATIONAL_TRAIN = RAW_DIR / "data international_train.xlsx"
HOTEL_INTERNATIONAL_TEST = RAW_DIR / "data international_test.xlsx"
HOTEL_DOMESTIC_TRAIN = RAW_DIR / "data domestic_train.xlsx"
HOTEL_DOMESTIC_TEST = RAW_DIR / "data domestic_test.xlsx"
PASSENGER_MIX_FILE = EXTERNAL_DIR / "passenger_mix_un2024.csv"


# ---------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------

# Flights are daily from this date; 2022 rows are monthly totals and are dropped.
FLIGHT_DAILY_START = pd.Timestamp("2023-01-01")

# Last day with hotel guest counts. The test files (Aug 2025 - Feb 2026) have arrivals but no guests.
HOTEL_TRAIN_END = pd.Timestamp("2025-07-31")
