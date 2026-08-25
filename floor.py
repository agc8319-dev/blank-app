"""Floor economics for live selling.

The number that matters mid-auction is not the comp — it is the hammer price
below which the lot loses money once the platform takes its cut. Fees come off
the hammer, so breaking even on a $100 card costs more than $100 of hammer:

    net    = hammer * (1 - rate) - flat
    hammer = (cost_basis + flat) / (1 - rate)

Defaults below reflect Whatnot's commission plus payment processing at the time
of writing. Rates change and vary by category — check them against your own
payouts and adjust in the app rather than trusting these.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_COMMISSION_PCT = 8.0
DEFAULT_PAYMENT_PCT = 2.9
DEFAULT_PAYMENT_FLAT = 0.30
DEFAULT_COMP_FLOOR_PCT = 60.0
DEFAULT_AIRTIME_SECONDS = 45


@dataclass(frozen=True)
class FeeModel:
    commission_pct: float = DEFAULT_COMMISSION_PCT
    payment_pct: float = DEFAULT_PAYMENT_PCT
    payment_flat: float = DEFAULT_PAYMENT_FLAT

    @property
    def rate(self) -> float:
        """Combined percentage cut, as a fraction of hammer."""
        return (self.commission_pct + self.payment_pct) / 100.0


def net_proceeds(hammer: float, fees: FeeModel) -> float:
    """What actually lands in your account from a given hammer price."""
    if hammer <= 0:
        return 0.0
    return hammer * (1 - fees.rate) - fees.payment_flat


def break_even(cost_basis: float, fees: FeeModel) -> float:
    """Hammer price at which net proceeds exactly cover cost basis."""
    if fees.rate >= 1:
        return float("inf")
    return (max(cost_basis, 0.0) + fees.payment_flat) / (1 - fees.rate)


def suggest_floor(
    cost_basis: float,
    comp_low: float,
    fees: FeeModel,
    comp_floor_pct: float = DEFAULT_COMP_FLOOR_PCT,
) -> float:
    """The higher of breaking even and a chosen share of the low comp.

    Break-even alone would let a $900 card go for $60 just because it cost $50.
    The comp share stops that; break-even stops the comp share from setting a
    floor you would lose money at.
    """
    comp_based = (comp_low or 0.0) * (comp_floor_pct / 100.0)
    return max(break_even(cost_basis, fees), comp_based)


def effective_floor(lot: dict, fees: FeeModel, comp_floor_pct: float) -> float:
    """A lot's floor: the manual override if set, else the suggestion."""
    override = lot.get("floor_override")
    if override not in (None, "", 0):
        try:
            return float(override)
        except (TypeError, ValueError):
            pass
    return suggest_floor(
        float(lot.get("cost_basis") or 0.0),
        float(lot.get("comp_low") or 0.0),
        fees,
        comp_floor_pct,
    )


def bid_verdict(current_bid: float, floor_price: float, cost_basis: float, fees: FeeModel) -> dict:
    """Where a live bid sits relative to the floor. Drives the on-screen state."""
    net = net_proceeds(current_bid, fees)
    profit = net - float(cost_basis or 0.0)
    breakeven_price = break_even(float(cost_basis or 0.0), fees)

    if current_bid <= 0:
        state = "waiting"
    elif current_bid < breakeven_price:
        state = "losing"
    elif current_bid < floor_price:
        state = "under_floor"
    else:
        state = "clear"

    return {
        "state": state,
        "net": net,
        "profit": profit,
        "break_even": breakeven_price,
        "to_floor": max(floor_price - current_bid, 0.0),
    }


def comp_confidence(comp_n: int | None, comp_low: float | None, comp_high: float | None) -> str:
    """How much weight the comp range deserves.

    A single sale is a data point, not a price — the distinction that costs
    money when two similar-looking sales turn out to be different cards.
    """
    count = int(comp_n or 0)
    if count <= 0:
        return "none"
    if count == 1:
        return "single"
    if comp_low and comp_high and comp_low > 0:
        spread = (comp_high - comp_low) / comp_low
        if spread > 0.5:
            return "wide"
    return "ok"


def show_summary(lots: list[dict], fees: FeeModel, comp_floor_pct: float) -> dict:
    """Aggregate the sheet: money at risk, floor value, and pace."""
    total_cost = sum(float(lot.get("cost_basis") or 0.0) for lot in lots)
    total_floor = sum(effective_floor(lot, fees, comp_floor_pct) for lot in lots)
    total_comp = sum(float(lot.get("comp_low") or 0.0) for lot in lots)
    seconds = sum(
        int(lot.get("airtime_seconds") or DEFAULT_AIRTIME_SECONDS) for lot in lots
    )

    sold = [lot for lot in lots if lot.get("status") == "sold"]
    realized = sum(float(lot.get("sold_price") or 0.0) for lot in sold)
    realized_net = sum(net_proceeds(float(lot.get("sold_price") or 0.0), fees) for lot in sold)
    realized_cost = sum(float(lot.get("cost_basis") or 0.0) for lot in sold)

    hours = seconds / 3600.0
    return {
        "lots": len(lots),
        "total_cost": total_cost,
        "total_floor": total_floor,
        "total_comp": total_comp,
        "runtime_seconds": seconds,
        "floor_per_hour": (total_floor / hours) if hours else 0.0,
        "sold_count": len(sold),
        "realized": realized,
        "realized_net": realized_net,
        "realized_profit": realized_net - realized_cost,
    }


def format_runtime(seconds: int) -> str:
    hours, remainder = divmod(int(seconds), 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"
