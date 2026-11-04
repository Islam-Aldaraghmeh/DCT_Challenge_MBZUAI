"""
Conversion rates: extra hotel arrivals per extra P2P passenger from a departure country, split into the
country's own nationality and all other nationalities.

OWN NATIONALITY - measured two independent ways and combined:
    bridge   how the hotel model's out-of-sample arrival error moved with the country's P2P surprise
             (bridge/model; range = re-estimates on resampled weeks)
    weekday  how the nationality's within-week check-in shape follows the country's flight weekdays
             (bridge/weekday; demand cannot fake it)
    Each is a noisy measurement k_i +/- se_i of the same rate. They are combined by precision
    (inverse-variance). When they disagree more than their errors allow (Cochran's Q), a between-method
    variance tau^2 (DerSimonian-Laird) is added, so the range widens instead of hiding the disagreement.
    Rates are kept in [0, 1]: one extra passenger brings at most one hotel arrival. low / high = central
    -/+ 1.28 sd (an 80% range). No pooling across markets: markets in one region differ up to eightfold
    (UK 0.5 vs Austria 0.08), so a region prior would only drag well-measured markets toward a mean that
    means little. Nationalities without an own-country route (and countries new to the data) get their
    region's median.

OTHER NATIONALITIES - an assumption, because the data cannot identify it (research E9: 9.6 per 100 non-own
    passengers, bootstrap 80% range 0-22, not distinguishable from zero or from a placebo):
        other arrivals = P2P x non-own share of the country's residents (UN migrant stock 2024)
                             x OTHER_RATE
    The UN resident mix also splits "other" by nationality; a planner's passenger mix overrides it.

TIMING - next_day_share: the part of the effect that lands the day after the flight (from the bridge's
    same-day / next-day coefficients), used so that every path applies the same rate the same way.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import chi2

from Old_Repo.bridge_src.aggregate import region_of
from Old_Repo.flight_src.utils import to_hotel_nationality

MIX_PATH = Path(__file__).parents[1] / "attributes" / "passenger_mix_un2024.csv"
OTHER_RATE = (0.0, 0.096, 0.224)       # hotel arrivals per non-own passenger: low, central, high
Z80 = 1.2816                            # 80% range
SE_FLOOR = 0.01                         # no measurement is more precise than this (per passenger)
LEVELS = ["low", "central", "high"]


def load_mix(path=MIX_PATH):
    """[departure country x hotel nationality]: share of the country's residents (UN IMS 2024)."""
    return pd.read_csv(path, index_col=0)


# ---------------------------------------------------------------------
# Combining the two measurements
# ---------------------------------------------------------------------

def _pool(k, se):
    """Inverse-variance mean of estimates k with errors se; adds a between-estimate variance when they
    disagree (DerSimonian-Laird). Returns mean, sd, tau2, p-value of the agreement test."""
    k, se = np.asarray(k, float), np.maximum(np.asarray(se, float), SE_FLOOR)
    w = 1 / se ** 2
    mean = (w * k).sum() / w.sum()
    q = (w * (k - mean) ** 2).sum()
    df = len(k) - 1
    tau2 = max(0.0, (q - df) / (w.sum() - (w ** 2).sum() / w.sum())) if df > 0 else 0.0
    p = float(chi2.sf(q, df)) if df > 0 else np.nan
    w2 = 1 / (se ** 2 + tau2)
    return (w2 * k).sum() / w2.sum(), np.sqrt(1 / w2.sum()), tau2, p


def combine(bridge, draws, weekday):
    """
    bridge: FlightHotelBridge (coef_ per nationality: own_0, own_1); draws: its bootstrap (series, draw) rows;
    weekday: weekday_rates() table. Returns one row per measured nationality, rates per passenger.
    """
    coef = bridge.coefficients()
    b = coef.sum(axis=1).rename("bridge")
    b_sd = draws.sum(axis=1).groupby(level="series").std().reindex(b.index).fillna(0.05)
    t = pd.DataFrame({"bridge": b, "bridge_sd": b_sd})
    t["weekday"] = weekday["rate_01"].reindex(t.index)
    t["weekday_sd"] = weekday["se_01"].reindex(t.index)
    t["next_day_share"] = (coef["own_1"] / coef.sum(axis=1).replace(0, np.nan)).fillna(0.0).reindex(t.index)
    pooled = {}
    for n, r in t.iterrows():
        ks, ses = [r["bridge"]], [r["bridge_sd"]]
        if pd.notna(r["weekday"]):
            ks.append(r["weekday"]); ses.append(r["weekday_sd"])
        pooled[n] = _pool(ks, ses)
    p = pd.DataFrame(pooled, index=["combined", "combined_sd", "tau2", "agreement_p"]).T
    t = t.join(p)
    t["region"] = [region_of(n) for n in t.index]
    t["rate"], t["rate_sd"] = t["combined"].clip(0, 1), t["combined_sd"]
    t["low"] = (t["rate"] - Z80 * t["rate_sd"]).clip(0, 1)
    t["high"] = (t["rate"] + Z80 * t["rate_sd"]).clip(0, 1)
    t["methods agree"] = t["agreement_p"].isna() | (t["agreement_p"] >= 0.05)
    return t.sort_values("rate", ascending=False)


# ---------------------------------------------------------------------
# The table every planner-facing path uses
# ---------------------------------------------------------------------

def rate_table(combined, nationalities, mix=None, other_rate=OTHER_RATE):
    """
    One row per hotel nationality (and any extra names): own-nationality rate low / central / high per
    passenger, where it came from, the next-day share, and the "other nationalities" rate per passenger
    of that nationality's country (non-own resident share x OTHER_RATE).
    """
    mix = load_mix() if mix is None else mix
    t = pd.DataFrame(index=sorted(set(nationalities) | set(combined.index)))
    t.index.name = "series"
    t["region"] = [region_of(n) for n in t.index]
    t["source"] = np.where(t.index.isin(combined.index), "measured (bridge + weekday)", "region median")
    for c in ("low", "central", "high"):
        t[c] = combined["rate" if c == "central" else c].reindex(t.index)
    for c in ("bridge", "weekday", "rate_sd", "agreement_p", "methods agree", "next_day_share"):
        t[c] = combined[c].reindex(t.index)
    t["next_day_share"] = t["next_day_share"].fillna(0.0)
    measured = t[t["source"] != "region median"]
    for n in t.index[t["source"] == "region median"]:
        same = measured[measured["region"] == t.at[n, "region"]]
        pool = same if len(same) >= 2 else measured
        t.loc[n, ["low", "central", "high"]] = pool[["low", "central", "high"]].median().to_numpy()
    own_share = {to_hotel_nationality(c): mix.at[c, to_hotel_nationality(c)] for c in mix.index
                 if to_hotel_nationality(c) in mix.columns}
    t["non_own_share"] = pd.Series(own_share).reindex(t.index).rsub(1).fillna(1 - float(np.median(list(own_share.values()))))
    for l, r in zip(LEVELS, other_rate):
        t[f"other {l}"] = t["non_own_share"] * r
    t[["low", "central", "high"]] = t[["low", "central", "high"]].astype(float)
    return t


def fallback_rates(table, region):
    """(low, central, high) per passenger for a nationality the table has no row for: its region's median."""
    est = table[table["source"] != "region median"]
    same = est[est["region"] == region]
    return tuple((same if len(same) >= 2 else est)[LEVELS].median())


def other_mix(mix, country):
    """{nationality: share of the country's passengers} for nationalities other than the country's own,
    from the UN resident mix (empty for a country not in it)."""
    if country not in mix.index:
        return {}
    row = mix.loc[country].drop(to_hotel_nationality(country), errors="ignore")
    return {n: float(v) for n, v in row.items() if v > 0}


# ---------------------------------------------------------------------
# Attribution of a day's (or a scenario's) passengers
# ---------------------------------------------------------------------

def _as_series(p2p):
    """P2P per departure country from a Series, dict, or a table with country and P2P columns."""
    if isinstance(p2p, pd.DataFrame):
        country = "country" if "country" in p2p else "Departure Country Name"
        value = next(c for c in ("p2p_change", "p2p", "Total P2P") if c in p2p)
        return p2p.groupby(country)[value].sum()
    return pd.Series(p2p, dtype=float)


def flight_arrivals(p2p, table, hotel_arrivals=None):
    """
    Hotel arrivals brought by these passengers, per departure country and in total: own nationality,
    other nationalities (pooled) and both, each low / central / high. With `hotel_arrivals` (per
    nationality over the same days) own arrivals are capped at the nationality's arrivals and the TOTAL row
    gets the hotel's arrivals and the part not from these flights. Use periods of a week or more.
    """
    p = _as_series(p2p)
    nat = pd.Series({c: to_hotel_nationality(c) for c in p.index})
    missing = sorted(set(nat) - set(table.index))
    if missing:
        raise ValueError(f"No rates for {missing}")
    r = table.loc[nat.to_numpy()].set_axis(p.index)
    out = pd.DataFrame({"nationality": nat, "P2P": p})
    for l in LEVELS:
        own = p * r[l]
        if hotel_arrivals is not None:
            own = np.minimum(own, nat.map(hotel_arrivals).fillna(np.inf))
        out[f"own {l}"], out[f"other {l}"] = own, p * r[f"other {l}"]
    for kind in ("own", "other"):                            # fewer passengers: low = the larger loss
        lo, hi = out[f"{kind} low"], out[f"{kind} high"]
        out[f"{kind} low"], out[f"{kind} high"] = np.minimum(lo, hi), np.maximum(lo, hi)
    for l in LEVELS:
        out[f"total {l}"] = out[f"own {l}"] + out[f"other {l}"]
    out = out.sort_values("total central", ascending=False, key=abs)
    out.loc["TOTAL"] = out.drop(columns="nationality").sum()
    out.loc["TOTAL", "nationality"] = "all"
    if hotel_arrivals is not None:
        out.loc["TOTAL", "hotel arrivals (all nationalities)"] = float(pd.Series(hotel_arrivals).sum())
        out.loc["TOTAL", "not from these flights"] = out.at["TOTAL", "hotel arrivals (all nationalities)"] - out.at["TOTAL", "total central"]
    return out


def other_by_nationality(p2p, table, mix=None, level="central"):
    """The pooled "other" arrivals split by nationality with the UN resident mix (own nationality excluded);
    nationalities outside the hotel's list are 'not in hotel data'."""
    mix = load_mix() if mix is None else mix
    p = _as_series(p2p)
    out = pd.Series(0.0, index=list(mix.columns) + ["not in hotel data"])
    for c, n in p.items():
        row = table.loc[to_hotel_nationality(c)]
        other = n * row[f"other {level}"]
        shares = other_mix(mix, c)
        tracked = sum(shares.values())
        for nat, s in shares.items():
            out[nat] += other * s / row["non_own_share"]
        out["not in hotel data"] += other * max(1 - tracked / row["non_own_share"], 0.0) if row["non_own_share"] > 0 else 0.0
    return out[out > 0].sort_values(ascending=False)
