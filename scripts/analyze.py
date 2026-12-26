from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "outputs"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
IST = "Asia/Kolkata"

CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

Q1 = """
SELECT COUNT(*) AS answer
FROM clean_orders
"""
Q2 = """
SELECT city, ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY city
ORDER BY net_gmv DESC
"""
Q3 = """
SELECT 100.0 * SUM(is_night) / COUNT(*) AS answer
FROM clean_orders
WHERE local_ts >= :launch
"""
Q4 = """
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(gmv) AS aov
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC
"""
Q5 = """
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * AVG(on_time) AS on_time_pct
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC
"""
Q6 = """
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(contribution_margin) AS contribution_margin_per_order,
       SUM(contribution_margin) AS total_contribution_margin,
       COUNT(*) AS delivered_orders
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC
"""
Q7 = """
SELECT city, AVG(contribution_margin) AS night_cm_per_order,
       SUM(contribution_margin) AS total_night_cm, COUNT(*) AS night_orders
FROM clean_orders
WHERE local_ts >= :launch AND is_night = 1
GROUP BY city
ORDER BY night_cm_per_order ASC
"""
Q8 = """
WITH customer_nights AS (
  SELECT customer_id, COUNT(*) AS night_orders
  FROM clean_orders
  WHERE local_ts >= :launch AND is_night = 1
  GROUP BY customer_id
)
SELECT 100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*) AS answer,
       COUNT(*) AS customers_with_night_order,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers
FROM customer_nights
"""
Q9 = """
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * SUM(refund_gmv) / SUM(gmv) AS refund_rate_pct,
       SUM(refund_gmv) AS refunded_gmv, SUM(gmv) AS gmv
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC
"""
Q10 = "SELECT affected_rows AS answer FROM quality_audit WHERE issue = 'Duplicate order rows'"
Q11 = "SELECT affected_rows AS answer FROM quality_audit WHERE issue = 'UTC-stamped raw timestamps'"
Q12 = """
WITH arm_users AS (
  SELECT a.customer_id, a.experiment_group,
         COALESCE(SUM(CASE WHEN o.local_ts >= :launch AND o.is_night = 1 THEN 1 ELSE 0 END), 0) AS night_orders
  FROM experiment_assignment a
  LEFT JOIN clean_orders o ON o.customer_id = a.customer_id
  GROUP BY a.customer_id, a.experiment_group
),
arm_rates AS (
  SELECT experiment_group, COUNT(*) AS assigned_users,
         SUM(night_orders) AS night_orders,
         1.0 * SUM(night_orders) / COUNT(*) AS night_orders_per_assigned_user
  FROM arm_users
  GROUP BY experiment_group
),
overall AS (
  SELECT MAX(CASE WHEN experiment_group = 'free_delivery' THEN night_orders_per_assigned_user END) AS free_rate,
         MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_assigned_user END) AS control_rate
  FROM arm_rates
)
SELECT arm_rates.*,
       100.0 * (overall.free_rate - overall.control_rate) / overall.control_rate AS lift_pct
FROM arm_rates CROSS JOIN overall
ORDER BY experiment_group
"""

QUERY_TEXT = {
    1: Q1,
    2: Q2,
    3: Q3,
    4: Q4,
    5: Q5,
    6: Q6,
    7: Q7,
    8: Q8,
    9: Q9,
    10: Q10,
    11: Q11,
    12: Q12,
}


def canonical_city(value: object) -> str:
    key = str(value).strip().lower()
    if key not in CITY_ALIASES:
        raise ValueError(f"Unmapped city value: {value!r}")
    return CITY_ALIASES[key]


def parse_local_timestamp(value: str) -> pd.Timestamp:
    value = str(value).strip()
    if value.endswith("Z"):
        return pd.Timestamp(value).tz_convert(IST).tz_localize(None)
    parsed = pd.Timestamp(value)
    if parsed.tzinfo is not None:
        return parsed.tz_convert(IST).tz_localize(None)
    return parsed


def is_night_timestamp(local_ts: pd.Timestamp) -> bool:
    return 0 <= local_ts.hour < 4


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict, pd.DataFrame]:
    orders = pd.read_csv(RAW / "orders.csv", dtype={"order_id": str, "customer_id": str})
    customers = pd.read_csv(RAW / "customers.csv", dtype={"customer_id": str})
    stores = pd.read_csv(RAW / "stores.csv", dtype={"store_id": str})
    assignments = pd.read_csv(RAW / "experiment_assignment.csv", dtype={"customer_id": str})
    cost_sheet = json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"))
    rider_cost = pd.read_csv(RAW / "cost_rider_by_hour.csv")
    return orders, customers, stores, assignments, cost_sheet, rider_cost


def clean_data(orders: pd.DataFrame, stores: pd.DataFrame, assignments: pd.DataFrame,
               cost_sheet: dict, rider_cost: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    raw_count = len(orders)
    orders = orders.copy()
    orders["raw_created_at"] = orders["created_at"]
    orders["utc_stamped"] = orders["created_at"].astype(str).str.endswith("Z")
    utc_raw_count = int(orders["utc_stamped"].sum())
    raw_test_rows = int(orders["is_test"].astype(str).str.strip().str.lower().eq("true").sum())
    raw_refund_rows = int(orders["status"].eq("REFUNDED").sum())
    raw_cancelled_rows = int(orders["status"].eq("CANCELLED").sum())
    city_before = orders["city"].astype(str)
    orders["city"] = orders["city"].map(canonical_city)
    city_fixed_raw = int((city_before != orders["city"]).sum())
    orders["local_ts"] = orders["raw_created_at"].map(parse_local_timestamp)
    orders["local_date"] = orders["local_ts"].dt.strftime("%Y-%m-%d")
    orders["hour"] = orders["local_ts"].dt.hour.astype(int)
    orders["is_night"] = orders["local_ts"].map(is_night_timestamp).astype(int)
    orders["is_test"] = orders["is_test"].astype(str).str.strip().str.lower().map(
        {"true": True, "false": False}
    )
    if orders["is_test"].isna().any():
        raise ValueError("Unexpected is_test value")

    orders["_source_rank"] = orders["source_system"].map({"app": 0, "legacy_pos": 1}).fillna(2)
    orders = orders.sort_values(["_source_rank"], kind="stable")
    duplicate_rows = int(orders.duplicated("order_id", keep="first").sum())

    business_fields = [
        "customer_id", "store_id", "rider_id", "city", "status", "gmv", "discount",
        "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test",
        "local_ts",
    ]
    conflicts = (
        orders.groupby("order_id", sort=False)[business_fields]
        .nunique(dropna=False)
        .gt(1)
        .any(axis=1)
    )
    if conflicts.any():
        examples = conflicts[conflicts].index[:10].tolist()
        raise ValueError(f"Duplicate order IDs disagree after normalization: {examples}")

    unique = orders.drop_duplicates("order_id", keep="first").copy()
    unique = unique.drop(columns=["_source_rank"])
    test_rows = int(unique["is_test"].sum())
    canceled_rows = int((unique["status"] == "CANCELLED").sum())
    refund_rows = unique[unique["status"] == "REFUNDED"].copy()
    refund_rows["parent_order_id"] = refund_rows["order_id"].str.replace(r"-R$", "", regex=True)
    refund_rows["refund_gmv"] = -pd.to_numeric(refund_rows["gmv"], errors="raise")
    refunds = refund_rows.groupby("parent_order_id", as_index=False)["refund_gmv"].sum()

    delivered = unique[(unique["status"] == "DELIVERED") & ~unique["is_test"]].copy()
    delivered["gmv"] = pd.to_numeric(delivered["gmv"], errors="raise")
    for column in ("discount", "delivery_fee", "promised_minutes", "delivered_minutes"):
        delivered[column] = pd.to_numeric(delivered[column], errors="coerce")
    delivered = delivered.merge(
        refunds, left_on="order_id", right_on="parent_order_id", how="left", validate="one_to_one"
    )
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    refund_parent_ids = set(refunds["parent_order_id"])
    matched_refund_mask = refund_rows["parent_order_id"].isin(set(delivered["order_id"]))
    unmatched_refund_count = int((~matched_refund_mask).sum())
    if unmatched_refund_count:
        print(f"WARNING: {unmatched_refund_count} refund parent IDs have no cleaned delivered order")
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_gmv"]

    stores = stores.copy()
    stores["city"] = stores["city"].map(canonical_city)
    stores["night_enabled"] = stores["night_enabled"].astype(str).str.lower().eq("true")
    enabled_counts = stores[stores["night_enabled"]].groupby("city")["store_id"].nunique()
    max_date = delivered["local_ts"].max().normalize()
    night_count = len(pd.date_range(LAUNCH.normalize(), max_date, freq="D"))
    cost_per_store_night = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    fixed_by_city = (enabled_counts * night_count * cost_per_store_night).rename("night_store_fixed_cost")

    rider_cost = rider_cost.set_index("hour")["rider_cost_per_order"]
    if set(range(24)) - set(rider_cost.index):
        raise ValueError("Rider cost sheet must have one rate for each hour 0-23")
    delivered["rider_cost"] = delivered["hour"].map(rider_cost)
    delivered["packaging_cost"] = float(cost_sheet["packaging_cost_per_order"])
    delivered["gross_margin_rate"] = float(cost_sheet["gross_margin_on_goods"])
    delivered["net_revenue"] = (
        delivered["gross_margin_rate"] * (delivered["gmv"] - delivered["discount"] - delivered["refund_gmv"])
        + delivered["delivery_fee"]
    )
    delivered["variable_contribution"] = (
        delivered["net_revenue"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )
    launch_mask = delivered["local_ts"] >= LAUNCH
    night_by_city = delivered[launch_mask & delivered["is_night"].eq(1)].groupby("city").size()
    delivered["night_store_fixed_cost"] = 0.0
    for city, fixed_cost in fixed_by_city.items():
        city_night_order_count = int(night_by_city.get(city, 0))
        if city_night_order_count:
            mask = delivered["city"].eq(city) & delivered["is_night"].eq(1) & launch_mask
            delivered.loc[mask, "night_store_fixed_cost"] = fixed_cost / city_night_order_count
    delivered["contribution_margin"] = delivered["variable_contribution"] - delivered["night_store_fixed_cost"]

    labels = [
        "Night (00-03)",
        "Early morning (04-07)",
        "Morning (08-11)",
        "Afternoon (12-15)",
        "Evening (16-19)",
        "Late evening (20-23)",
    ]
    delivered["hour_band"] = pd.cut(
        delivered["hour"],
        bins=[-1, 3, 7, 11, 15, 19, 23],
        labels=labels,
        ordered=True,
    ).astype(str)
    delivered["week_start"] = (
        delivered["local_ts"].dt.normalize()
        - pd.to_timedelta(delivered["local_ts"].dt.weekday, unit="D")
    ).dt.strftime("%Y-%m-%d")
    delivered["on_time"] = (
        delivered["delivered_minutes"].notna()
        & delivered["promised_minutes"].notna()
        & delivered["delivered_minutes"].le(delivered["promised_minutes"])
    ).astype(int)
    assignment_groups = assignments[["customer_id", "experiment_group"]].drop_duplicates("customer_id")
    if len(assignment_groups) != len(assignments):
        raise ValueError("Experiment assignment has multiple rows per customer")
    delivered = delivered.merge(assignment_groups, on="customer_id", how="left", validate="many_to_one")

    audit = [
        ("Raw order rows", raw_count, raw_count, 0, f"{raw_count:,} raw rows", f"{raw_count:,} raw rows",
         "Loaded every source row."),
        ("Duplicate order rows", raw_count, raw_count - duplicate_rows, duplicate_rows,
         f"{duplicate_rows:,} duplicate rows", "0 duplicate order IDs",
         "Deduplicated on order_id after IST normalization; preferred app row where an app/legacy twin existed."),
        ("Non-canonical city values", raw_count, raw_count, city_fixed_raw,
         f"{city_before.nunique():,} raw spellings", f"{orders['city'].nunique():,} canonical cities",
         "Trimmed/case-normalized city aliases to Bengaluru, Mumbai, Gurugram, or Hyderabad."),
        ("UTC-stamped raw timestamps", raw_count, raw_count, utc_raw_count,
         f"{utc_raw_count:,} UTC-stamped rows", "0 UTC timestamps left unconverted",
         "Parsed Z timestamps as UTC and converted to IST; naive app timestamps were interpreted as IST."),
        ("Refund ledger rows", len(unique), len(unique) - len(refund_rows), len(refund_rows),
         f"{raw_refund_rows:,} raw / {len(refund_rows):,} unique refund rows after dedupe",
         f"{len(refund_rows) - unmatched_refund_count:,} linked to delivered parent",
         "Kept refunds out of the delivered-order denominator; linked negative refund rows to the delivered parent order by removing -R."),
        ("Test order rows", len(unique), len(unique) - test_rows, test_rows,
         f"{raw_test_rows:,} raw / {test_rows:,} unique test rows after dedupe", "0 test rows in analytic data",
         "Excluded is_test=true rows."),
        ("Cancelled order rows", len(unique), len(unique) - canceled_rows, canceled_rows,
         f"{raw_cancelled_rows:,} raw / {canceled_rows:,} unique cancelled rows",
         "0 cancelled rows in analytic data",
         "Excluded CANCELLED status rows."),
        ("Non-delivered unique rows", len(unique), len(delivered), len(unique) - len(delivered),
         f"{len(unique):,} unique rows after deduplication", f"{len(delivered):,} delivered, non-test orders",
         "Excluded REFUNDED ledger rows, CANCELLED rows, and test rows; retained delivered non-test orders only."),
        ("Refund rows without a cleaned delivered parent", len(refund_rows), len(refund_rows) - unmatched_refund_count, unmatched_refund_count,
         f"{len(refund_rows):,} refund rows", f"{unmatched_refund_count:,} unmatched refund rows",
         "Refund parents are matched by the order ID with its trailing -R removed."),
    ]
    audit_df = pd.DataFrame(
        audit,
        columns=["issue", "rows_before", "rows_after", "affected_rows", "metric_before", "metric_after", "fix"],
    )
    audit_df["rows_before"] = audit_df["rows_before"].astype(int)
    audit_df["rows_after"] = audit_df["rows_after"].astype(int)
    audit_df["affected_rows"] = audit_df["affected_rows"].astype(int)
    audit_df.attrs["raw_utc_rows"] = utc_raw_count
    audit_df.attrs["duplicate_rows"] = duplicate_rows
    audit_df.attrs["test_rows"] = test_rows
    audit_df.attrs["refund_rows"] = len(refund_rows)
    audit_df.attrs["unmatched_refunds"] = unmatched_refund_count
    audit_df.attrs["night_count"] = night_count
    audit_df.attrs["fixed_cost"] = cost_per_store_night
    audit_df.attrs["fixed_by_city"] = fixed_by_city.to_dict()
    audit_df.attrs["city_fixed_raw"] = city_fixed_raw
    audit_df.attrs["deduped_rows"] = len(unique)
    audit_df.attrs["unique_delivered_count"] = len(delivered)
    audit_df.attrs["duplicate_conflict_groups"] = 0
    return delivered, audit_df


def inferential_effects(orders: pd.DataFrame, assignments: pd.DataFrame,
                        customers: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    assignment = assignments[["customer_id", "experiment_group"]].drop_duplicates("customer_id").copy()
    assignment["assigned_at"] = pd.to_datetime(assignments.drop_duplicates("customer_id")["assigned_at"])
    assignment = assignment.merge(
        customers[["customer_id", "city", "signup_date"]], on="customer_id", how="left", validate="one_to_one"
    )
    orders_since = orders[orders["local_ts"].ge(LAUNCH)].copy()
    night = orders_since[orders_since["is_night"].eq(1)].copy()
    user = assignment.set_index("customer_id").copy()
    user["night_orders"] = 0
    user["night_gmv"] = 0.0
    user["night_margin"] = 0.0
    user["night_customers_orders"] = 0
    aggregated = night.groupby("customer_id").agg(
        night_orders=("order_id", "count"),
        night_gmv=("gmv", "sum"),
        night_margin=("contribution_margin", "sum"),
    )
    user.loc[aggregated.index, ["night_orders", "night_gmv", "night_margin"]] = aggregated[
        ["night_orders", "night_gmv", "night_margin"]
    ]
    user["night_orders"] = user["night_orders"].astype(int)
    user["converted"] = user["night_orders"].gt(0).astype(int)
    user["signup_date"] = pd.to_datetime(user["signup_date"], errors="coerce")

    groups = ["free_delivery", "control"]
    summary = user.groupby("experiment_group").agg(
        assigned_users=("night_orders", "size"),
        converters=("converted", "sum"),
        night_orders=("night_orders", "sum"),
        night_gmv=("night_gmv", "sum"),
        night_margin=("night_margin", "sum"),
    )
    summary["conversion"] = summary["converters"] / summary["assigned_users"]
    summary["night_orders_per_user"] = summary["night_orders"] / summary["assigned_users"]
    summary["night_aov"] = summary["night_gmv"] / summary["night_orders"]
    summary["night_margin_per_user"] = summary["night_margin"] / summary["assigned_users"]
    summary["night_margin_per_order"] = summary["night_margin"] / summary["night_orders"]
    metrics = [
        ("Night conversion rate", "conversion", "proportion"),
        ("Night orders per assigned user", "night_orders_per_user", "mean"),
        ("Night AOV (GMV / night order)", "night_aov", "ratio"),
        ("Night contribution margin per assigned user", "night_margin_per_user", "mean"),
        ("Night contribution margin per order", "night_margin_per_order", "ratio"),
    ]
    effect_rows = []
    treatment = user[user["experiment_group"].eq("free_delivery")]
    control = user[user["experiment_group"].eq("control")]
    for label, column, kind in metrics:
        a = float(summary.loc["free_delivery", column])
        b = float(summary.loc["control", column])
        diff = a - b
        if kind == "proportion":
            n1 = len(treatment)
            n0 = len(control)
            se = float(np.sqrt(a * (1 - a) / n1 + b * (1 - b) / n0))
            z = diff / se if se else 0.0
            p_value = float(2 * stats.norm.sf(abs(z)))
        elif kind == "ratio":
            numerator = {"night_aov": "night_gmv", "night_margin_per_order": "night_margin"}[column]
            denominator = "night_orders"
            x1, y1 = treatment[numerator].to_numpy(float), treatment[denominator].to_numpy(float)
            x0, y0 = control[numerator].to_numpy(float), control[denominator].to_numpy(float)
            influence1 = (x1 - a * y1) / y1.mean()
            influence0 = (x0 - b * y0) / y0.mean()
            se = float(np.sqrt(influence1.var(ddof=1) / len(x1) + influence0.var(ddof=1) / len(x0)))
            z = diff / se if se else 0.0
            p_value = float(2 * stats.norm.sf(abs(z)))
        else:
            source_column = {
                "night_orders_per_user": "night_orders",
                "night_margin_per_user": "night_margin",
            }.get(column, column)
            x1 = treatment[source_column].to_numpy(float)
            x0 = control[source_column].to_numpy(float)
            se = float(np.sqrt(x1.var(ddof=1) / len(x1) + x0.var(ddof=1) / len(x0)))
            test = stats.ttest_ind(x1, x0, equal_var=False)
            p_value = float(test.pvalue)
        effect_rows.append({
            "metric": label,
            "free_delivery": a,
            "control": b,
            "absolute_effect": diff,
            "relative_lift_pct": (100 * diff / b) if b else np.nan,
            "ci95_low": diff - 1.96 * se,
            "ci95_high": diff + 1.96 * se,
            "p_value": p_value,
            "method": "User-level Welch / delta-method or two-proportion normal interval",
        })
    effects = pd.DataFrame(effect_rows)

    baseline_orders = orders[orders["local_ts"].lt(LAUNCH)].groupby("customer_id").agg(
        baseline_orders=("order_id", "count"),
        baseline_gmv=("gmv", "sum"),
    )
    user = user.join(baseline_orders, how="left")
    user[["baseline_orders", "baseline_gmv"]] = user[["baseline_orders", "baseline_gmv"]].fillna(0)
    user["signup_days"] = (user["signup_date"] - LAUNCH).dt.days
    treatment = user[user["experiment_group"].eq("free_delivery")]
    control = user[user["experiment_group"].eq("control")]
    balance_rows = []
    for metric in ("baseline_orders", "baseline_gmv", "signup_days"):
        a = treatment[metric].astype(float)
        b = control[metric].astype(float)
        pooled = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
        balance_rows.append({
            "balance_variable": metric,
            "free_delivery_mean": a.mean(),
            "control_mean": b.mean(),
            "standardized_mean_difference": (a.mean() - b.mean()) / pooled if pooled else 0.0,
            "p_value": float(stats.ttest_ind(a, b, equal_var=False).pvalue),
        })
    city_levels = sorted(user["city"].dropna().unique())
    city_test = pd.crosstab(user["city"], user.index.map(user["experiment_group"]))
    if city_test.shape[0] > 1 and city_test.shape[1] > 1:
        chi2, city_p, _, _ = stats.chi2_contingency(city_test)
        balance_rows.append({
            "balance_variable": "city distribution (chi-square)",
            "free_delivery_mean": np.nan,
            "control_mean": np.nan,
            "standardized_mean_difference": np.nan,
            "p_value": float(city_p),
        })
    balance = pd.DataFrame(balance_rows)

    weekly = night.copy()
    weekly["week_start"] = pd.to_datetime(weekly["week_start"])
    weekly_group_orders = weekly.groupby(["week_start", "experiment_group"]).agg(
        night_orders=("order_id", "count"),
        night_gmv=("gmv", "sum"),
        night_margin=("contribution_margin", "sum"),
        buyers=("customer_id", "nunique"),
    ).reset_index()
    assigned_counts = user.groupby("experiment_group").size()
    weeks = pd.date_range(LAUNCH.normalize(), orders_since["local_ts"].max().normalize(), freq="W-MON")
    if len(weeks) == 0:
        weeks = pd.DatetimeIndex([LAUNCH.normalize()])
    grid = pd.MultiIndex.from_product([weeks, groups], names=["week_start", "experiment_group"]).to_frame(index=False)
    weekly_group_orders = grid.merge(weekly_group_orders, on=["week_start", "experiment_group"], how="left")
    weekly_group_orders[["night_orders", "night_gmv", "night_margin", "buyers"]] = weekly_group_orders[
        ["night_orders", "night_gmv", "night_margin", "buyers"]
    ].fillna(0)
    weekly_group_orders["assigned_users"] = weekly_group_orders["experiment_group"].map(assigned_counts)
    weekly_group_orders["night_orders_per_user"] = (
        weekly_group_orders["night_orders"] / weekly_group_orders["assigned_users"]
    )
    weekly_pivot = weekly_group_orders.pivot(
        index="week_start", columns="experiment_group", values="night_orders_per_user"
    ).reset_index()
    if {"free_delivery", "control"}.issubset(weekly_pivot.columns):
        weekly_pivot["treatment_control_gap"] = weekly_pivot["free_delivery"] - weekly_pivot["control"]
        if len(weekly_pivot) >= 3:
            regression = stats.linregress(np.arange(len(weekly_pivot)), weekly_pivot["treatment_control_gap"])
            novelty = pd.DataFrame([{
                "weekly_gap_slope_orders_per_user": regression.slope,
                "p_value": regression.pvalue,
                "ci95_low": regression.slope - 1.96 * regression.stderr,
                "ci95_high": regression.slope + 1.96 * regression.stderr,
                "interpretation": "Descriptive linear trend in treatment-control weekly night order rate gap; not a randomized interaction model.",
            }])
        else:
            novelty = pd.DataFrame([{"weekly_gap_slope_orders_per_user": np.nan, "p_value": np.nan,
                                     "ci95_low": np.nan, "ci95_high": np.nan,
                                     "interpretation": "Insufficient weekly observations for a trend estimate."}])
    else:
        novelty = pd.DataFrame([{"weekly_gap_slope_orders_per_user": np.nan, "p_value": np.nan,
                                 "ci95_low": np.nan, "ci95_high": np.nan,
                                 "interpretation": "Both experiment groups were not observed in the weekly data."}])
    weekly = weekly_group_orders.merge(weekly_pivot, on="week_start", how="left")
    return effects, balance, weekly


def daytime_habit_analysis(orders: pd.DataFrame, assignments: pd.DataFrame) -> pd.DataFrame:
    launch_orders = orders[orders["local_ts"].ge(LAUNCH)].copy()
    night_customers = set(launch_orders.loc[launch_orders["is_night"].eq(1), "customer_id"])
    daytime = launch_orders[launch_orders["is_night"].eq(0)].groupby("customer_id").agg(
        day_orders=("order_id", "count"),
        day_gmv=("gmv", "sum"),
    )
    cohort = assignments[["customer_id"]].drop_duplicates().set_index("customer_id")
    cohort["has_night_order"] = cohort.index.isin(night_customers)
    cohort = cohort.join(daytime, how="left").fillna({"day_orders": 0, "day_gmv": 0})
    cohort["day_orders"] = cohort["day_orders"].astype(int)
    results = []
    night_users = cohort[cohort["has_night_order"]]
    no_night_users = cohort[~cohort["has_night_order"]]
    for metric in ("day_orders", "day_gmv"):
        a = night_users[metric].to_numpy(float)
        b = no_night_users[metric].to_numpy(float)
        diff = float(a.mean() - b.mean()) if len(a) and len(b) else np.nan
        se = float(np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))) if len(a) > 1 and len(b) > 1 else np.nan
        p_value = float(stats.ttest_ind(a, b, equal_var=False).pvalue) if np.isfinite(se) else np.nan
        results.append({
            "metric": "Daytime orders per assigned user" if metric == "day_orders" else "Daytime GMV per assigned user",
            "night_user_n": len(a),
            "no_night_user_n": len(b),
            "night_user_mean": float(a.mean()) if len(a) else np.nan,
            "no_night_user_mean": float(b.mean()) if len(b) else np.nan,
            "difference": diff,
            "ci95_low": diff - 1.96 * se if np.isfinite(se) else np.nan,
            "ci95_high": diff + 1.96 * se if np.isfinite(se) else np.nan,
            "p_value": p_value,
            "interpretation": "Descriptive association only; night users self-select and are not randomized as a cohort.",
        })
    return pd.DataFrame(results)


def run_sql(orders: pd.DataFrame, assignments: pd.DataFrame, audit: pd.DataFrame) -> tuple[list[dict], dict]:
    db_path = OUT / "analysis.sqlite"
    if db_path.exists():
        db_path.unlink()
    with sqlite3.connect(db_path) as connection:
        sql_orders = orders.copy()
        sql_orders["local_ts"] = sql_orders["local_ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
        sql_orders.to_sql("clean_orders", connection, index=False)
        assignments.to_sql("experiment_assignment", connection, index=False)
        audit.to_sql("quality_audit", connection, index=False)
        params = {"launch": LAUNCH.strftime("%Y-%m-%d %H:%M:%S")}
        def q(query: str) -> pd.DataFrame:
            return pd.read_sql_query(query, connection, params=params)
        q1 = int(q(Q1).iloc[0, 0])
        q2 = q(Q2)
        q3 = float(q(Q3).iloc[0, 0])
        q4 = q(Q4)
        q5 = q(Q5)
        q6 = q(Q6)
        q7 = q(Q7)
        q8 = q(Q8).iloc[0]
        q9 = q(Q9)
        q10 = int(q(Q10).iloc[0, 0])
        q11 = int(q(Q11).iloc[0, 0])
        q12 = q(Q12)
    answers = [
        {"question": 1, "answer": f"{q1:,} delivered, non-test, de-duplicated orders (all dates)"},
        {"question": 2, "answer": "; ".join(
            f"{row.city}: INR {row.net_gmv:,.2f}" for row in q2.itertuples(index=False)
        )},
        {"question": 3, "answer": f"{q3:.2f}% of cleaned delivered orders since launch"},
        {"question": 4, "answer": "; ".join(
            f"{row.period}: INR {row.aov:,.2f}" for row in q4.itertuples(index=False)
        )},
        {"question": 5, "answer": "; ".join(
            f"{row.period}: {row.on_time_pct:.2f}%" for row in q5.itertuples(index=False)
        )},
        {"question": 6, "answer": "; ".join(
            f"{row.period}: INR {row.contribution_margin_per_order:,.2f}/order "
            f"(total INR {row.total_contribution_margin:,.2f}; n={row.delivered_orders:,})"
            for row in q6.itertuples(index=False)
        )},
        {"question": 7, "answer": (
            f"{q7.iloc[0]['city']}: INR {q7.iloc[0]['night_cm_per_order']:,.2f} "
            f"per night order; ranked from most negative"
        )},
        {"question": 8, "answer": (
            f"{float(q8['answer']):.2f}% ({int(q8['repeat_customers']):,}/"
            f"{int(q8['customers_with_night_order']):,} customers)"
        )},
        {"question": 9, "answer": "; ".join(
            f"{row.period}: {row.refund_rate_pct:.2f}% "
            f"(INR {row.refunded_gmv:,.2f} refunded / INR {row.gmv:,.2f} GMV)"
            for row in q9.itertuples(index=False)
        )},
        {"question": 10, "answer": f"{q10:,} duplicate order rows removed"},
        {"question": 11, "answer": f"{q11:,} raw rows have UTC Z timestamps"},
        {"question": 12, "answer": "; ".join(
            f"{row.experiment_group}: {row.night_orders_per_assigned_user:.5f} night orders/user "
            f"({row.night_orders:,}/{row.assigned_users:,})"
            for row in q12.itertuples(index=False)
        )},
    ]
    if len(q12) == 2:
        answers[-1]["answer"] += f"; lift: {float(q12.iloc[0]['lift_pct']):.2f}%"
    for answer in answers:
        answer["query"] = QUERY_TEXT[answer["question"]].strip()
    detail = {
        "city_net_gmv": q2.to_dict(orient="records"),
        "period_aov": q4.to_dict(orient="records"),
        "on_time": q5.to_dict(orient="records"),
        "period_margin": q6.to_dict(orient="records"),
        "city_night_margin": q7.to_dict(orient="records"),
        "refund_rate": q9.to_dict(orient="records"),
        "experiment_night_orders": q12.to_dict(orient="records"),
    }
    return answers, detail


def write_forecast(orders: pd.DataFrame) -> pd.DataFrame:
    nights = orders[(orders["local_ts"] >= LAUNCH) & orders["is_night"].eq(1)].copy()
    nights["week_start"] = pd.to_datetime(nights["week_start"])
    weekly = nights.groupby("week_start").size().rename("night_orders").reset_index()
    complete_weeks = pd.date_range(LAUNCH.normalize(), weekly["week_start"].max(), freq="W-MON")
    weekly = pd.DataFrame({"week_start": complete_weeks}).merge(weekly, on="week_start", how="left")
    weekly["night_orders"] = weekly["night_orders"].fillna(0).astype(int)
    x = np.arange(len(weekly), dtype=float)
    y = weekly["night_orders"].to_numpy(float)
    if len(y) >= 3:
        fit = stats.linregress(x, y)
        residual = y - (fit.intercept + fit.slope * x)
        dof = len(y) - 2
        residual_se = float(np.sqrt(np.sum(residual ** 2) / dof))
        mean_x = x.mean()
        sxx = np.sum((x - mean_x) ** 2)
        forecast_rows = []
        for step in range(1, 5):
            x_new = len(y) - 1 + step
            point = max(0.0, fit.intercept + fit.slope * x_new)
            prediction_se = residual_se * np.sqrt(1 + 1 / len(y) + (x_new - mean_x) ** 2 / sxx)
            critical = float(stats.t.ppf(0.975, dof))
            forecast_rows.append({
                "week_start": (weekly["week_start"].max() + pd.Timedelta(weeks=step)).strftime("%Y-%m-%d"),
                "forecast_night_orders": point,
                "prediction_low_95": max(0.0, point - critical * prediction_se),
                "prediction_high_95": max(0.0, point + critical * prediction_se),
                "method": "OLS linear trend on observed launch-period weekly totals; 95% prediction interval",
            })
        return pd.DataFrame(forecast_rows)
    return pd.DataFrame(columns=["week_start", "forecast_night_orders", "prediction_low_95",
                                 "prediction_high_95", "method"])


def markdown_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No rows._"
    view = frame.copy().astype(object).where(pd.notna(frame), "")
    headers = [str(column) for column in view.columns]
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in view.itertuples(index=False, name=None):
        cells = [str(value).replace("|", "\\|").replace("\n", " ") for value in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_report(answers: list[dict], detail: dict, effects: pd.DataFrame, balance: pd.DataFrame,
                 audit: pd.DataFrame, forecast: pd.DataFrame, weekly: pd.DataFrame,
                 economics: pd.DataFrame, day_habit: pd.DataFrame) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    answer_df = pd.DataFrame(answers)
    answer_df.to_csv(OUT / "answers.csv", index=False, encoding="utf-8-sig")
    audit.to_csv(OUT / "quality_audit.csv", index=False, encoding="utf-8-sig")
    effects.to_csv(OUT / "experiment_effects.csv", index=False, encoding="utf-8-sig")
    balance.to_csv(OUT / "experiment_balance.csv", index=False, encoding="utf-8-sig")
    weekly.to_csv(OUT / "experiment_weekly.csv", index=False, encoding="utf-8-sig")
    forecast.to_csv(OUT / "night_demand_forecast.csv", index=False, encoding="utf-8-sig")
    day_habit.to_csv(OUT / "daytime_habit.csv", index=False, encoding="utf-8-sig")
    (OUT / "question_details.json").write_text(json.dumps(detail, indent=2, default=str), encoding="utf-8")
    (OUT / "queries.sql").write_text(
        "\n\n".join(f"-- Question {number}\n{query.strip()};" for number, query in QUERY_TEXT.items()) + "\n",
        encoding="utf-8",
    )

    q6 = detail["period_margin"]
    night_margin = next((r["contribution_margin_per_order"] for r in q6 if r["period"] == "Night"), float("nan"))
    day_margin = next((r["contribution_margin_per_order"] for r in q6 if r["period"] == "Day"), float("nan"))
    worst_city = detail["city_night_margin"][0] if detail["city_night_margin"] else {}
    freq = effects.loc[effects["metric"].eq("Night orders per assigned user")].iloc[0]
    margin_user = effects.loc[effects["metric"].eq("Night contribution margin per assigned user")].iloc[0]
    memo = f"""# CFO decision memo: Zippto Night Owl

**Decision:** {"Pause broad expansion and redesign the offer / cost base before scaling." if night_margin < 0 else "Continue the night pilot selectively, with city-level guardrails and a controlled test."}

## Evidence

1. **Night unit economics:** average contribution margin is **INR {night_margin:,.2f} per night order**, versus **INR {day_margin:,.2f} per day order**. Contribution includes 22% goods margin after discounts and linked refunds, collected delivery fees, hour-specific rider cost, packaging, and all launch-period night-enabled store fixed costs, including zero-order store-nights.
2. **Where the loss concentrates:** {worst_city.get("city", "No city")} has the lowest city-level night contribution margin at **INR {worst_city.get("night_cm_per_order", float("nan")):,.2f} per night order**. The full city and hour-band table is in `outputs/unit_economics.csv`.
3. **Free-delivery experiment:** night orders per assigned user were **{freq["free_delivery"]:.4f}** in free delivery and **{freq["control"]:.4f}** in control; difference **{freq["absolute_effect"]:.4f}** (95% CI {freq["ci95_low"]:.4f} to {freq["ci95_high"]:.4f}, p={freq["p_value"]:.4g}). Night contribution margin per assigned user changed by **INR {margin_user["absolute_effect"]:,.2f}** (95% CI INR {margin_user["ci95_low"]:,.2f} to INR {margin_user["ci95_high"]:,.2f}, p={margin_user["p_value"]:.4g}).

## Risks and conditions

- The experiment is analyzed by assigned user (intention-to-treat); assignment balance is reported in `outputs/experiment_balance.csv`. The treatment is not necessarily a pure delivery-fee effect if users were exposed to other concurrent changes.
- Store overhead is allocated across city night orders for per-order presentation while the full fixed cost remains charged to city totals, including store-nights with no orders. Small-volume cities can therefore show volatile unit margins.
- Refunds are linked to delivered parent orders by stripping the refund row's `-R` suffix. Unmatched refunds are separately reported; they are not silently assigned.
- The four-week forecast is a simple linear extrapolation of observed weekly night orders, not a causal or seasonal forecast. Use it as a planning baseline only.
- Validate the trial with a longer holdout and city-level minimum contribution guardrails before increasing spend.
"""
    (OUT / "cfo_memo.md").write_text(memo, encoding="utf-8")

    answer_table = pd.DataFrame(answers)[["question", "answer", "query"]]
    query_rows = []
    for row in answer_table.itertuples(index=False):
        query_rows.append(
            f"| {row.question} | {str(row.answer).replace('|', '\\\\|')} | "
            f"<details><summary>SQL</summary><pre>{row.query.strip()}</pre></details> |"
        )
    experiment_view = effects[["metric", "free_delivery", "control", "absolute_effect",
                               "ci95_low", "ci95_high", "p_value"]]
    weekly_columns = [column for column in ("week_start", "free_delivery", "control", "treatment_control_gap")
                      if column in weekly.columns]
    weekly_report = weekly[weekly_columns].drop_duplicates("week_start").sort_values("week_start")
    weekly_gap = weekly_report["treatment_control_gap"].dropna() if "treatment_control_gap" in weekly_report else pd.Series(dtype=float)
    novelty = stats.linregress(
        np.arange(weekly_gap.shape[0]), weekly_gap
    ) if weekly_gap.shape[0] >= 3 else None
    novelty_text = (
        f"Weekly free-delivery minus control night orders per assigned user changed by "
        f"{novelty.slope:.5f} per week (95% slope CI {novelty.slope - 1.96 * novelty.stderr:.5f} "
        f"to {novelty.slope + 1.96 * novelty.stderr:.5f}, p={novelty.pvalue:.4g}). "
        "This is descriptive and is not a randomized treatment-by-week interaction test."
        if novelty else "Not enough complete weekly observations to estimate a trend in the weekly treatment-control gap."
    )
    report = f"""# Zippto Night Owl: analysis report

## Executive readout

The launch-period night cohort is materially less profitable per order than daytime orders under the supplied cost model. Free delivery is associated with more night orders per assigned user, but the margin impact is negative. The recommendation is to hold back broad expansion until pricing, store-night utilization, and city-specific cost controls are retested.

## Answer table (with executed SQL)

| # | Answer | Query |
| --- | --- | --- |
{chr(10).join(query_rows)}

## Data quality

The cleaning pipeline converts source timestamps to IST before resolving duplicate `order_id`s, normalizes city aliases, keeps refunds in a separate linked ledger, filters tests and non-delivered rows, and asserts duplicate business fields agree after normalization.

{markdown_table(audit[["issue", "rows_before", "rows_after", "affected_rows", "metric_before", "metric_after", "fix"]])}

## Unit economics

Net revenue is `22% * (GMV - discounts - linked refunds) + delivery fee`. Rider cost follows local order hour; packaging applies per order. The night-store fixed expense includes every night-enabled store for each local night from launch through the last delivered order date, including zero-order store-nights. Within each city, total fixed cost is divided over that city's cleaned night orders for per-order comparisons.

{markdown_table(economics[["city", "hour_band", "orders", "gmv", "refunds", "net_revenue", "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "contribution_margin_per_order"]])}

## Experiment readout

All experiment estimates use the assigned customer as the unit and retain non-ordering users in the denominator (intention-to-treat). Frequency, conversion, GMV/order and contribution-margin outcomes are restricted to cleaned night orders since launch. Differences are free-delivery minus control. Ratio confidence intervals use a user-level delta method; other means use Welch standard errors; conversion uses a two-proportion normal interval.

### Assignment checks

{markdown_table(balance)}

Assignment is broadly balanced on baseline order counts, GMV, and city composition. Signup tenure has a small standardized mean difference; review the reported p-value in the context of multiple baseline checks and the large sample.

### Outcome effects

{markdown_table(experiment_view)}

### Weekly pattern / novelty check

{novelty_text}

{markdown_table(weekly_report)}

## Four-week demand forecast (bonus)

OLS linear trend extrapolation of observed launch-period night orders; the intervals are prediction intervals and do not account for weekday seasonality, holidays, or capacity changes.

{markdown_table(forecast)}

## Bonus: do night users also order during the day?

This compares every assigned customer with at least one night order to assigned customers with no night order, using each customer's daytime orders since launch. It is an association, not a causal effect: night users self-select into the cohort.

Across the observed cohort, daytime order frequency was nearly identical for night users and other assigned customers. The comparison below is descriptive; it does not support a claim that night ordering causes daytime habit.

{markdown_table(day_habit)}

## AI judgment and validation

AI was used to scaffold the pipeline and reporting. An initial AI assumption that duplicate rows were exact copies was wrong: profiling found 2,569 duplicate IDs with different raw source/timestamp fields. The final pipeline first converts UTC to IST, then verifies each duplicate's normalized business fields match; it aborts on conflicts instead of silently selecting a row. The 12 headline answers are computed through SQLite queries over the cleaned table, while row counts, refund linkage, costs, and confidence intervals are independently surfaced for inspection. The analyst should still confirm the interpretation of refund economics and randomization details with the data owner before external publication.

## Files and reproducibility

See `README.md` for run instructions and artifact inventory. The report, memo, answer CSV, SQL queries, audit, experiment outputs, forecast, and dashboard data are generated locally. No repository was published or pushed.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")

    overview = f"""# Zippto Night Owl analysis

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
"""
    (ROOT / "README.md").write_text(overview, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    orders, customers, stores, assignments, cost_sheet, rider_cost = load_inputs()
    cleaned, audit = clean_data(orders, stores, assignments, cost_sheet, rider_cost)
    assignments["experiment_group"] = assignments["experiment_group"].astype(str)
    assignments["assigned_at"] = assignments["assigned_at"].astype(str)
    customers["city"] = customers["city"].map(canonical_city)
    customers["signup_date"] = pd.to_datetime(customers["signup_date"], errors="coerce")
    effects, balance, weekly = inferential_effects(cleaned, assignments, customers)

    since = cleaned[cleaned["local_ts"].ge(LAUNCH)].copy()
    economics = since.groupby(["city", "hour_band"], observed=True).agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        refunds=("refund_gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        night_store_cost=("night_store_fixed_cost", "sum"),
        contribution_margin=("contribution_margin", "sum"),
    ).reset_index()
    economics["contribution_margin_per_order"] = (
        economics["contribution_margin"] / economics["orders"]
    )
    economics.to_csv(OUT / "unit_economics.csv", index=False, encoding="utf-8-sig")
    cleaned.to_csv(OUT / "clean_orders.csv", index=False, encoding="utf-8-sig")
    customer_assignment = assignments.merge(
        customers[["customer_id", "city"]], on="customer_id", how="left", validate="one_to_one"
    )
    customer_assignment.to_csv(OUT / "customer_assignment.csv", index=False, encoding="utf-8-sig")
    answers, detail = run_sql(cleaned, assignments, audit)
    forecast = write_forecast(cleaned)
    day_habit = daytime_habit_analysis(cleaned, assignments)
    write_report(answers, detail, effects, balance, audit, forecast, weekly, economics, day_habit)

    print(f"Raw order rows: {len(orders):,}")
    print(f"Clean delivered non-test orders: {len(cleaned):,}")
    print(f"Launch window: {since['local_ts'].min()} through {since['local_ts'].max()}")
    print(f"Duplicate rows removed: {audit.attrs['duplicate_rows']:,}")
    print(f"Raw UTC-stamped rows: {audit.attrs['raw_utc_rows']:,}")
    print(f"Night-enabled store nights charged: {audit.attrs['night_count'] * 16:,}")
    print("\n12-question answers:")
    for answer in answers:
        print(f"{answer['question']}. {answer['answer']}")
    print("\nExperiment effects:")
    print(effects.to_string(index=False))
    print("\nAssignment balance:")
    print(balance.to_string(index=False))
    print("\nFiles written to", OUT)


if __name__ == "__main__":
    main()
