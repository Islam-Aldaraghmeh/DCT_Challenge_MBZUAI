"""
Stage 4 - the link: the conversion rate table every planner-facing path uses. Hotel arrivals per extra P2P
passenger from a departure country, for its own nationality (measured).

OWN NATIONALITY. Two independent measurements of the same rate, each with an error:
    bridge    bridge.py            (rate = own_0 + own_1, error = sd over the resampled-week re-estimates)
    weekday   weekday_barcode.py   (rate_01, error se_01)
They are combined by precision (inverse-variance weights: the more precise one counts more). When they disagree
more than their errors allow (Cochran's Q test), a between-method variance tau^2 (DerSimonian-Laird) is added,
so the range widens instead of hiding the disagreement. Rates are kept in [0, 1]; low / high = central -/+ 1.28
sd (an 80% range). No pooling across markets: markets of one region differ up to eightfold (UK 0.5 vs Austria
0.08), so a regional prior would drag well-measured markets toward a mean that means little.
Nationalities without an own-country route get their region's median (all markets' median if the region has
fewer than 2 measured).

OTHER NATIONALITIES: not estimated (other_nationalities.py); the table only carries each country's non-own
resident share, for a planner who states a rate.

    table = load_rate_table()      # cached: stage4/rate_table, one row per hotel nationality
"""
import numpy as np
import pandas as pd
from scipy.stats import chi2

import cache
from stage1_load.load_hotels import load_train
from stage4_link.bridge import load_bridge, load_bridge_draws
from stage4_link.other_nationalities import add_non_own_share
from stage4_link.regions import region_of
from stage4_link.weekday_barcode import load_weekday_rates

LEVELS = ["low", "central", "high"]      # the own rate's 80% range: central -/+ 1.28 sd

Z80 = 1.2816                      # +/- 1.2816 sd covers 80% of a normal distribution
SE_FLOOR = 0.01                   # no measurement is treated as more precise than 0.01 per passenger
MISSING_BRIDGE_SD = 0.05          # a bridge rate without re-estimates (none in practice)
AGREEMENT_P = 0.05                # below this, the two measurements disagree


def pool(rates, errors):
    """
    Inverse-variance mean of estimates with errors. Adds a between-estimate variance tau^2 when they disagree
    (DerSimonian-Laird). Returns (mean, sd, tau2, p-value of the agreement test; NaN for a single estimate).
    """
    rates = np.asarray(rates, float)
    errors = np.maximum(np.asarray(errors, float), SE_FLOOR)
    weights = 1 / errors ** 2
    mean = (weights * rates).sum() / weights.sum()
    q = (weights * (rates - mean) ** 2).sum()              # Cochran's Q: how far apart, in error units
    degrees = len(rates) - 1
    if degrees > 0:
        denominator = weights.sum() - (weights ** 2).sum() / weights.sum()
        tau2 = max(0.0, (q - degrees) / denominator)
        p_value = float(chi2.sf(q, degrees))
    else:
        tau2 = 0.0
        p_value = np.nan
    weights_with_tau = 1 / (errors ** 2 + tau2)
    pooled_mean = (weights_with_tau * rates).sum() / weights_with_tau.sum()
    pooled_sd = np.sqrt(1 / weights_with_tau.sum())
    return pooled_mean, pooled_sd, tau2, p_value


def combine(coefficients, draws, weekday):
    """One row per nationality with a bridge: both measurements, the combined rate, its range and agreement."""
    bridge_rate = coefficients.sum(axis=1)
    bridge_sd = draws.sum(axis=1).groupby(level="series").std().reindex(bridge_rate.index)
    table = pd.DataFrame({"bridge": bridge_rate, "bridge_sd": bridge_sd.fillna(MISSING_BRIDGE_SD)})
    table["weekday"] = weekday["rate_01"].astype(float).reindex(table.index)
    table["weekday_sd"] = weekday["se_01"].astype(float).reindex(table.index)
    next_day = coefficients["own_1"] / bridge_rate.replace(0, np.nan)
    table["next_day_share"] = next_day.fillna(0.0).reindex(table.index)

    pooled = {}
    for nationality, row in table.iterrows():
        rates, errors = [row["bridge"]], [row["bridge_sd"]]
        if pd.notna(row["weekday"]):
            rates.append(row["weekday"])
            errors.append(row["weekday_sd"])
        pooled[nationality] = pool(rates, errors)
    pooled = pd.DataFrame(pooled, index=["combined", "combined_sd", "tau2", "agreement_p"]).T
    table = table.join(pooled)

    table["region"] = [region_of(name) for name in table.index]
    table["rate"] = table["combined"].clip(0, 1)
    table["rate_sd"] = table["combined_sd"]
    table["low"] = (table["rate"] - Z80 * table["rate_sd"]).clip(0, 1)
    table["high"] = (table["rate"] + Z80 * table["rate_sd"]).clip(0, 1)
    table["methods agree"] = table["agreement_p"].isna() | (table["agreement_p"] >= AGREEMENT_P)
    return table.sort_values("rate", ascending=False)


def own_rate_table(combined, nationalities):
    """One row per hotel nationality: low / central / high own rate, where it came from, the measurements."""
    names = sorted(set(nationalities) | set(combined.index))
    table = pd.DataFrame(index=pd.Index(names, name="series"))
    table["region"] = [region_of(name) for name in table.index]
    is_measured = table.index.isin(combined.index)
    table["source"] = np.where(is_measured, "measured (bridge + weekday)", "region median")
    table["low"] = combined["low"].reindex(table.index)
    table["central"] = combined["rate"].reindex(table.index)
    table["high"] = combined["high"].reindex(table.index)
    for column in ["bridge", "weekday", "rate_sd", "agreement_p", "methods agree", "next_day_share"]:
        table[column] = combined[column].reindex(table.index)
    table["next_day_share"] = table["next_day_share"].fillna(0.0)

    measured = table[is_measured]
    for name in table.index[~is_measured]:
        same_region = measured[measured["region"] == table.at[name, "region"]]
        if len(same_region) >= 2:
            pool_of = same_region
        else:
            pool_of = measured
        table.loc[name, LEVELS] = pool_of[LEVELS].median().to_numpy()
    table[LEVELS] = table[LEVELS].astype(float)
    return table


def fallback_rates(table, region):
    """(low, central, high) for a nationality the table has no row for (e.g. a country new to the data):
    its region's median of the measured rates."""
    measured = table[table["source"] != "region median"]
    same_region = measured[measured["region"] == region]
    if len(same_region) >= 2:
        return tuple(same_region[LEVELS].median())
    return tuple(measured[LEVELS].median())


def load_combined(force=False):
    def build():
        return combine(load_bridge(), load_bridge_draws(), load_weekday_rates())
    return cache.cached("stage4/combined_rates", build, force=force)


def load_rate_table(force=False):
    """One row per international hotel nationality (45): own rates + the non-own resident share."""
    def build():
        hotel = load_train()
        nationalities = sorted(hotel.loc[hotel["series"] != "DOMESTIC", "series"].unique())
        table = own_rate_table(load_combined(), nationalities)
        return add_non_own_share(table)
    return cache.cached("stage4/rate_table", build, force=force)
