# Zippto Night Owl: analysis report

## Executive readout

The launch-period night cohort is materially less profitable per order than daytime orders under the supplied cost model. Free delivery is associated with more night orders per assigned user, but the margin impact is negative. The recommendation is to hold back broad expansion until pricing, store-night utilization, and city-specific cost controls are retested.

## Answer table (with executed SQL)

| # | Answer | Query |
| --- | --- | --- |
| 1 | 316,981 delivered, non-test, de-duplicated orders (all dates) | <details><summary>SQL</summary><pre>SELECT COUNT(*) AS answer
FROM clean_orders</pre></details> |
| 2 | Bengaluru: INR 32,123,771.74; Mumbai: INR 29,164,027.49; Gurugram: INR 17,017,372.66; Hyderabad: INR 16,815,852.52 | <details><summary>SQL</summary><pre>SELECT city, ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY city
ORDER BY net_gmv DESC</pre></details> |
| 3 | 16.89% of cleaned delivered orders since launch | <details><summary>SQL</summary><pre>SELECT 100.0 * SUM(is_night) / COUNT(*) AS answer
FROM clean_orders
WHERE local_ts >= :launch</pre></details> |
| 4 | Night: INR 475.08; Day: INR 575.30 | <details><summary>SQL</summary><pre>SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(gmv) AS aov
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC</pre></details> |
| 5 | Night: 80.31%; Day: 66.58% | <details><summary>SQL</summary><pre>SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * AVG(on_time) AS on_time_pct
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC</pre></details> |
| 6 | Night: INR -24.36/order (total INR -714,893.05; n=29,343); Day: INR 94.88/order (total INR 13,699,481.55; n=144,383) | <details><summary>SQL</summary><pre>SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(contribution_margin) AS contribution_margin_per_order,
       SUM(contribution_margin) AS total_contribution_margin,
       COUNT(*) AS delivered_orders
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC</pre></details> |
| 7 | Hyderabad: INR -54.67 per night order; ranked from most negative | <details><summary>SQL</summary><pre>SELECT city, AVG(contribution_margin) AS night_cm_per_order,
       SUM(contribution_margin) AS total_night_cm, COUNT(*) AS night_orders
FROM clean_orders
WHERE local_ts >= :launch AND is_night = 1
GROUP BY city
ORDER BY night_cm_per_order ASC</pre></details> |
| 8 | 85.72% (7,687/8,968 customers) | <details><summary>SQL</summary><pre>WITH customer_nights AS (
  SELECT customer_id, COUNT(*) AS night_orders
  FROM clean_orders
  WHERE local_ts >= :launch AND is_night = 1
  GROUP BY customer_id
)
SELECT 100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*) AS answer,
       COUNT(*) AS customers_with_night_order,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers
FROM customer_nights</pre></details> |
| 9 | Night: 2.72% (INR 378,998.28 refunded / INR 13,940,154.26 GMV); Day: 1.81% (INR 1,503,782.75 refunded / INR 83,063,651.18 GMV) | <details><summary>SQL</summary><pre>SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * SUM(refund_gmv) / SUM(gmv) AS refund_rate_pct,
       SUM(refund_gmv) AS refunded_gmv, SUM(gmv) AS gmv
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC</pre></details> |
| 10 | 3,702 duplicate order rows removed | <details><summary>SQL</summary><pre>SELECT affected_rows AS answer FROM quality_audit WHERE issue = 'Duplicate order rows'</pre></details> |
| 11 | 102,224 raw rows have UTC Z timestamps | <details><summary>SQL</summary><pre>SELECT affected_rows AS answer FROM quality_audit WHERE issue = 'UTC-stamped raw timestamps'</pre></details> |
| 12 | control: 0.65013 night orders/user (13,589/20,902); free_delivery: 0.74671 night orders/user (15,754/21,098); lift: 14.85% | <details><summary>SQL</summary><pre>WITH arm_users AS (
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
ORDER BY experiment_group</pre></details> |

## Data quality

The cleaning pipeline converts source timestamps to IST before resolving duplicate `order_id`s, normalizes city aliases, keeps refunds in a separate linked ledger, filters tests and non-delivered rows, and asserts duplicate business fields agree after normalization.

| issue | rows_before | rows_after | affected_rows | metric_before | metric_after | fix |
| --- | --- | --- | --- | --- | --- | --- |
| Raw order rows | 340249 | 340249 | 0 | 340,249 raw rows | 340,249 raw rows | Loaded every source row. |
| Duplicate order rows | 340249 | 336547 | 3702 | 3,702 duplicate rows | 0 duplicate order IDs | Deduplicated on order_id after IST normalization; preferred app row where an app/legacy twin existed. |
| Non-canonical city values | 340249 | 340249 | 102359 | 13 raw spellings | 4 canonical cities | Trimmed/case-normalized city aliases to Bengaluru, Mumbai, Gurugram, or Hyderabad. |
| UTC-stamped raw timestamps | 340249 | 340249 | 102224 | 102,224 UTC-stamped rows | 0 UTC timestamps left unconverted | Parsed Z timestamps as UTC and converted to IST; naive app timestamps were interpreted as IST. |
| Refund ledger rows | 336547 | 326542 | 10005 | 10,128 raw / 10,005 unique refund rows after dedupe | 10,005 linked to delivered parent | Kept refunds out of the delivered-order denominator; linked negative refund rows to the delivered parent order by removing -R. |
| Test order rows | 336547 | 335647 | 900 | 917 raw / 900 unique test rows after dedupe | 0 test rows in analytic data | Excluded is_test=true rows. |
| Cancelled order rows | 336547 | 327856 | 8691 | 8,793 raw / 8,691 unique cancelled rows | 0 cancelled rows in analytic data | Excluded CANCELLED status rows. |
| Non-delivered unique rows | 336547 | 316981 | 19566 | 336,547 unique rows after deduplication | 316,981 delivered, non-test orders | Excluded REFUNDED ledger rows, CANCELLED rows, and test rows; retained delivered non-test orders only. |
| Refund rows without a cleaned delivered parent | 10005 | 10005 | 0 | 10,005 refund rows | 0 unmatched refund rows | Refund parents are matched by the order ID with its trailing -R removed. |

## Unit economics

Net revenue is `22% * (GMV - discounts - linked refunds) + delivery fee`. Rider cost follows local order hour; packaging applies per order. The night-store fixed expense includes every night-enabled store for each local night from launch through the last delivered order date, including zero-order store-nights. Within each city, total fixed cost is divided over that city's cleaned night orders for per-order comparisons.

| city | hour_band | orders | gmv | refunds | net_revenue | rider_cost | packaging_cost | night_store_cost | contribution_margin | contribution_margin_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | Afternoon (12-15) | 10203 | 5952758.61 | 107582.23 | 1411028.496 | 346902.0 | 71421.0 | 0.0 | 992705.496 | 97.29545192590415 |
| Bengaluru | Early morning (04-07) | 1432 | 842148.33 | 12668.26 | 200379.0192 | 48688.0 | 10024.0 | 0.0 | 141667.0192 | 98.92948268156425 |
| Bengaluru | Evening (16-19) | 14848 | 8466104.38 | 160315.69 | 2013286.0476 | 504832.0 | 103936.0 | 0.0 | 1404518.0476 | 94.59307971443965 |
| Bengaluru | Late evening (20-23) | 13361 | 7654808.07 | 133856.23 | 1819843.3336 | 493930.0 | 93527.0 | 0.0 | 1232386.3336 | 92.23758203727266 |
| Bengaluru | Morning (08-11) | 8835 | 5046483.06 | 96929.39 | 1199556.0706 | 300390.0 | 61845.0 | 0.0 | 837321.0706 | 94.77318286361064 |
| Bengaluru | Night (00-03) | 10070 | 4806626.25 | 133805.16 | 1122497.142 | 584060.0 | 70490.0 | 515200.0 | -47252.858 | -4.692438728897716 |
| Gurugram | Afternoon (12-15) | 5479 | 3176543.93 | 61181.57 | 753359.1146 | 186286.0 | 38353.0 | 0.0 | 528720.1146 | 96.49938211352436 |
| Gurugram | Early morning (04-07) | 789 | 446610.86 | 8806.64 | 106016.5974 | 26826.0 | 5523.0 | 0.0 | 73667.5974 | 93.36831102661597 |
| Gurugram | Evening (16-19) | 7915 | 4568177.05 | 76974.7 | 1085546.2224 | 269110.0 | 55405.0 | 0.0 | 761031.2224 | 96.15050188250157 |
| Gurugram | Late evening (20-23) | 6963 | 4019490.72 | 67510.39 | 956025.8796 | 257630.0 | 48741.0 | 0.0 | 649654.8796 | 93.30100238402987 |
| Gurugram | Morning (08-11) | 4624 | 2671225.8 | 52357.55 | 633609.5232 | 157216.0 | 32368.0 | 0.0 | 444025.5232 | 96.02628096885813 |
| Gurugram | Night (00-03) | 5239 | 2469618.56 | 67463.41 | 575513.098 | 303862.0 | 36673.0 | 515199.99999999994 | -280221.90199999994 | -53.48766978430997 |
| Hyderabad | Afternoon (12-15) | 5435 | 3126501.39 | 54487.3 | 743723.4204000001 | 184790.0 | 38045.0 | 0.0 | 520888.4204 | 95.83963576816927 |
| Hyderabad | Early morning (04-07) | 768 | 448391.69 | 4619.02 | 107193.3932 | 26112.0 | 5376.0 | 0.0 | 75705.3932 | 98.57473072916667 |
| Hyderabad | Evening (16-19) | 7749 | 4456916.95 | 76276.26 | 1059487.1604 | 263466.0 | 54243.0 | 0.0 | 741778.1604 | 95.72566271777004 |
| Hyderabad | Late evening (20-23) | 6874 | 3977527.12 | 65890.73 | 945786.5006 | 254164.0 | 48118.0 | 0.0 | 643504.5006 | 93.61427125400058 |
| Hyderabad | Morning (08-11) | 4755 | 2703453.87 | 57692.89 | 640954.9686 | 161670.0 | 33285.0 | 0.0 | 445999.9686 | 93.79599760252367 |
| Hyderabad | Night (00-03) | 5061 | 2420228.8 | 58201.1 | 567464.5836 | 293538.0 | 35427.0 | 515199.99999999994 | -276700.4164 | -54.673071803991306 |
| Mumbai | Afternoon (12-15) | 9387 | 5420786.7 | 106442.98 | 1286214.4982 | 319158.0 | 65709.0 | 0.0 | 901347.4982 | 96.02082648343455 |
| Mumbai | Early morning (04-07) | 1340 | 761910.89 | 15021.91 | 181021.08120000002 | 45560.0 | 9380.0 | 0.0 | 126081.0812 | 94.09035910447761 |
| Mumbai | Evening (16-19) | 13445 | 7692446.43 | 133024.38 | 1830482.0106 | 457130.0 | 94115.0 | 0.0 | 1279237.0106 | 95.14592864261807 |
| Mumbai | Late evening (20-23) | 12179 | 7033665.76 | 131438.28 | 1670027.9912 | 450342.0 | 85253.0 | 0.0 | 1134432.9912 | 93.14664514327941 |
| Mumbai | Morning (08-11) | 8002 | 4597699.57 | 80706.35 | 1092891.2256 | 272068.0 | 56014.0 | 0.0 | 764809.2256 | 95.57725888527868 |
| Mumbai | Night (00-03) | 8973 | 4243680.65 | 119528.61 | 987727.1252 | 520434.0 | 62811.0 | 515200.0 | -110717.87479999999 | -12.339003098183438 |

## Experiment readout

All experiment estimates use the assigned customer as the unit and retain non-ordering users in the denominator (intention-to-treat). Frequency, conversion, GMV/order and contribution-margin outcomes are restricted to cleaned night orders since launch. Differences are free-delivery minus control. Ratio confidence intervals use a user-level delta method; other means use Welch standard errors; conversion uses a two-proportion normal interval.

### Assignment checks

| balance_variable | free_delivery_mean | control_mean | standardized_mean_difference | p_value |
| --- | --- | --- | --- | --- |
| baseline_orders | 3.40757417764717 | 3.4141230504257964 | -0.002149467801319628 | 0.8256813902954211 |
| baseline_gmv | 1961.7794449710875 | 1972.910631996938 | -0.006073728251828266 | 0.5337231001392788 |
| signup_days | -253.61716750402883 | -256.56879724428285 | 0.02554993072266113 | 0.008847049709197698 |
| city distribution (chi-square) |  |  |  | 0.49248947810412347 |

Assignment is broadly balanced on baseline order counts, GMV, and city composition. Signup tenure has a small standardized mean difference; review the reported p-value in the context of multiple baseline checks and the large sample.

### Outcome effects

| metric | free_delivery | control | absolute_effect | ci95_low | ci95_high | p_value |
| --- | --- | --- | --- | --- | --- | --- |
| Night conversion rate | 0.21528106929566784 | 0.2117500717634676 | 0.0035309975322002363 | -0.004307193715275033 | 0.011369188779675505 | 0.37726161867984087 |
| Night orders per assigned user | 0.74670584889563 | 0.6501291742416994 | 0.0965766746539306 | 0.06696033469292803 | 0.12619301461493318 | 1.6609750493178342e-10 |
| Night AOV (GMV / night order) | 475.5359407134696 | 474.54272205460296 | 0.9932186588666241 | -4.206556439971073 | 6.192993757704321 | 0.7081192214413328 |
| Night contribution margin per assigned user | -26.703256038665803 | -7.248481259986073 | -19.45477477867973 | -20.81308047546639 | -18.096469081893073 | 1.4196395854377335e-171 |
| Night contribution margin per order | -35.76141271447068 | -11.149293935994473 | -24.61211877847621 | -26.156744840053722 | -23.067492716898695 | 4.0824196198206025e-214 |

### Weekly pattern / novelty check

Weekly free-delivery minus control night orders per assigned user changed by -0.00337 per week (95% slope CI -0.00462 to -0.00213, p=0.001801). This is descriptive and is not a randomized treatment-by-week interaction test.

| week_start | free_delivery | control | treatment_control_gap |
| --- | --- | --- | --- |
| 2026-09-28 00:00:00 | 0.10839890036970329 | 0.07937039517749497 | 0.029028505192208315 |
| 2026-10-05 00:00:00 | 0.10034126457484122 | 0.07889197206008994 | 0.021449292514751278 |
| 2026-10-12 00:00:00 | 0.09536448952507347 | 0.08511147258635537 | 0.010253016938718093 |
| 2026-10-19 00:00:00 | 0.09043511233292255 | 0.07903549899531145 | 0.011399613337611095 |
| 2026-10-26 00:00:00 | 0.08830220874016495 | 0.08013587216534303 | 0.008166336574821922 |
| 2026-11-02 00:00:00 | 0.09166745663096028 | 0.08147545689407712 | 0.010191999736883159 |
| 2026-11-09 00:00:00 | 0.08797042373684709 | 0.08185819538800115 | 0.006112228348845936 |
| 2026-11-16 00:00:00 | 0.08422599298511707 | 0.08425031097502632 | -2.4317989909247717e-05 |

## Four-week demand forecast (bonus)

OLS linear trend extrapolation of observed launch-period night orders; the intervals are prediction intervals and do not account for weekday seasonality, holidays, or capacity changes.

| week_start | forecast_night_orders | prediction_low_95 | prediction_high_95 | method |
| --- | --- | --- | --- | --- |
| 2026-11-23 | 3435.6428571428573 | 3161.7249408521852 | 3709.5607734335294 | OLS linear trend on observed launch-period weekly totals; 95% prediction interval |
| 2026-11-30 | 3384.035714285714 | 3090.528078520587 | 3677.5433500508416 | OLS linear trend on observed launch-period weekly totals; 95% prediction interval |
| 2026-12-07 | 3332.4285714285716 | 3017.015221810443 | 3647.8419210467 | OLS linear trend on observed launch-period weekly totals; 95% prediction interval |
| 2026-12-14 | 3280.8214285714284 | 2941.634796376551 | 3620.008060766306 | OLS linear trend on observed launch-period weekly totals; 95% prediction interval |

## Bonus: do night users also order during the day?

This compares every assigned customer with at least one night order to assigned customers with no night order, using each customer's daytime orders since launch. It is an association, not a causal effect: night users self-select into the cohort.

Across the observed cohort, daytime order frequency was nearly identical for night users and other assigned customers. The comparison below is descriptive; it does not support a claim that night ordering causes daytime habit.

| metric | night_user_n | no_night_user_n | night_user_mean | no_night_user_mean | difference | ci95_low | ci95_high | p_value | interpretation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Daytime orders per assigned user | 8968 | 33032 | 3.4391168599464765 | 3.437303221118915 | 0.001813638827561359 | -0.06943824966175013 | 0.07306552731687285 | 0.9602110190431956 | Descriptive association only; night users self-select and are not randomized as a cohort. |
| Daytime GMV per assigned user | 8968 | 33032 | 1976.5446788581623 | 1978.0212672559942 | -1.476588397831847 | -44.0749800311463 | 41.12180323548261 | 0.9458347472318801 | Descriptive association only; night users self-select and are not randomized as a cohort. |

## AI judgment and validation

AI was used to scaffold the pipeline and reporting. An initial AI assumption that duplicate rows were exact copies was wrong: profiling found 2,569 duplicate IDs with different raw source/timestamp fields. The final pipeline first converts UTC to IST, then verifies each duplicate's normalized business fields match; it aborts on conflicts instead of silently selecting a row. The 12 headline answers are computed through SQLite queries over the cleaned table, while row counts, refund linkage, costs, and confidence intervals are independently surfaced for inspection. The analyst should still confirm the interpretation of refund economics and randomization details with the data owner before external publication.

## Files and reproducibility

See `README.md` for run instructions and artifact inventory. The report, memo, answer CSV, SQL queries, audit, experiment outputs, forecast, and dashboard data are generated locally. No repository was published or pushed.

---

## CFO decision memo

**Decision:** Pause broad expansion and redesign the offer / cost base before scaling.

## Evidence

1. **Night unit economics:** average contribution margin is **INR -24.36 per night order**, versus **INR 94.88 per day order**. Contribution includes 22% goods margin after discounts and linked refunds, collected delivery fees, hour-specific rider cost, packaging, and all launch-period night-enabled store fixed costs, including zero-order store-nights.
2. **Where the loss concentrates:** Hyderabad has the lowest city-level night contribution margin at **INR -54.67 per night order**. The full city and hour-band table is in `outputs/unit_economics.csv`.
3. **Free-delivery experiment:** night orders per assigned user were **0.7467** in free delivery and **0.6501** in control; difference **0.0966** (95% CI 0.0670 to 0.1262, p=1.661e-10). Night contribution margin per assigned user changed by **INR -19.45** (95% CI INR -20.81 to INR -18.10, p=1.42e-171).

## Risks and conditions

- The experiment is analyzed by assigned user (intention-to-treat); assignment balance is reported in `outputs/experiment_balance.csv`. The treatment is not necessarily a pure delivery-fee effect if users were exposed to other concurrent changes.
- Store overhead is allocated across city night orders for per-order presentation while the full fixed cost remains charged to city totals, including store-nights with no orders. Small-volume cities can therefore show volatile unit margins.
- Refunds are linked to delivered parent orders by stripping the refund row's `-R` suffix. Unmatched refunds are separately reported; they are not silently assigned.
- The four-week forecast is a simple linear extrapolation of observed weekly night orders, not a causal or seasonal forecast. Use it as a planning baseline only.
- Validate the trial with a longer holdout and city-level minimum contribution guardrails before increasing spend.
