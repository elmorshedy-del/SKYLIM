"""Celeste draft-only quote calculation. USD, passenger road miles, and minutes."""
from argparse import ArgumentParser
from decimal import Decimal, InvalidOperation, ROUND_CEILING

D = Decimal


def nonnegative(value):
    try:
        x = D(str(value))
    except InvalidOperation as e:
        raise ValueError("Inputs must be finite nonnegative numbers.") from e
    if not x.is_finite() or x < 0:
        raise ValueError("Inputs must be finite nonnegative numbers.")
    return x


def cents_up(value):
    return value.quantize(D("0.01"), rounding=ROUND_CEILING)


def market_target(passenger_miles):
    m = nonnegative(passenger_miles)
    if m == 0:
        raise ValueError("Use a positive passenger road distance.")
    return D("160") + D("2.90") * min(m, 25) + D("4.80") * max(m - 25, 0)


def estimate_cost_floor(*, committed_minutes, total_miles, cash_costs,
                        remittance_rate=0, remittance_flat=0):
    """Illustrative 15% floor. Use verified business costs/fee rules in production."""
    time, miles, cash, rate, flat = map(nonnegative, (
        committed_minutes, total_miles, cash_costs, remittance_rate, remittance_flat))
    card_pct = D(".029")
    margin = D(".15")
    keep_fraction = 1 - margin - card_pct * (1 + rate)
    if time == 0 or keep_fraction <= 0:
        raise ValueError("Invalid committed time or percentage inputs.")
    expenses = D("50") * time / 60 + D(".60") * miles + cash + D("22")
    fare = (expenses + D(".30") + card_pct * flat) / keep_fraction
    return cents_up(fare * (1 + rate) + flat)


def quote(passenger_miles, cost_floor, discount=0):
    """Return customer-facing amounts in USD. Discount cannot breach the floor."""
    raw_market = market_target(passenger_miles)
    floor = nonnegative(cost_floor)
    if floor == 0:
        raise ValueError("A computed cost floor is required.")
    requested = nonnegative(discount)
    ceil_five = lambda x: (x / 5).to_integral_value(rounding=ROUND_CEILING) * 5
    safe_floor = ceil_five(floor)
    list_price = ceil_five(max(raw_market, floor))
    # Subtract only a permitted credit, then round up as for every final fare.
    final_price = ceil_five(max(safe_floor, list_price - requested))
    return {"market_target": cents_up(raw_market), "cost_floor": safe_floor,
            "list_price": list_price, "discount_applied": list_price - final_price,
            "customer_total": final_price}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("passenger_miles")
    p.add_argument("--cost-floor", required=True, help="Automatically calculated all-in floor in USD")
    p.add_argument("--discount", default="0", help="Approved discount in USD, if any")
    args = p.parse_args()
    try:
        for label, amount in quote(args.passenger_miles, args.cost_floor, args.discount).items():
            print(f"{label}: ${amount:.2f}")
    except ValueError as e:
        p.error(str(e))
