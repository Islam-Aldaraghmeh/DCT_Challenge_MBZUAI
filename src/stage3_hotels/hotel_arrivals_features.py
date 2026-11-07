"""
Stage 3 - hotels: rows for the "nothing known" hotel forecast (hotel_arrivals_model.py), the same design as the
flight rows.

One row = (series, forecast day "origin", target day "date"), h = date - origin (0 = the origin itself).
History features use only days BEFORE the origin; calendar features describe the target day. Every target day
of the horizon gets a row.

History features (all from days before the origin):
    a7, a28, a91        mean daily arrivals over the last 7 / 28 / 91 days
    a_wd8               mean arrivals on the target's weekday, the last 8 such days before the origin
    a_yoy364            mean arrivals over target - 367 .. target - 361 (the same week last year, by weekday)
    a_yoy354            mean arrivals over target - 357 .. target - 351 (the same week last year, by the moon:
                        Eid and Ramadan move about 11 days earlier each year)
    a_trend             a28 / the same 28 days one year earlier
    a_naive             0.5 x (a_wd8 + a_yoy364 x trend): a strong simple forecast (trend clipped to 0.7-1.4)
    s28, s_yoy364       same-day guests: last 28 days, the same week last year
    r7, r28             departure rate (departures / overnight) over the last 7 / 28 days
    r_wd8               departure rate on the target's weekday, last 8 such days
    r_yoy364            departure rate over the same week last year
    g_last              guests in house the day before the origin
Calendar: dow, doy, month, d_eid_fitr, d_eid_adha, d_ramadan, in_ramadan (calendar_features.py).
Also in each row (not features): g0 / s0 (guests / same-day the day before the origin) and the actual
arrivals, same_day, departure_rate, guests, departures, overnight of the target day (NaN in the future).

    codes = learn_series_codes(grid)
    rows = build_rows(grid, codes, first_origin, last_origin, horizon=213, stride=14, max_target_date=...)
"""
import numpy as np
import pandas as pd

from calendar_features import calendar_features

MIN_HISTORY_DAYS = 120            # no forecast from the first 120 days (the 91-day window needs room)
MAX_HORIZON = 350                 # the "same week last year" windows reach back 367 days
TREND_CLIP = (0.7, 1.4)           # year-on-year trend is capped so one odd month cannot swing a forecast
CALENDAR_COLUMNS = ["dow", "doy", "month", "d_eid_fitr", "d_eid_adha", "d_ramadan", "in_ramadan"]
HISTORY_FEATURES = ["a7", "a28", "a91", "a_wd8", "a_yoy364", "a_yoy354", "a_trend", "a_naive",
                    "s28", "s_yoy364", "r7", "r28", "r_wd8", "r_yoy364", "g_last"]


def feature_names():
    return ["series_code"] + CALENDAR_COLUMNS + ["h"] + HISTORY_FEATURES


def learn_series_codes(grid):
    """series name -> integer code (alphabetical), from the training grid."""
    names = sorted(grid["series"].unique())
    return {name: number for number, name in enumerate(names)}


def extend_grid(grid, until):
    """Add the days after the data up to `until`, with unknown values (NaN) and observed = 0."""
    until = pd.Timestamp(until)
    last = grid["date"].max()
    if until <= last:
        return grid
    future_dates = pd.date_range(last + pd.Timedelta(days=1), until)
    future = pd.MultiIndex.from_product([grid["series"].unique(), future_dates], names=["series", "date"])
    future = future.to_frame(index=False)
    future["observed"] = np.int8(0)
    extended = pd.concat([grid, future], ignore_index=True)
    return extended.sort_values(["series", "date"]).reset_index(drop=True)


# =====================================================================
# Window helpers (one series at a time; positions are row numbers)
# =====================================================================

def running_total(values):
    """Cumulative sum with a 0 in front: total(start, stop) = c[stop] - c[start] is the sum of values[start:stop]."""
    return np.concatenate([[0.0], np.cumsum(values)])


def window_total(cumulative, start, stop):
    n = len(cumulative) - 1
    return cumulative[np.clip(stop, 0, n)] - cumulative[np.clip(start, 0, n)]


def window_mean(cumulative, start, stop):
    """Mean of values[start:stop]; NaN where the window starts before the data."""
    return np.where(start >= 0, window_total(cumulative, start, stop) / (stop - start), np.nan)


def window_rate(departures_total, overnight_total, start, stop):
    """Departures / overnight over values[start:stop]; NaN before the data or with nobody in house."""
    departures = window_total(departures_total, start, stop)
    overnight = window_total(overnight_total, start, stop)
    has_guests = (start >= 0) & (overnight > 0)
    safe_overnight = np.where(overnight > 0, overnight, 1)
    return np.where(has_guests, departures / safe_overnight, np.nan)


def every_7th_running_total(values):
    """running[i] = values[i] + values[i-7] + values[i-14] + ... (a running total per weekday)."""
    running = values.copy()
    for i in range(7, len(values)):
        running[i] = running[i] + running[i - 7]
    return running


# =====================================================================
# Rows
# =====================================================================

def forecast_positions(dates, first_origin, last_origin, stride, horizon, max_target_date, complete_windows):
    """Row numbers of the forecast days of one series."""
    n = len(dates)
    first = max(np.searchsorted(dates, pd.Timestamp(first_origin)), MIN_HISTORY_DAYS)
    stop = np.searchsorted(dates, pd.Timestamp(last_origin), side="right")
    if complete_windows:
        last_complete = n - horizon
        if max_target_date is not None:
            last_target = np.searchsorted(dates, max_target_date, side="right")
            last_complete = min(last_complete, last_target - horizon)
        stop = min(stop, last_complete + 1)
    return np.arange(first, stop, stride)


def rows_for_one_series(name, table, code, first_origin, last_origin, stride, horizon, max_target_date,
                        complete_windows):
    """All rows of one series (table: its grid rows, one per day, sorted by date). None if there are none."""
    dates = pd.DatetimeIndex(table["date"].to_numpy())
    n = len(dates)

    arrivals = np.nan_to_num(table["arrivals"].to_numpy(float))
    same_day = np.nan_to_num(table["same_day"].to_numpy(float))
    guests = table["guests"].to_numpy(float)
    overnight = table["overnight"].to_numpy(float)
    departures = table["departures"].to_numpy(float)
    usable = np.isfinite(overnight) & np.isfinite(departures) & (overnight > 0)
    overnight_usable = np.where(usable, overnight, 0.0)
    departures_usable = np.where(usable, departures, 0.0)

    arrivals_total = running_total(arrivals)
    same_day_total = running_total(same_day)
    overnight_total = running_total(overnight_usable)
    departures_total = running_total(departures_usable)
    arrivals_weekday = every_7th_running_total(arrivals)
    overnight_weekday = every_7th_running_total(overnight_usable)
    departures_weekday = every_7th_running_total(departures_usable)

    # (origin, target) pairs
    origins_one = forecast_positions(dates, first_origin, last_origin, stride, horizon, max_target_date,
                                     complete_windows)
    if len(origins_one) == 0:
        return None
    origin = np.repeat(origins_one, horizon)
    target = origin + np.tile(np.arange(horizon), len(origins_one))
    keep = target < n
    if max_target_date is not None:
        keep = keep & (dates[np.minimum(target, n - 1)] <= max_target_date)
    origin, target = origin[keep], target[keep]
    if len(target) == 0:
        return None
    h = target - origin

    # the last 8 days with the target's weekday, before the origin: last_same_weekday, -7, ..., -49
    last_same_weekday = target - 7 * (h // 7 + 1)
    eight_weeks_before = last_same_weekday - 56
    enough_history = eight_weeks_before >= 0
    end_row = np.clip(last_same_weekday, 0, n - 1)
    start_row = np.clip(eight_weeks_before, 0, n - 1)
    a_wd8 = np.where(enough_history, (arrivals_weekday[end_row] - arrivals_weekday[start_row]) / 8.0, np.nan)
    overnight_8 = overnight_weekday[end_row] - overnight_weekday[start_row]
    departures_8 = departures_weekday[end_row] - departures_weekday[start_row]
    has_guests_8 = enough_history & (overnight_8 > 0)
    r_wd8 = np.where(has_guests_8, departures_8 / np.where(overnight_8 > 0, overnight_8, 1), np.nan)

    a28 = window_mean(arrivals_total, origin - 28, origin)
    a_yoy364 = window_mean(arrivals_total, target - 367, target - 360)
    a28_last_year = window_mean(arrivals_total, origin - 28 - 364, origin - 364)
    a_trend = a28 / a28_last_year
    trend = np.clip(np.nan_to_num(a_trend, nan=1.0, posinf=1.0), TREND_CLIP[0], TREND_CLIP[1])
    last_year_times_trend = np.where(np.isnan(a_yoy364), a_wd8, a_yoy364 * trend)
    a_naive = 0.5 * (a_wd8 + last_year_times_trend)

    rows = pd.DataFrame({
        "series": name,
        "series_code": float(code),
        "origin": dates[origin],
        "date": dates[target],
        "h": h,
        "a7": window_mean(arrivals_total, origin - 7, origin),
        "a28": a28,
        "a91": window_mean(arrivals_total, origin - 91, origin),
        "a_wd8": a_wd8,
        "a_yoy364": a_yoy364,
        "a_yoy354": window_mean(arrivals_total, target - 357, target - 350),
        "a_trend": a_trend,
        "a_naive": a_naive,
        "s28": window_mean(same_day_total, origin - 28, origin),
        "s_yoy364": window_mean(same_day_total, target - 367, target - 360),
        "r7": window_rate(departures_total, overnight_total, origin - 7, origin),
        "r28": window_rate(departures_total, overnight_total, origin - 28, origin),
        "r_wd8": r_wd8,
        "r_yoy364": window_rate(departures_total, overnight_total, target - 367, target - 360),
        "g_last": guests[origin - 1],
        # the state at the origin (for rolling guests forward) and the actuals of the target day
        "g0": guests[origin - 1],
        "s0": same_day[origin - 1],
        "arrivals": table["arrivals"].to_numpy(float)[target],
        "same_day": table["same_day"].to_numpy(float)[target],
        "departure_rate": table["departure_rate"].to_numpy(float)[target],
        "guests": guests[target],
        "departures": departures[target],
        "overnight": overnight[target],
    })
    calendar = calendar_features(dates[target])
    for column in CALENDAR_COLUMNS:
        rows[column] = calendar[column].to_numpy()
    return rows


def build_rows(grid, codes, first_origin, last_origin, horizon, stride=1, max_target_date=None,
               complete_windows=False):
    """
    grid:             stage 1 hotel rows (extend_grid first to forecast past the data)
    codes:            from learn_series_codes (a series without a code gets NaN)
    first/last_origin forecast days, every `stride` days
    horizon:          target days origin .. origin + horizon - 1
    max_target_date:  drop target days after this date (the training cutoff)
    complete_windows: keep only origins whose whole horizon fits (needed to roll guests forward)
    """
    if horizon > MAX_HORIZON:
        raise ValueError(f"horizon must be at most {MAX_HORIZON}")
    if max_target_date is not None:
        max_target_date = pd.Timestamp(max_target_date)

    parts = []
    for name, table in grid.groupby("series", sort=False):
        table = table.sort_values("date")
        code = codes.get(name, np.nan)
        part = rows_for_one_series(name, table, code, first_origin, last_origin, stride, horizon,
                                   max_target_date, complete_windows)
        if part is not None:
            parts.append(part)
    if not parts:
        return pd.DataFrame()

    rows = pd.concat(parts, ignore_index=True)
    # float32 halves the memory of ~1M rows; the trees do not need more precision
    float_columns = rows.select_dtypes("float64").columns
    rows[float_columns] = rows[float_columns].astype(np.float32)
    return rows
