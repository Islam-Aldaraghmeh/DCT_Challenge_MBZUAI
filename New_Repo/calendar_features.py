"""
Calendar features for any list of dates. Used by the flight model (stage 2) and the hotel models (stage 3).

    calendar_features(dates)  ->  one row per date:
        dow           day of week (0 = Monday)
        doy           day of year (1-366)
        month         1-12
        d_eid_fitr    signed days to the nearest Eid al-Fitr   (+ = Eid is ahead, - = it has passed), capped at +-30
        d_eid_adha    signed days to the nearest Eid al-Adha, capped at +-30
        d_ramadan     signed days to the nearest start of Ramadan, capped at +-45
        in_ramadan    1 inside Ramadan (from its first day up to the day before Eid al-Fitr), else 0
        d_f1          signed days to the nearest Abu Dhabi Grand Prix race day (the F1 season finale at Yas
                      Marina), capped at +-10. Used only by the models that list it.

The Islamic dates follow the Abu Dhabi announcements. Dates from 2026 on are astronomical estimates and can
move by one day with the moon sighting. The data runs 2022 - Feb 2026, so 2022-2027 covers it.
"""
import numpy as np
import pandas as pd

RAMADAN_START = pd.to_datetime(["2022-04-02", "2023-03-23", "2024-03-11", "2025-03-01", "2026-02-18", "2027-02-08"])
EID_AL_FITR = pd.to_datetime(["2022-05-02", "2023-04-21", "2024-04-10", "2025-03-30", "2026-03-20", "2027-03-10"])
EID_AL_ADHA = pd.to_datetime(["2022-07-09", "2023-06-28", "2024-06-16", "2025-06-06", "2026-05-27", "2027-05-17"])

# Abu Dhabi Grand Prix race days (Sunday; the F1 season's last race). In the hotel data, fans check in from the
# Tuesday before, almost nobody checks in on the race weekend, and departures double or triple on the Monday after.
F1_RACE_DAYS = pd.to_datetime(["2021-12-12", "2022-11-20", "2023-11-26", "2024-12-08", "2025-12-07", "2026-12-06"])

EID_CAP = 30            # beyond a month away, Eid no longer matters for travel
RAMADAN_CAP = 45        # Ramadan effects start building about six weeks before
F1_CAP = 10             # the race week's effect is visible from 6 days before to 2 days after


def signed_days_to_nearest(dates, events, cap):
    """
    For each date: days to the nearest event, positive if the event is ahead, negative if it has passed,
    capped at +-cap. When the event before and the event after are equally far, the one ahead counts.
    """
    dates = pd.DatetimeIndex(dates)
    events = pd.DatetimeIndex(sorted(events))
    result = np.zeros(len(dates))

    for i, date in enumerate(dates):
        days_to_each_event = (events - date).days            # positive = ahead, negative = passed
        nearest = days_to_each_event[np.argmin(np.abs(days_to_each_event))]

        # a tie (one event 10 days ago, the next 10 days ahead): prefer the one ahead
        ahead = days_to_each_event[days_to_each_event >= 0]
        if len(ahead) > 0 and ahead.min() == abs(nearest):
            nearest = ahead.min()

        result[i] = min(max(nearest, -cap), cap)
    return result


def is_in_ramadan(dates):
    """1 if the date is on or after a Ramadan start and before that year's Eid al-Fitr."""
    dates = pd.DatetimeIndex(dates)
    inside = np.zeros(len(dates))
    for start, eid in zip(RAMADAN_START, EID_AL_FITR):
        inside[(dates >= start) & (dates < eid)] = 1.0
    return inside


def calendar_features(dates):
    """One row per date with the calendar columns (index = the dates)."""
    unique_dates = pd.DatetimeIndex(pd.unique(pd.DatetimeIndex(dates)))     # compute each date once

    table = pd.DataFrame(index=unique_dates)
    table["dow"] = unique_dates.dayofweek
    table["doy"] = unique_dates.dayofyear
    table["month"] = unique_dates.month
    table["d_eid_fitr"] = signed_days_to_nearest(unique_dates, EID_AL_FITR, EID_CAP)
    table["d_eid_adha"] = signed_days_to_nearest(unique_dates, EID_AL_ADHA, EID_CAP)
    table["d_ramadan"] = signed_days_to_nearest(unique_dates, RAMADAN_START, RAMADAN_CAP)
    table["in_ramadan"] = is_in_ramadan(unique_dates)
    table["d_f1"] = signed_days_to_nearest(unique_dates, F1_RACE_DAYS, F1_CAP)

    return table.reindex(pd.DatetimeIndex(dates))           # back to the requested dates, in their order
