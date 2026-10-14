"""
Real route launches and exits, and the hotel response they caused.

For each event (a route starting after 60 days without service, or stopping
for at least 60 days), inside the hotel data period:
    p2p_change   = the route's average daily P2P after a launch (or minus
                   the average before an exit), 8-week windows
    hotel_change = change in the route nationality's daily hotel arrivals
                   (8 weeks after vs 8 weeks before), with that nationality's
                   own seasonal change in the same weeks last year removed
Launches / exits from the same country within 14 days are merged.
"""
import numpy as np
import pandas as pd

from bridge_src.aggregate import region_of
from bridge_src.route_link import CONVERSION, VISITOR
from flight_src.reporting import route_ids
from flight_src.utils import to_hotel_nationality


def route_events(flight_grid, hotel_grid, window=56, min_size=20, merge_days=14):
    g = flight_grid.assign(rid=route_ids(flight_grid))
    op = g[g["operational"] == 1]
    days = pd.date_range(g["Date"].min(), g["Date"].max(), freq="D")
    P = op.pivot_table(index="Date", columns="rid", values="Total P2P", aggfunc="sum").reindex(days).fillna(0)
    O = P > 0
    country = op.drop_duplicates("rid").set_index("rid")["Departure Country Name"]
    H = hotel_grid.pivot_table(index="date", columns="series", values="arrivals").asfreq("D").fillna(0)
    lo = max(pd.Timestamp("2023-03-15"), H.index.min() + pd.Timedelta(days=364 + window))
    hi = H.index.max() - pd.Timedelta(days=window)
    W, D = pd.Timedelta(days=window), pd.Timedelta(days=1)

    found = []
    for r in P.columns:
        on = O[r]
        first, last = on.idxmax(), on[::-1].idxmax()
        if lo <= first <= hi and not on[first - pd.Timedelta(days=60):first - D].any() and on[first:first + W - D].mean() >= 0.4:
            found.append((country[r], first, P[r][first:first + W - D].mean()))
        stop = last + D
        if lo <= stop <= hi and not on[stop:stop + pd.Timedelta(days=59)].any() and on[stop - W:stop - D].mean() >= 0.4:
            found.append((country[r], stop, -P[r][stop - W:stop - D].mean()))
    ev = pd.DataFrame(found, columns=["country", "date", "p2p_change"])
    ev = ev[ev["p2p_change"].abs() >= min_size].sort_values(["country", "date"])

    merged = []
    for c, x in ev.groupby("country"):
        cur = None
        for _, e in x.iterrows():
            if cur is not None and (e["date"] - cur["date"]).days <= merge_days:
                cur["p2p_change"] += e["p2p_change"]
            else:
                if cur is not None:
                    merged.append(cur)
                cur = e.to_dict()
        merged.append(cur)
    ev = pd.DataFrame(merged)
    ev["nationality"] = ev["country"].map(to_hotel_nationality)
    ev = ev[ev["nationality"].isin(H.columns)].reset_index(drop=True)

    def mean(t, a, b, shift=0):
        return H.loc[t + pd.Timedelta(days=a - shift):t + pd.Timedelta(days=b - shift)]
    change = []
    for _, e in ev.iterrows():
        n, t = e["nationality"], e["date"]
        before, after = mean(t, -window, -1)[n].mean(), mean(t, 0, window - 1)[n].mean()
        ly_b, ly_a = mean(t, -window, -1, 364)[n].mean(), mean(t, 0, window - 1, 364)[n].mean()
        ratio = np.clip(ly_a / ly_b, 0.5, 2) if ly_b > 0 else 1.0
        change.append(after - before * ratio)
    ev["hotel_change"] = change
    ev["kind"] = np.where(ev["p2p_change"] > 0, "launch", "exit")
    ev["region"] = ev["country"].map(region_of)
    return ev


def measured_rate(events, n_boot=2000, seed=0):
    """Hotel arrivals per 100 route passengers across events (slope through
    zero), with a bootstrap 90% interval over events."""
    x, y = events["p2p_change"].to_numpy(), events["hotel_change"].to_numpy()
    rate = lambda i: 100 * (x[i] * y[i]).sum() / (x[i] ** 2).sum()
    rng = np.random.default_rng(seed)
    boot = [rate(rng.integers(0, len(x), len(x))) for _ in range(n_boot)]
    return rate(np.arange(len(x))), np.percentile(boot, 5), np.percentile(boot, 95)


def simulator_rate(events, factors, conversion=CONVERSION):
    """The simulator's conversion rate for the same events (low / central /
    high, per 100 passengers), weighted by event size."""
    w = events["p2p_change"].abs()
    season = [factors.at[d.month, r] if r in factors.columns else 1.0 for d, r in zip(events["date"], events["region"])]
    out = {}
    for k, name in enumerate(("low", "central", "high")):
        rates = np.array([conversion.get(r, VISITOR)[k] for r in events["region"]]) * np.array(season)
        out[name] = float(np.average(rates, weights=w))
    return out
