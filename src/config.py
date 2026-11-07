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
COUNTRY_ATTRIBUTES_FILE = EXTERNAL_DIR / "country_attributes.csv"
CITY_ATTRIBUTES_FILE = EXTERNAL_DIR / "city_attributes.csv"


# ---------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------

# Flights are daily from this date; 2022 rows are monthly totals and are dropped.
FLIGHT_DAILY_START = pd.Timestamp("2023-01-01")

# Last day with hotel guest counts. The test files (Aug 2025 - Feb 2026) have arrivals but no guests.
HOTEL_TRAIN_END = pd.Timestamp("2025-07-31")

# The simulator forecasts from the day after HOTEL_TRAIN_END to the end of the flight data (Aug 2025 - Feb 2026).
# 213 days reach 1 Mar 2026, one day past the data: the Forecaster cuts its window at the last flight day
# (Forecaster.forecast_days). Kept at 213 because every cached model is named by it.
SIMULATOR_HORIZON = 213

# Flight model evaluation
FLIGHT_VALIDATION_TRAIN_END = pd.Timestamp("2024-12-31")    # validation model: trained to here ...
FLIGHT_VALIDATION_END = pd.Timestamp("2025-09-30")          # ... a forecast every week from 1 Jan 2025 to here
FLIGHT_TEST_TRAIN_END = pd.Timestamp("2025-09-30")          # test model: one forecast made on 1 Oct 2025
FLIGHT_TEST_HORIZON = 220                                   # days ahead the validation and test models are trained for
