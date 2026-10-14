"""
The two calculations behind every scenario.

flight side: schedule edits -> flight model -> P2P change per route and day,
             with substitution where another route serves the same city
hotel side:  arrivals (+ same-day guests) -> departure model, day by day -> guests
"""
import copy

import numpy as np
import pandas as pd

from bridge_src.scenario import apply_schedule_edits, route_p2p
from flight_src.reporting import route_ids
from hotel_src.departure import HotelArrays


# =====================================================================
# Hotel side
# =====================================================================

class HotelEngine:
    """
    Guests for the simulation period. The departure model runs once, on the baseline arrivals;
    scenarios then keep its day-by-day departure rates and roll the guest identity forward:

        guests(t) = (guests(t-1) - same_day(t-1)) x (1 - rate(t) / stay_factor) + arrivals(t)

    Fast and linear in arrivals; within 1-3% of re-running the model for added / removed arrivals,
    and it does not feed a fuller house back into the model (which would read it as long-stayers).
    """

    def __init__(self, departure_model, hotel, future):
        cols = ["series", "date", "guests", "arrivals", "same_day", "observed"]
        future = future.assign(guests=np.nan, observed=np.int8(1))[cols]
        self.arr = HotelArrays(pd.concat([hotel[cols], future], ignore_index=True))
        self.model = departure_model
        self.o, self.e = self.arr.row(future["date"].min()), self.arr.row(future["date"].max())
        self.series = list(self.arr.series)
        self.dates = self.arr.dates[self.o:self.e + 1]
        self.arrivals = self.arr.arrivals[self.o:self.e + 1].copy()          # [days, series]
        self.same_day = self.arr.same_day[self.o:self.e + 1].copy()
        self.guests, self.departures, self.rate = self.run()                # the baseline

    def run(self, arrivals=None, same_day=None):
        """The departure model, day by day. Returns guests, departures and departure rates [days, series]."""
        a = copy.copy(self.arr)
        a.arrivals, a.same_day = self.arr.arrivals.copy(), self.arr.same_day.copy()
        a.arrivals[self.o:self.e + 1] = self.arrivals if arrivals is None else arrivals
        a.same_day[self.o:self.e + 1] = self.same_day if same_day is None else same_day
        a.ov_arrivals = np.maximum(a.arrivals - a.same_day, 0)
        a.cum_ov = np.vstack([np.zeros((1, len(self.series))), np.cumsum(a.ov_arrivals, 0)])
        out = self.model.rollout(a, [self.o], self.e)
        days = len(self.dates)
        return out["guests"][0, :days], out["departures"][0, :days], out["rate"][0, :days]

    def roll(self, arrivals, stay_factor=None):
        """Guests [days, series] from daily arrivals with the baseline departure rates;
        stay_factor [days, series] (or [series]): 1.1 = stays 10% longer."""
        rate = self.rate if stay_factor is None else np.clip(self.rate / stay_factor, 0, 1)
        g_prev, s_prev = self.arr.guests[self.o - 1], self.arr.same_day[self.o - 1]
        guests = np.zeros_like(rate)
        for d in range(len(rate)):
            guests[d] = np.maximum(g_prev - s_prev, 0) * (1 - rate[d]) + arrivals[d]
            g_prev, s_prev = guests[d], self.same_day[d]
        return guests


def stay_curve(arrivals, length_of_stay):
    """Guests in house from daily arrivals, for nationalities the departure model has never
    seen: each night a guest leaves with probability 1 / length_of_stay (a number or per day)."""
    leave = 1.0 / np.maximum(np.broadcast_to(length_of_stay, np.shape(arrivals)), 1.0)
    g, out = 0.0, np.zeros(len(arrivals))
    for d, a in enumerate(arrivals):
        g = g * (1 - leave[d]) + a
        out[d] = g
    return out


# =====================================================================
# Flight side
# =====================================================================

def route_changes(flight, grid, start, end, edits, substitution):
    """Daily P2P before / after the edits for every edited route."""
    routes = {e["route"] for e in edits}
    lf = {e["route"]: e["value"] for e in edits if e["kind"] == "set_load_factor"}
    share = {e["route"]: e["value"] for e in edits if e["kind"] == "set_p2p_share"}
    before = route_p2p(flight, grid, start, routes)
    after = route_p2p(flight, apply_schedule_edits(grid, edits), start, routes, lf, share)
    key = ["route_id", "Departure Country Name", "date"]
    t = before.rename(columns={"p2p": "p2p_before"}).merge(after.rename(columns={"p2p": "p2p_after"}), on=key, how="outer")
    t[["p2p_before", "p2p_after"]] = t[["p2p_before", "p2p_after"]].astype(float).fillna(0.0)
    t["date"] = pd.to_datetime(t["date"])
    t = t[(t["date"] >= start) & (t["date"] <= end)].rename(columns={"Departure Country Name": "country"})
    t["city"] = t["route_id"].str.split(" | ", regex=False).str[1]
    t["change"] = t["p2p_after"] - t["p2p_before"]

    # substitution: schedule edits on a city that another route serves that month
    g = grid.assign(route_id=route_ids(grid), month=grid["Date"].dt.to_period("M"))
    served = g[g["operational"] == 1].groupby(["Departure City", "month"])["route_id"].agg(set)
    schedule = {e["route"] for e in edits if e["kind"] not in ("set_load_factor", "set_p2p_share")}
    month = t["date"].dt.to_period("M")
    others = [bool(served.get((c, m), set()) - {r}) for r, c, m in zip(t["route_id"], t["city"], month)]
    t["substitution"] = np.where(np.array(others, bool) & t["route_id"].isin(schedule), substitution, 0.0)
    t["net change"] = t["change"] * (1 - t["substitution"])
    return t.sort_values(["route_id", "date"]).reset_index(drop=True)


# =====================================================================
# Observed-flight correction (the bridge)
# =====================================================================

def own_surprise(cd, rows, nat2country, normal_p2p, lags=(0, 1)):
    """
    For rows (origin, date, series): the nationality's own-country P2P surprise,
    actual P2P - normal (same week last year x recent trend at the origin),
    on the same day (own_0) and the day before (own_1). 0 without own-country
    flights or after the flight data ends.
    """
    out = {f"own_{l}": np.zeros(len(rows)) for l in lags}
    country = rows["series"].map(nat2country)
    for c in country.dropna().unique():
        m = (country == c).to_numpy()
        frame = cd[[c]]
        for l in lags:
            k = rows.loc[m, ["origin", "date"]].assign(country=c)
            k["date"] = k["date"] - pd.Timedelta(days=l)
            actual = frame[c].reindex(k["date"]).to_numpy()
            out[f"own_{l}"][m] = np.nan_to_num(actual - normal_p2p(frame, k.reset_index(drop=True)))
    return out
