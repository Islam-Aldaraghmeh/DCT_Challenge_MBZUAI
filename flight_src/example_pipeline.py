"""
End-to-end example of the tree-based flight pipeline.

    python example_pipeline.py "01a - DCT Dataset"
"""
import sys

import pandas as pd

from dataset_processing import build_flight_grid, load_data
from error_analysis import error_by
from flight_src.train_validation_utils import backtest, cold_start_evaluation, run_fold
from flight_src.utils import Calendar, write_attribute_templates

ROOT = sys.argv[1] if len(sys.argv) > 1 else "01a - DCT Dataset"

# 1. Daily grid: one row per route per day, operational flag
grid = build_flight_grid(load_data(ROOT, "flight"))

# 2. Optional inputs - uncomment once you have them:
# write_attribute_templates(grid, "attributes")   # creates empty CSVs to fill in
processor_kwargs = dict(
    # country_attributes="attributes/country_attributes.csv",
    # city_attributes="attributes/city_attributes.csv",
)
calendar = Calendar(
    # holidays=pd.read_csv("holidays.csv"),       # columns: date, country
    # events=pd.read_csv("events.csv"),           # column: date
)

# 3. One fold on the original validation split
model, processor, builder, scored = run_fold(
    grid, train_end="2025-05-31",
    target_start="2025-06-01", target_end="2025-09-30",
    horizon=30, calendar=calendar, processor_kwargs=processor_kwargs,
)

# 4. Where the error comes from
print(error_by(scored, "airline_type").round(1))
print(error_by(scored, "route_id").round(1).head(10))

# 5. Sensitivity analysis (which inputs matter)
print(model.group_importance(scored).round(2))

# 6. New routes: forecast routes launched after the training cutoff
cold_start_evaluation(grid, model, processor, builder, train_end="2025-05-31")

# 7. Multi-fold backtest - report the mean, not one lucky split
folds = [
    ("2024-05-31", "2024-06-01", "2024-09-30"),
    ("2025-05-31", "2025-06-01", "2025-09-30"),
    ("2025-09-30", "2025-10-01", "2026-02-28"),
]
summary, _ = backtest(grid, folds, horizon=30, calendar=calendar,
                      processor_kwargs=processor_kwargs, verbose=False)
print(summary.round(2))

# 8. Six-month horizon with uncertainty bands and LF / share overrides:
# model, processor, builder, scored = run_fold(
#     grid, "2025-05-31", "2025-06-01", "2026-02-28", horizon=180,
#     train_stride=14, complete_windows=False,
#     model_kwargs=dict(quantiles=(0.1, 0.9)))
# model.predict(rows, lf_override=0.85)       # scenario: planner sets load factor
# model.predict(rows, share_override=0.30)    # scenario: planner sets P2P share
