# CFO decision memo: Zippto Night Owl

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
