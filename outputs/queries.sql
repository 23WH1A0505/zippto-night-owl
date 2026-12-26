-- Question 1
SELECT COUNT(*) AS answer
FROM clean_orders;

-- Question 2
SELECT city, ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY city
ORDER BY net_gmv DESC;

-- Question 3
SELECT 100.0 * SUM(is_night) / COUNT(*) AS answer
FROM clean_orders
WHERE local_ts >= :launch;

-- Question 4
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(gmv) AS aov
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Question 5
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * AVG(on_time) AS on_time_pct
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Question 6
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(contribution_margin) AS contribution_margin_per_order,
       SUM(contribution_margin) AS total_contribution_margin,
       COUNT(*) AS delivered_orders
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Question 7
SELECT city, AVG(contribution_margin) AS night_cm_per_order,
       SUM(contribution_margin) AS total_night_cm, COUNT(*) AS night_orders
FROM clean_orders
WHERE local_ts >= :launch AND is_night = 1
GROUP BY city
ORDER BY night_cm_per_order ASC;

-- Question 8
WITH customer_nights AS (
  SELECT customer_id, COUNT(*) AS night_orders
  FROM clean_orders
  WHERE local_ts >= :launch AND is_night = 1
  GROUP BY customer_id
)
SELECT 100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*) AS answer,
       COUNT(*) AS customers_with_night_order,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers
FROM customer_nights;

-- Question 9
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * SUM(refund_gmv) / SUM(gmv) AS refund_rate_pct,
       SUM(refund_gmv) AS refunded_gmv, SUM(gmv) AS gmv
FROM clean_orders
WHERE local_ts >= :launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Question 10
SELECT affected_rows AS answer FROM quality_audit WHERE issue = 'Duplicate order rows';

-- Question 11
SELECT affected_rows AS answer FROM quality_audit WHERE issue = 'UTC-stamped raw timestamps';

-- Question 12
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
ORDER BY experiment_group;
