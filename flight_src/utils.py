"""
Shared constants and helpers for the tree-based flight pipeline.

Nothing in here depends on a deep-learning framework.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROUTE_COLS = ["Departure Country Name", "Departure City", "Airline Name"]


# =====================================================================
# Airline business model
#
# The P2P share depends heavily on the airline's business model:
# Etihad is the AUH hub carrier (many transfer passengers), low-cost
# carriers are mostly point-to-point, charters behave irregularly.
# Entries marked "verify" are best guesses - check them.
# =====================================================================

AIRLINE_TYPES = {
    "Etihad Airways": "home_hub",

    "Air Arabia Abu Dhabi": "low_cost",
    "Akasa Air": "low_cost",
    "Air India Express": "low_cost",
    "AZIMUTH Airlines": "low_cost",            # verify
    "Eurowings": "low_cost",
    "FLYNAS": "low_cost",
    "Go First": "low_cost",
    "IndiGo": "low_cost",
    "Jazeera Airways": "low_cost",
    "Pegasus Airlines": "low_cost",
    "Pobeda": "low_cost",
    "SpiceJet": "low_cost",
    "SunExpress": "low_cost",
    "Wizz Air": "low_cost",
    "Wizz Air Abu Dhabi": "low_cost",
    "Wizz Air Malta": "low_cost",

    "Aeroflot Russian Airlines": "full_service",
    "Air Astana": "full_service",
    "Air China": "full_service",
    "Air France": "full_service",
    "Air India": "full_service",
    "Air Samarkand": "full_service",           # verify
    "Biman Bangladesh Airlines": "full_service",
    "British Airways": "full_service",
    "China Eastern Airlines": "full_service",
    "Egyptair": "full_service",
    "Ethiopian Airlines": "full_service",
    "Gulf Air": "full_service",
    "Hainan Airlines": "full_service",
    "ITA Airways": "full_service",
    "Korean Air": "full_service",
    "Middle East Airlines": "full_service",
    "Qatar Airways": "full_service",
    "Royal Jordanian": "full_service",
    "Saudi Arabian Airlines": "full_service",
    "Turkish Airlines": "full_service",
    "Uzbekistan Airways": "full_service",
    "Vistara": "full_service",

    "BH Air": "charter",
    "Carpatair": "charter",
    "Condor Flugdienst": "charter",            # leisure carrier
    "Edelweiss Air": "charter",                # leisure carrier
    "European Cargo Limited": "charter",
    "Freebird Airlines": "charter",
    "LEAV Aviation": "charter",
    "Manasik Aviation": "charter",             # pilgrimage charters
    "Nesma Airlines": "charter",               # verify
    "Private": "charter",
    "SmartWings": "charter",
    "Synergy Aviation": "charter",
}


# =====================================================================
# Islamic calendar (Abu Dhabi announcements; future dates are
# astronomical estimates and can move by +-1 day with moon sighting)
# =====================================================================

RAMADAN_START = pd.to_datetime([
    "2022-04-02", "2023-03-23", "2024-03-11", "2025-03-01",
    "2026-02-18", "2027-02-08",
])
EID_AL_FITR = pd.to_datetime([
    "2022-05-02", "2023-04-21", "2024-04-10", "2025-03-30",
    "2026-03-20", "2027-03-10",
])
EID_AL_ADHA = pd.to_datetime([
    "2022-07-09", "2023-06-28", "2024-06-16", "2025-06-06",
    "2026-05-27", "2027-05-17",
])


# =====================================================================
# Metrics
# =====================================================================

def wape(pred, true):
    """Weighted absolute percentage error, in percent (== WMAPE)."""
    pred = np.asarray(pred, dtype=float)
    true = np.asarray(true, dtype=float)
    return 100.0 * np.abs(pred - true).sum() / max(true.sum(), 1e-9)


# =====================================================================
# Calendar features
# =====================================================================

def _as_days(dates):
    return (
        pd.DatetimeIndex(dates).values
        .astype("datetime64[D]")
        .astype(np.int64)
    )


def signed_days_to_nearest(dates, events, clip):
    """
    Days from each date to the nearest event, clipped to [-clip, clip].
    Positive = the event is ahead, negative = it already happened.
    """
    d = _as_days(dates)
    ev = np.sort(np.unique(_as_days(events)))

    if len(ev) == 0:
        return np.full(len(d), np.nan)

    pos = np.searchsorted(ev, d)
    after = ev[np.clip(pos, 0, len(ev) - 1)] - d
    before = ev[np.clip(pos - 1, 0, len(ev) - 1)] - d
    nearest = np.where(np.abs(before) < np.abs(after), before, after)

    return np.clip(nearest, -clip, clip).astype(float)


class Calendar:
    """
    Calendar features for a vector of target dates.

    holidays: optional DataFrame with columns ["date", "country"], one row
              per public-holiday day in a source market. "country" must use
              the flight data's spelling ("Departure Country Name").
    events:   optional DataFrame with column "date", one row per day with a
              major Abu Dhabi event (multi-day events = several rows).
    """

    BASE_FEATURES = [
        "dow", "doy", "month",
        "d_eid_fitr", "d_eid_adha", "d_ramadan", "in_ramadan",
    ]

    def __init__(
        self,
        holidays=None,
        events=None,
        eid_clip=30,
        ramadan_clip=45,
        holiday_clip=7,
        event_clip=7,
    ):
        self.eid_clip = eid_clip
        self.ramadan_clip = ramadan_clip
        self.holiday_clip = holiday_clip
        self.event_clip = event_clip

        self.holidays = None
        if holidays is not None and len(holidays):
            h = holidays.copy()
            h["date"] = pd.to_datetime(h["date"])
            self.holidays = {
                c: g["date"].values for c, g in h.groupby("country")
            }

        self.event_dates = None
        if events is not None and len(events):
            self.event_dates = pd.to_datetime(events["date"]).values

    @property
    def feature_names(self):
        names = list(self.BASE_FEATURES)
        if self.holidays is not None:
            names += ["d_origin_holiday", "origin_holiday"]
        if self.event_dates is not None:
            names += ["d_uae_event", "uae_event"]
        return names

    def features(self, dates, country=None):
        dates = pd.DatetimeIndex(dates)
        days = _as_days(dates)

        out = {
            "dow": dates.dayofweek.values,
            "doy": dates.dayofyear.values,
            "month": dates.month.values,
            "d_eid_fitr": signed_days_to_nearest(dates, EID_AL_FITR, self.eid_clip),
            "d_eid_adha": signed_days_to_nearest(dates, EID_AL_ADHA, self.eid_clip),
            "d_ramadan": signed_days_to_nearest(dates, RAMADAN_START, self.ramadan_clip),
        }

        # Inside Ramadan = on/after the latest Ramadan start and before
        # that year's Eid al-Fitr
        rs, ef = _as_days(RAMADAN_START), _as_days(EID_AL_FITR)
        k = np.searchsorted(rs, days, side="right") - 1
        out["in_ramadan"] = (
            (k >= 0) & (days < ef[np.clip(k, 0, len(ef) - 1)])
        ).astype(float)

        if self.holidays is not None:
            ev = self.holidays.get(country, np.array([], dtype="datetime64[ns]"))
            d = signed_days_to_nearest(dates, ev, self.holiday_clip)
            out["d_origin_holiday"] = d
            out["origin_holiday"] = (np.abs(d) <= 3).astype(float)

        if self.event_dates is not None:
            d = signed_days_to_nearest(dates, self.event_dates, self.event_clip)
            out["d_uae_event"] = d
            out["uae_event"] = (d == 0).astype(float)

        return out


# =====================================================================
# External attributes (country / city descriptions for cold start)
# =====================================================================

COUNTRY_ATTRIBUTE_COLS = [
    "S_population_log_scaled_country",
    "E_gdp_ppp_log_scaled_country",
    "U_urban_share_scaled_country",
    "G_distance_log_scaled_country",
    
]

CITY_ATTRIBUTE_COLS = [
    "S_population_log_scaled_city",
    "E_gdp_ppp_log_scaled_city",
    "U_urban_share_scaled_city",
    "G_distance_log_scaled_city",
]


def write_attribute_templates(df, out_dir):
    """
    Write empty CSV templates listing every country / city in the data.
    Fill them in, then pass them to FlightDataProcessor.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    countries = pd.DataFrame(
        {"Departure Country Name": sorted(df["Departure Country Name"].unique())}
    )
    for c in COUNTRY_ATTRIBUTE_COLS:
        countries[c] = np.nan
    countries.to_csv(out_dir / "country_attributes.csv", index=False)

    cities = (
        df[["Departure Country Name", "Departure City"]]
        .drop_duplicates()
        .sort_values(["Departure Country Name", "Departure City"])
    )
    for c in CITY_ATTRIBUTE_COLS:
        cities[c] = np.nan
    cities.to_csv(out_dir / "city_attributes.csv", index=False)

    return out_dir


# =====================================================================
# Hotel-side harmonisation
# =====================================================================

# Flight "Departure Country Name" -> hotel "Nationality".
# The two files only differ by upper/lower case for shared countries;
# add explicit entries here if a spelling ever differs.
NATIONALITY_OVERRIDES = {}


def to_hotel_nationality(country):
    return NATIONALITY_OVERRIDES.get(country, str(country).upper())


# =====================================================================
# Route utilities
# =====================================================================

def load_route_classes(path):
    with open(path, "r") as f:
        route_class_dict = json.load(f)
    return {k: [tuple(r) for r in v] for k, v in route_class_dict.items()}


def filter_routes_by_operational_percentage(df, routes, min_operational_pct):
    """Keep (city, airline) routes operating on at least this share of days."""
    if min_operational_pct > 1:
        min_operational_pct = min_operational_pct / 100.0

    pct = (
        df.groupby(["Departure City", "Airline Name"], observed=True)["operational"]
        .apply(lambda s: s.eq(1).mean())
    )
    return [r for r in routes if r in pct.index and pct[r] >= min_operational_pct]


def median_monthly_p2p_by_route(df, routes=None):
    """
    Median monthly P2P for each (city, airline) route, excluding
    months whose total P2P is zero.
    """
    x = df.copy()
    x["Date"] = pd.to_datetime(x["Date"])

    if routes is not None:
        route_set = set(routes)
        x = x[[
            (c, a) in route_set
            for c, a in zip(x["Departure City"], x["Airline Name"])
        ]]

    x["month"] = x["Date"].dt.to_period("M")

    monthly = (
        x.groupby(["Departure City", "Airline Name", "month"], observed=True)["Total P2P"]
        .sum()
        .reset_index(name="monthly_p2p")
    )
    monthly = monthly[monthly["monthly_p2p"] > 0]

    return (
        monthly.groupby(["Departure City", "Airline Name"], observed=True)
        .agg(
            median_monthly_p2p=("monthly_p2p", "median"),
            mean_monthly_p2p=("monthly_p2p", "mean"),
            active_months=("monthly_p2p", "size"),
            total_p2p=("monthly_p2p", "sum"),
        )
        .reset_index()
        .sort_values("median_monthly_p2p", ascending=False)
        .reset_index(drop=True)
    )
