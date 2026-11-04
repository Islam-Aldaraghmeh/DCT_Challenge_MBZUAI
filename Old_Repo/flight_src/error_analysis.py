"""
Error analysis on scored rows (rows + prediction columns).
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.utils import wape


def _summary(g, pred_col):
    err = g[pred_col] - g["p2p"]
    return pd.Series({
        "route_days": len(g),
        "actual_p2p": g["p2p"].sum(),
        "wape": wape(g[pred_col], g["p2p"]),
        "bias_pct": 100 * err.sum() / max(g["p2p"].sum(), 1e-9),   # + = over-forecast
        "share_of_total_error": np.abs(err).sum(),
    })


def error_by(scored, by, pred_col="p2p_hat"):
    """WAPE, bias and share of total absolute error for any grouping,
    e.g. by="route_id", "airline_type", "Departure Country Name", "month"."""
    s = scored.copy()
    if by == "month":
        s["month"] = s["date"].dt.to_period("M")
    out = s.groupby(by).apply(_summary, pred_col=pred_col, include_groups=False)
    out["share_of_total_error"] = 100 * out["share_of_total_error"] / out["share_of_total_error"].sum()
    return out.sort_values("share_of_total_error", ascending=False)


def worst_windows(scored, n=20, pred_col="p2p_hat", min_actual=500):
    """Forecast windows (route x origin) with the highest WAPE."""
    g = scored.groupby(["route_id", "origin"]).apply(
        _summary, pred_col=pred_col, include_groups=False)
    g = g[g["actual_p2p"] >= min_actual]
    return g.sort_values("wape", ascending=False).head(n)


def best_windows(scored, n=20, pred_col="p2p_hat", min_actual=500):
    """Forecast windows (route x origin) with the lowest WAPE."""
    g = scored.groupby(["route_id", "origin"]).apply(
        _summary, pred_col=pred_col, include_groups=False)
    g = g[g["actual_p2p"] >= min_actual]
    return g.sort_values("wape", ascending=True).head(n)


def plot_route_forecast(scored, route_id, origin=None, pred_col="p2p_hat", ax=None):
    """Actual vs forecast for one route from one origin (default: first),
    with the quantile band if the model produced one."""
    import matplotlib.pyplot as plt

    s = scored[scored["route_id"] == route_id]
    origin = pd.Timestamp(origin) if origin is not None else s["origin"].min()
    s = s[s["origin"] == origin].sort_values("date")

    ax = ax or plt.subplots(figsize=(10, 4))[1]
    ax.plot(s["date"], s["p2p"], "o-", label="actual", ms=3)
    ax.plot(s["date"], s[pred_col], "o-", label="forecast", ms=3)
    lo = [c for c in s.columns if c.startswith("p2p_q") and int(c[5:]) < 50]
    hi = [c for c in s.columns if c.startswith("p2p_q") and int(c[5:]) > 50]
    if lo and hi:
        ax.fill_between(s["date"], s[lo[0]], s[hi[-1]], alpha=0.2, label="band")
    ax.set_title(f"{route_id}  (origin {origin.date()}, WAPE {wape(s[pred_col], s['p2p']):.1f}%)")
    ax.legend()
    return ax
