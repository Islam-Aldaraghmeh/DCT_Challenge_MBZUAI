"""
Is the flight bridge useful? Test set for the simulator's forecast period (all models are
trained on data before it), one row per international nationality and day:

    actual                     hotel arrivals in the test files
    hotel only                 hotel model forecast, made at the forecast start
    + bridge (forecast P2P)    hotel forecast corrected with the flight model's P2P - what a
                               planner has in advance (the schedule is known, passengers are not)
    + bridge (actual P2P)      corrected with the P2P that actually flew - the ceiling

    sim = Simulator.load()
    test = bridge_test_set(sim)
    bridge_scores(test)
"""
import numpy as np
import pandas as pd

from bridge_src.signals import normal_p2p

FORECASTS = ["hotel only", "+ bridge (forecast P2P)", "+ bridge (actual P2P)"]
FREQS = {"day": None, "week": "W-SUN", "month": "M"}


def bridge_test_set(sim):
    if sim.hotel_test is None:
        raise ValueError("The test files are needed (Data/data international_test.xlsx)")
    dates, series = sim.engine.dates, sim.series
    intl = [i for i, s in enumerate(series) if s != "DOMESTIC"]
    nats = [series[i] for i in intl]
    actual = (sim.hotel_test.pivot_table(index="date", columns="series", values="arrivals")
              .reindex(index=dates, columns=nats).fillna(0.0))
    t = pd.DataFrame({"date": np.repeat(dates, len(nats)), "nationality": np.tile(nats, len(dates)),
                      "actual": actual.to_numpy().ravel(),
                      "hotel only": sim.engine.arrivals[:, intl].ravel(),
                      "+ bridge (forecast P2P)": sim.guests_with_flights("forecast")[0][:, intl].ravel(),
                      "+ bridge (actual P2P)": sim.guests_with_flights("actual")[0][:, intl].ravel()})

    # the nationality's own-country P2P: actual, forecast and "normal" (what the bridge compares with)
    country = t["nationality"].map(sim._nat2country)
    for col in ("own P2P actual", "own P2P forecast", "own P2P normal"):
        t[col] = np.nan
    for c in country.dropna().unique():
        m = (country == c).to_numpy()
        d = t.loc[m, "date"]
        t.loc[m, "own P2P actual"] = sim.country_p2p("actual")[c].reindex(d).to_numpy()
        t.loc[m, "own P2P forecast"] = sim.country_p2p("forecast")[c].reindex(d).to_numpy()
        keys = pd.DataFrame({"origin": sim.start, "date": d.to_numpy(), "country": c})
        t.loc[m, "own P2P normal"] = normal_p2p(sim.country_p2p("actual")[[c]], keys)
    return t


def _wape(pred, actual):
    return 100 * np.abs(pred - actual).sum() / actual.sum()


def bridge_scores(test):
    """WAPE % of each forecast against actual arrivals: the all-nationality total and per
    nationality, per day / week / month; bias % over the whole period; and how the
    own-country P2P forecast compares with actual P2P."""
    cols = ["actual"] + FORECASTS
    rows = {}
    for freq, rule in FREQS.items():
        period = test["date"] if rule is None else test["date"].dt.to_period(rule).dt.start_time
        total = test.groupby(period)[cols].sum()
        by_nat = test.groupby([period, test["nationality"]])[cols].sum()
        rows[f"total per {freq}"] = {f: _wape(total[f], total["actual"]) for f in FORECASTS}
        rows[f"nationality x {freq}"] = {f: _wape(by_nat[f], by_nat["actual"]) for f in FORECASTS}
    rows["bias (whole period)"] = {f: 100 * (test[f].sum() / test["actual"].sum() - 1) for f in FORECASTS}
    scores = pd.DataFrame(rows).T
    scores["gain from bridge, forecast P2P"] = scores["hotel only"] - scores["+ bridge (forecast P2P)"]
    scores["gain from bridge, actual P2P"] = scores["hotel only"] - scores["+ bridge (actual P2P)"]
    scores.loc["bias (whole period)", ["gain from bridge, forecast P2P", "gain from bridge, actual P2P"]] = np.nan
    return scores.round(2)


def p2p_scores(test):
    """Own-country P2P (countries with a matching nationality): WAPE % of the flight model's
    forecast and of the bridge's 'normal' level against actual P2P."""
    t = test.dropna(subset=["own P2P actual"]).drop_duplicates(["date", "nationality"])
    out = {}
    for freq, rule in FREQS.items():
        period = t["date"] if rule is None else t["date"].dt.to_period(rule).dt.start_time
        g = t.groupby([period, t["nationality"]])[["own P2P actual", "own P2P forecast", "own P2P normal"]].sum()
        out[f"country x {freq}"] = {"flight model": _wape(g["own P2P forecast"], g["own P2P actual"]),
                                    "normal (last year x trend)": _wape(g["own P2P normal"], g["own P2P actual"])}
    return pd.DataFrame(out).T.round(2)
