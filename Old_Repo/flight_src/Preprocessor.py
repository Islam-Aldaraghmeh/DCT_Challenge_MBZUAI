"""
Route-level preprocessing for tree models.

Trees need no scaling. This class:
  * encodes categories as integer codes learned on the TRAINING period only,
    so routes / cities / countries first seen later become missing (NaN).
    That is exactly how a brand-new route looks at scenario time.
  * adds the airline business model and optional external attributes
    (country / city descriptions) that let the model handle new routes.
  * computes the target (P2P per seat) and capacity-mix columns.
"""
import warnings

import numpy as np
import pandas as pd

from Old_Repo.flight_src.utils import (
    AIRLINE_TYPES,
    CITY_ATTRIBUTE_COLS,
    COUNTRY_ATTRIBUTE_COLS,
    ROUTE_COLS,
)


class FlightDataProcessor:

    CATEGORICAL_COLS = [
        "Departure Country Name",
        "Departure City",
        "Airline Name",
        "airline_type",
        "route_id",
    ]

    REQUIRED_COLS = ROUTE_COLS + [
        "Date", "Total Seats", "Load Factor", "Total P2P", "operational",
        "Business Class Seat Capacity", "First Class Seat Capacity",
    ]

    def __init__(
        self,
        airline_types=None,
        country_attributes=None,
        city_attributes=None,
        max_categories=254,
    ):
        """
        country_attributes: DataFrame keyed by "Departure Country Name" with
                            any of utils.COUNTRY_ATTRIBUTE_COLS (or a path).
        city_attributes:    DataFrame keyed by ("Departure Country Name",
                            "Departure City") with utils.CITY_ATTRIBUTE_COLS.
        max_categories:     scikit-learn's histogram GBM accepts at most 255
                            categories per feature; larger ones are dropped.
        """
        self.airline_types = dict(AIRLINE_TYPES, **(airline_types or {}))
        self.country_attributes = self._read(country_attributes)
        self.city_attributes = self._read(city_attributes)
        self.max_categories = max_categories

        self.category_maps = {}
        self.fitted = False

    @staticmethod
    def _read(x):
        if x is None:
            return None
        return pd.read_csv(x) if isinstance(x, str) else x.copy()

    # ---------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------

    def fit(self, df):
        """Learn category codes from operational rows of the TRAINING data."""
        df = self._prepare(df)
        op = df[df["operational"] == 1]

        self.category_maps = {}
        for col in self.CATEGORICAL_COLS:
            values = sorted(op[col].dropna().unique())
            if len(values) > self.max_categories:
                warnings.warn(
                    f"{col} has {len(values)} categories (> {self.max_categories}); "
                    "it will not be used as a feature."
                )
                continue
            self.category_maps[col] = {v: i for i, v in enumerate(values)}

        self.fitted = True
        return self

    def transform(self, df):
        if not self.fitted:
            raise RuntimeError("Call fit() before transform().")
        df = self._prepare(df)

        for col, mapping in self.category_maps.items():
            # unseen categories -> NaN (treated as missing by the GBM)
            df[f"{col}_code"] = df[col].map(mapping).astype(float)

        if self.country_attributes is not None:
            print("Country attributes merged")
            cols = [c for c in COUNTRY_ATTRIBUTE_COLS if c in self.country_attributes]
            df = df.merge(
                self.country_attributes[["Departure Country Name"] + cols],
                on="Departure Country Name", how="left",
            )
        if self.city_attributes is not None:
            print("City attributes merged")
            cols = [c for c in CITY_ATTRIBUTE_COLS if c in self.city_attributes]
            df = df.merge(
                self.city_attributes[["Departure Country Name", "Departure City"] + cols],
                on=["Departure Country Name", "Departure City"], how="left",
            )

        return df.sort_values(ROUTE_COLS + ["Date"]).reset_index(drop=True)

    def fit_transform(self, df):
        return self.fit(df).transform(df)

    # ---------------------------------------------------------------
    # Feature names for the row builder / model
    # ---------------------------------------------------------------

    @property
    def categorical_features(self):
        return [f"{c}_code" for c in self.category_maps]

    @property
    def attribute_features(self):
        out = []
        if self.country_attributes is not None:
            out += [c for c in COUNTRY_ATTRIBUTE_COLS if c in self.country_attributes]
        if self.city_attributes is not None:
            out += [c for c in CITY_ATTRIBUTE_COLS if c in self.city_attributes]
        return out

    @property
    def static_features(self):
        return self.categorical_features + self.attribute_features

    def category_sizes(self):
        return {c: len(m) for c, m in self.category_maps.items()}

    # ---------------------------------------------------------------
    # Internals
    # ---------------------------------------------------------------

    def _prepare(self, df):
        missing = [c for c in self.REQUIRED_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"Dataframe is missing required columns: {missing}")

        df = df.copy()
        df["Date"] = pd.to_datetime(df["Date"])
        df["operational"] = df["operational"].astype(np.int8)

        df["route_id"] = (
            df["Departure Country Name"].astype(str) + " | "
            + df["Departure City"].astype(str) + " | "
            + df["Airline Name"].astype(str)
        )
        df["airline_type"] = df["Airline Name"].map(self.airline_types).fillna("unknown")

        seats = df["Total Seats"].astype(float)
        valid = (df["operational"] == 1) & (seats > 0)
        safe = seats.where(valid, np.nan)

        # Target: P2P passengers per seat (= load factor x P2P share)
        df["p2p_ratio"] = df["Total P2P"] / safe
        # Passengers on board (for load-factor / share history features)
        df["pax"] = (df["Load Factor"] * seats).where(valid, 0.0)

        df["business_share"] = df["Business Class Seat Capacity"] / safe
        df["first_share"] = df["First Class Seat Capacity"] / safe

        return df
