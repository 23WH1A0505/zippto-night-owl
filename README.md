# Zippto Night Owl analysis

This is a reproducible local analysis. Nothing is published or pushed by the pipeline.

## Run

1. Download/extract the source ZIP into `data/raw` with `python scripts/inspect_dataset.py` (or use the included copy).
2. Run `python scripts/analyze.py`.
3. Install `requirements.txt` and launch `streamlit run dashboard.py` for the local dashboard.

## Deliverables

- `outputs/answers.csv`: all 12 answers and the SQLite query text that produces each answer.
- `outputs/quality_audit.csv`: raw row counts, affected rows, fixes, and resulting counts.
- `outputs/analysis.sqlite`: cleaned order/assignment tables used by the answer queries.
- `outputs/experiment_effects.csv`, `experiment_balance.csv`, `experiment_weekly.csv`: intention-to-treat outcomes, assignment checks, and weekly novelty view.
- `outputs/unit_economics.csv`: contribution margin by city and hour band since launch.
- `outputs/night_demand_forecast.csv`: four-week baseline forecast and prediction intervals.
- `outputs/daytime_habit.csv`: descriptive daytime ordering comparison for night users versus other assigned users.
- `outputs/cfo_memo.md`: one-page recommendation and risks.
- `outputs/clean_orders.csv`: dashboard-ready delivered, non-test, de-duplicated records with linked refunds and cost allocation.

## Definitions and limitations

- Night is the interval 00:00 through 03:59 IST; since launch starts 2026-09-28 00:00 IST.
- `legacy_pos` timestamps ending in `Z` are UTC and converted to IST. Naive `app` timestamps are interpreted as IST. Duplicates are identified by order ID after timestamp and city normalization; duplicate business fields are asserted consistent.
- Refund rows have negative GMV and an `-R` suffix. They are linked to the delivered parent; `net_gmv = delivered GMV - refunded GMV`.
- Net revenue per order is `22% * (GMV - discount - linked refund GMV) + delivery fee`. Contribution then subtracts the rider cost for the local order hour, packaging, and the launch-period night-store cost allocation.
- Night-store fixed costs cover each night-enabled store on every local calendar night from launch through the last delivered order date, including zero-order nights. For city/night contribution per order, each city's entire fixed burden is spread across its cleaned night orders.
- Experiment estimates use customer-level intention-to-treat denominators and asymptotic 95% confidence intervals (Welch/delta method, or two-proportion normal interval). They are observationally checked for balance, but causal interpretation depends on assignment integrity and no differential co-interventions.
- The forecast is a simple OLS time trend over weekly totals with prediction intervals; it does not model weekday seasonality, holidays, or capacity constraints.
- If dashboard outputs are not present (for example, in a fresh clone), the Streamlit app downloads the supplied public source ZIP and rebuilds the analysis outputs on first start.

## AI judgment and verification

AI was used to scaffold the data pipeline and narrative. One initial AI assumption—that duplicate rows were exact copies—was rejected: raw profiling found duplicate IDs with different source labels and timestamp strings. The pipeline converts UTC to IST before deduplication, validates the normalized business fields for every duplicate ID, and stops if conflicting records remain. All headline figures are then computed from the cleaned tables and queried from SQLite; row-count and refund-link checks are exported for review. Before submission, the analyst should independently verify the cost interpretation and the experimental assignment mechanism against the brief/owners.
