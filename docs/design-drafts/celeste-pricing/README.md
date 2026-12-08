# Celeste's final launch-pricing draft

Use [calculator.py](./calculator.py) as the executable reference. It is not used by live SKYLIM.

1. Market target = $160 + $2.90 × the first 25 passenger road miles + $4.80 × the remaining passenger road miles.
2. Compute Celeste's all-in floor automatically: count occupied, approach, wait and empty time and miles; include real tolls, relevant charges and processing. Model an empty return unless a next job is confirmed. Preserve the 15% modeled operating margin. Count any amounts remitted to a third party separately from retained fare. Do not double count fees.
3. Show whichever is higher as one upfront fare, rounded **up** to the next $5. If an approved credit applies, the final price must still clear the floor. Do not silently reduce a publicly promised offer; coordinate offer terms and disclose the effective discount before payment. No promotional stacking by default.

Do not add county tables, region multipliers, airport exceptions, new prompts, price-review steps or a form just because the trip is long. Use one formula for every already-supported service area. Preserve existing availability, dispatch authority, payment safety and eligibility checks. Handle missing inputs with the existing server-side routing/estimate behavior and conservative cost assumptions, not a zero floor. The model is a competitive market target, not a promise to match a competitor.

## How to run

```sh
python3 calculator.py 62.9 --cost-floor 448.37
```

Palmer Square, Princeton to JFK: 62.9 passenger miles. Raw mileage target **$414.42** (rounded **$415**). With the illustrative empty-return inputs of 269 committed minutes, 139.4 operating miles, $38 in cash trip costs and the modeled fees, the customer total is **$450**. These are example inputs, not live routing or remittance rules. The helper `estimate_cost_floor()` reproduces the modeled floor from those inputs; it does not replace the existing geographic authority or tax/fee configuration.

## Integrator notes

Start on the current live-target code branch after separately confirming the branch. Implement in the existing server-side rates/quote layer; do not wire this docs folder directly into the app. Use one integer-cent quote across booking, discounts, payment and receipt. Verify unit conversions, 25-mile continuity, rounding, and discount caps; test use of existing demand, return uncertainty and fare locking. Run a staging/shadow comparison before any production change. Do not treat a fee assumption in the draft as legal or dispatch approval.
