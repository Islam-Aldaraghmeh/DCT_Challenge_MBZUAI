"""Scenario results: one daily table (nationality x day), many views."""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

LEVELS = ("low", "central", "high")
DIMS = {"day": "date", "week": "week", "month": "month", "segment": "segment", "region": "region",
        "nationality": "nationality"}


def aggregate(daily, dims, values):
    """Sum `values` over the given dims ('day', 'week', 'month', 'region', 'nationality')."""
    unknown = [d for d in dims if d not in DIMS]
    if unknown:
        raise ValueError(f"Unknown dimension(s) {unknown}. Use: {list(DIMS)}")
    d = daily.assign(week=daily["date"].dt.to_period("W-SUN").dt.start_time,
                     month=daily["date"].dt.to_period("M").dt.start_time)
    if "nationality" in dims:                       # domestic guests are a segment, not a nationality
        d = d[d["segment"] == "international"]
    if not dims:
        return d[values].sum().to_frame("total").T
    return d.groupby([DIMS[x] for x in dims])[values].sum()


class Result:
    """
    daily: one row per guest series and day (segment: international nationalities or
    domestic) - baseline_arrivals, baseline_guests and,
    for each conversion level (low / central / high), arrivals_<level>, guests_<level>.
    Guest nights over a period = the sum of daily guests in house.
    """

    def __init__(self, name, daily, routes, notes=None):
        self.name, self.daily, self.routes_daily, self.notes = name, daily, routes, notes or []

    # ---- views ------------------------------------------------------
    def by(self, *dims, metric=None):
        """Baseline and change by any dims, e.g. by('month'), by('month', 'region')."""
        cols = (["baseline_arrivals", "baseline_guests"] + [f"arrivals_{l}" for l in LEVELS]
                + [f"guests_{l}" for l in LEVELS])
        a = aggregate(self.daily, dims, cols)
        out = pd.DataFrame(index=a.index)
        for name, base, pre in (("arrivals", "baseline_arrivals", "arrivals_"), ("guest_nights", "baseline_guests", "guests_")):
            if metric and metric != name:
                continue
            out[f"{name} baseline"] = a[base]
            for l in LEVELS:
                out[f"{name} change ({l})"] = a[pre + l] - a[base]
            out[f"{name} change %"] = 100 * out[f"{name} change (central)"] / a[base].replace(0, np.nan)
        return out

    def summary(self):
        """Totals over the whole period."""
        t = self.by().iloc[0]
        rows = {}
        if len(self.routes_daily):
            r = self.routes_daily
            rows["P2P passengers (edited routes)"] = {"baseline": r["p2p_before"].sum(), "change (low)": r["net change"].sum(),
                                                      "change (central)": r["net change"].sum(), "change (high)": r["net change"].sum(),
                                                      "change %": np.nan}
        for name, label in (("arrivals", "hotel arrivals"), ("guest_nights", "guest nights")):
            rows[label] = {"baseline": t[f"{name} baseline"], **{f"change ({l})": t[f"{name} change ({l})"] for l in LEVELS},
                           "change %": t[f"{name} change %"]}
        t = pd.DataFrame(rows).T
        counts = [c for c in t.columns if c != "change %"]
        t[counts] = t[counts].astype(float).round(0)
        t["change %"] = t["change %"].astype(float).round(3)
        return t

    def routes(self, freq="month"):
        """P2P before / after per edited route ('day', 'week' or 'month')."""
        r = self.routes_daily
        if r.empty:
            return r
        key = {"day": r["date"], "week": r["date"].dt.to_period("W-SUN").dt.start_time,
               "month": r["date"].dt.to_period("M").dt.start_time}[freq]
        return r.groupby(["route_id", key.rename(freq)])[["p2p_before", "p2p_after", "change", "net change"]].sum().round(0)

    def explain(self):
        s = self.summary()
        lines = [f"{self.name}:"]
        if "P2P passengers (edited routes)" in s.index:
            gross = self.routes_daily["change"].sum()
            net = s.loc["P2P passengers (edited routes)", "change (central)"]
            lines.append(f"Flight changes move {gross:+,.0f} P2P passengers ({net:+,.0f} after substitution).")
        a, g = s.loc["hotel arrivals"], s.loc["guest nights"]
        lines.append(f"Hotel arrivals {a['change (central)']:+,.0f} (range {a['change (low)']:+,.0f} to {a['change (high)']:+,.0f}); "
                     f"guest nights {g['change (central)']:+,.0f} (range {g['change (low)']:+,.0f} to {g['change (high)']:+,.0f}), "
                     f"{g['change %']:+.3f}% of all guest nights in the period.")
        nat = self.by("nationality", metric="guest_nights")["guest_nights change (central)"]
        top = nat[nat.abs() > 0.5].abs().sort_values(ascending=False).head(3).index
        if len(top):
            lines.append("Most affected: " + ", ".join(f"{n.title()} ({nat[n]:+,.0f} nights)" for n in top) + ".")
            month = self.by("month", metric="guest_nights")["guest_nights change (central)"]
            lines.append(f"Largest month: {month.abs().idxmax():%B %Y} ({month[month.abs().idxmax()]:+,.0f} nights).")
        return " ".join(lines + self.notes)

    def nationality_mix(self, metric="guests", level="central", baseline=False, start=None, end=None,
                        by="nationality"):
        """Share (0-1, summing to 1) of international guests (or arrivals) by nationality or region,
        in the scenario (or, with baseline=True, without the changes). Domestic excluded."""
        d = self.daily[self.daily["segment"] == "international"]
        if start is not None:
            d = d[d["date"] >= pd.Timestamp(start)]
        if end is not None:
            d = d[d["date"] <= pd.Timestamp(end)]
        col = f"baseline_{metric}" if baseline else f"{metric}_{level}"
        totals = d.groupby(by)[col].sum()
        return (totals / totals.sum()).sort_values(ascending=False).rename("share").rename_axis(by)

    # ---- charts -----------------------------------------------------
    def plot(self, by="month", metric="guest_nights", ax=None):
        """Change by 'month' / 'week' / 'region' / 'nationality' (bars with low-high range),
        or by='day' (baseline vs scenario guests in house)."""
        ax = ax or plt.subplots(figsize=(10, 3.6))[1]
        if by == "day":
            d = aggregate(self.daily, ["day"], ["baseline_guests"] + [f"guests_{l}" for l in LEVELS])
            ax.plot(d.index, d["baseline_guests"], label="baseline", lw=1)
            ax.plot(d.index, d["guests_central"], label=self.name, lw=1.2)
            ax.fill_between(d.index, d["guests_low"], d["guests_high"], alpha=0.2, label="range")
            ax.set(ylabel="guests in house", title=f"{self.name}: guests in house per day")
        else:
            t = self.by(by, metric=metric)
            t = t[t[f"{metric} change (central)"].abs() > 0.5] if by in ("nationality", "region") else t
            c, lo, hi = (t[f"{metric} change ({l})"] for l in ("central", "low", "high"))
            labels = [x.strftime("%b %Y") if hasattr(x, "strftime") else str(x).title() for x in t.index]
            bottom, top = np.minimum(lo, hi), np.maximum(lo, hi)      # removals: "low" conversion = smaller loss
            ax.bar(labels, c, yerr=[np.clip(c - bottom, 0, None), np.clip(top - c, 0, None)],
                   capsize=3, color="tab:blue", alpha=0.8)
            ax.axhline(0, color="grey", lw=0.8)
            ax.set(ylabel=f"change in {metric.replace('_', ' ')}", title=f"{self.name}: change by {by} (bars: central, lines: range)")
            ax.tick_params(axis="x", rotation=45 if len(labels) > 7 else 0)
        ax.legend() if by == "day" else None
        plt.tight_layout()
        return ax

    # ---- export -----------------------------------------------------
    def to_dict(self):
        def records(df):
            df = df.reset_index()
            for c in df.columns:
                if pd.api.types.is_datetime64_any_dtype(df[c]):
                    df[c] = df[c].dt.strftime("%Y-%m-%d")
            return df.replace({np.nan: None}).to_dict(orient="records")
        return {"name": self.name, "explanation": self.explain(), "summary": records(self.summary()),
                "by_month": records(self.by("month")), "by_region": records(self.by("region")),
                "by_nationality": records(self.by("nationality"))}

    def __repr__(self):
        return self.explain()
