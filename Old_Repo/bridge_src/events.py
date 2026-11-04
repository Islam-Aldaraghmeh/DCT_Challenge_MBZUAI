"""
Real route launches and exits: the third, independent check of the conversion rates.

When a route starts or stops, its country's P2P changes by tens to hundreds of passengers a day for
reasons unrelated to hotel demand. For every such event the own-nationality hotel arrivals are compared
8 weeks after vs 8 weeks before (daily means, last year's after/before ratio removed) against the COUNTRY's
net P2P change over the same windows, so passengers who moved to the country's other routes do not count
as lost. Events of one country within 14 days are merged. Noise: the same hotel statistic at 60 ordinary
dates of the country (none within 90 days of an event) gives each event's standard error. The pooled rate
is the precision-weighted slope through the origin, with a bootstrap over events. Placebo: every event date
moved by +-26 weeks (research E10-C).

The rate measured this way is the response to a WHOLE route change (its passengers, its marketing, its
packages), while the bridge and the weekday barcode measure the response to one more passenger on a route
that exists. That they agree (9.6 vs 10.5 per 100, pooled) says the two are close on average.
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.reporting import route_ids
from Old_Repo.flight_src.utils import to_hotel_nationality

START, END = pd.Timestamp("2023-03-01"), pd.Timestamp("2026-01-01")      # event dates
WINDOW, GAP, MIN_P2P, MERGE = 56, 60, 20, 14
N_PLACEBO, AROUND = 60, 90
DAY = pd.Timedelta(days=1)


def window_change(S, t, window=WINDOW):
    """Daily mean over the `window` days from t minus the `window` days before it, times last year's
    after/before ratio (clipped 0.5-2) when a full year of history precedes the before-window."""
    W = window * DAY
    after, before = S.loc[t:t + W - DAY].mean(), S.loc[t - W:t - DAY].mean()
    if t - W - 364 * DAY >= S.index.min():
        Y = 364 * DAY
        ly_a, ly_b = S.loc[t - Y:t + W - DAY - Y].mean(), S.loc[t - W - Y:t - DAY - Y].mean()
        return after - before * (ly_a / ly_b.where(ly_b > 0)).clip(0.5, 2).fillna(1.0)
    return after - before


def frames(flight_grid, hotel):
    """Everything the measurements need: P2P per route and per country [date x ...], hotel arrivals per
    nationality [date x nationality], the raw route events, and the country of every route."""
    g = flight_grid.assign(rid=route_ids(flight_grid))
    op = g[g["operational"] == 1]
    days = pd.date_range(g["Date"].min(), g["Date"].max(), freq="D")
    P = op.pivot_table(index="Date", columns="rid", values="Total P2P", aggfunc="sum").reindex(days).fillna(0.0)
    O = op.pivot_table(index="Date", columns="rid", values="operational", aggfunc="max").reindex(days).fillna(0).astype(bool)
    country = op.drop_duplicates("rid").set_index("rid")["Departure Country Name"]
    H = hotel[hotel["series"] != "DOMESTIC"].pivot_table(index="date", columns="series", values="arrivals").asfreq("D")
    return dict(P=P, KS=P.T.groupby(country).sum().T, H=H, raw=_detect(P, O), country=country)


def _detect(P, O):
    """Raw events: one row per launch / exit (route, date, kind, own = the route's P2P/day in the window
    that defines it, negative for an exit)."""
    rows = []
    for r in P.columns:
        idx = O.index[O[r].to_numpy()]
        if len(idx) == 0:
            continue
        idle = (np.diff(idx.to_numpy()) / np.timedelta64(1, "D")).astype(int) - 1
        brk = np.flatnonzero(idle >= GAP)
        for s, e in zip(np.r_[0, brk + 1], np.r_[brk, len(idx) - 1]):
            first, stop = idx[s], idx[e] + DAY
            own = P[r].loc[first:first + WINDOW * DAY - DAY].mean()
            if START <= first <= END and own >= MIN_P2P:
                rows.append(dict(rid=r, date=first, kind="launch", own=own))
            own = P[r].loc[stop - WINDOW * DAY:stop - DAY].mean()
            if START <= stop <= END and own >= MIN_P2P:
                rows.append(dict(rid=r, date=stop, kind="exit", own=-own))
    return pd.DataFrame(rows).sort_values(["date", "rid"]).reset_index(drop=True)


def _merged(raw, country):
    """Events of one country within MERGE days of the cluster's first date -> one event at the largest
    member's date; kind 'swap' when launches and exits mix."""
    ev = raw.assign(country=raw["rid"].map(country)).sort_values(["country", "date"])
    clusters = []
    for _, x in ev.groupby("country"):
        cur = []
        for _, e in x.iterrows():
            if cur and (e["date"] - cur[0]["date"]).days > MERGE:
                clusters.append(cur)
                cur = []
            cur.append(e)
        clusters.append(cur)
    out = []
    for cl in clusters:
        a = max(cl, key=lambda e: abs(e["own"]))
        kinds = {e["kind"] for e in cl}
        out.append(dict(country=a["country"], date=a["date"], kind=kinds.pop() if len(kinds) == 1 else "swap",
                        routes=[e["rid"] for e in cl]))
    return out


def _ordinary_dates(raw, country, c):
    days = pd.date_range(START, END, freq="D")
    ok = np.ones(len(days), bool)
    for d in raw.loc[raw["rid"].map(country) == c, "date"]:
        ok &= np.abs((days - d).days) > AROUND
    days = days[ok]
    return days[np.unique(np.linspace(0, len(days) - 1, N_PLACEBO).round().astype(int))] if len(days) >= 10 else days[:0]


def country_events(fr):
    """One row per country event with a hotel series: x = the country's net P2P change per day, y = the
    own-nationality hotel arrivals change per day, se = sd of y at ordinary dates of the country."""
    P, KS, H, raw, country = (fr[k] for k in ("P", "KS", "H", "raw", "country"))
    noise, rows = {}, []
    for e in _merged(raw, country):
        c, nat = e["country"], to_hotel_nationality(e["country"])
        if nat not in H.columns:
            continue
        if c not in noise:
            pick = _ordinary_dates(raw, country, c)
            noise[c] = float(np.std([window_change(H[[nat]], d).iloc[0] for d in pick])) if len(pick) else np.nan
        if not np.isfinite(noise[c]) or noise[c] <= 0:
            continue
        rows.append(dict(country=c, nationality=nat, date=e["date"], kind=e["kind"], routes=len(e["routes"]),
                         gross=float(window_change(P[e["routes"]], e["date"]).sum()),
                         x=float(window_change(KS[[c]], e["date"]).iloc[0]),
                         y=float(window_change(H[[nat]], e["date"]).iloc[0]), se=noise[c]))
    return pd.DataFrame(rows)


def pooled_rate(ev, n_boot=2000, seed=0):
    """100 x the precision-weighted slope of y on x through the origin, with a bootstrap-over-events
    90% interval: (rate, low, high)."""
    x, y, w = ev["x"].to_numpy(float), ev["y"].to_numpy(float), 1 / ev["se"].to_numpy(float) ** 2
    rate = lambda i: 100 * (w[i] * x[i] * y[i]).sum() / (w[i] * x[i] ** 2).sum()
    rng = np.random.default_rng(seed)
    boot = [rate(rng.integers(0, len(x), len(x))) for _ in range(n_boot)]
    return float(rate(np.arange(len(x)))), float(np.percentile(boot, 5)), float(np.percentile(boot, 95))


def implied_rate(ev, rate_per_passenger):
    """A rate table's prediction (per passenger, by nationality) pooled with the event weights, per 100."""
    k = ev["nationality"].map(rate_per_passenger)
    w, m = 1 / ev["se"] ** 2, ev["nationality"].map(rate_per_passenger).notna()
    return float(100 * (w * ev["x"] ** 2 * k)[m].sum() / (w * ev["x"] ** 2)[m].sum())


def shifted(fr, ev, weeks=26):
    """The placebo: every event date moved by +-`weeks`, x and y recomputed at the moved date (moved dates
    within 56 days of a real event of the country dropped). Returns {'+26 weeks': table, '-26 weeks': table}."""
    KS, H, raw, country = (fr[k] for k in ("KS", "H", "raw", "country"))
    last = H.index.max() - WINDOW * DAY
    out = {}
    for label, shift in ((f"+{weeks} weeks", pd.Timedelta(weeks=weeks)), (f"-{weeks} weeks", -pd.Timedelta(weeks=weeks))):
        rows = []
        for _, e in ev.iterrows():
            t = e["date"] + shift
            real = raw.loc[raw["rid"].map(country) == e["country"], "date"]
            if not (START <= t <= min(END, last)) or (np.abs((real - t).dt.days) <= WINDOW).any():
                continue
            rows.append(dict(country=e["country"], nationality=e["nationality"], date=t, kind=e["kind"],
                             x=float(window_change(KS[[e["country"]]], t).iloc[0]),
                             y=float(window_change(H[[e["nationality"]]], t).iloc[0]), se=e["se"]))
        out[label] = pd.DataFrame(rows)
    return out
