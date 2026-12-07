import math
from dataclasses import dataclass
from typing import Any, List, Mapping, Optional

from bot.exceptions import InvalidParameter

_SPEC_KEYS = ("entry_price", "exit_price", "direction", "amount")


@dataclass(frozen=True)
class LimitEntryExit:
    entry_price: float
    exit_price: float
    direction: int
    amount: float


@dataclass(frozen=True)
class OrderIntent:
    side: int
    price: float
    qty: float
    role: str


@dataclass(frozen=True)
class RestingDecision:
    cancel: bool
    place: Optional[OrderIntent]


def parse_limit_entry_exit(parameters: Mapping[str, Any]) -> Optional[LimitEntryExit]:
    if any(key not in parameters for key in _SPEC_KEYS):
        return None
    return LimitEntryExit(
        entry_price=_positive(parameters["entry_price"], "entry_price"),
        exit_price=_positive(parameters["exit_price"], "exit_price"),
        direction=_direction(parameters["direction"]),
        amount=_positive(parameters["amount"], "amount"),
    )


def plan_limit_entry_exit(
    spec: LimitEntryExit,
    close: float,
    position_side: int,
    position_qty: float,
) -> Optional[OrderIntent]:
    side = int(position_side)
    qty = float(position_qty)
    if side == 0 or qty == 0:
        if spec.direction == 1 and close <= spec.entry_price:
            return OrderIntent(
                side=1, price=spec.entry_price, qty=spec.amount, role="entry"
            )
        if spec.direction == -1 and close >= spec.entry_price:
            return OrderIntent(
                side=-1, price=spec.entry_price, qty=spec.amount, role="entry"
            )
        return None
    if qty > 0 and side == spec.direction == 1 and close >= spec.exit_price:
        return OrderIntent(side=-1, price=spec.exit_price, qty=qty, role="exit")
    if qty > 0 and side == spec.direction == -1 and close <= spec.exit_price:
        return OrderIntent(side=1, price=spec.exit_price, qty=qty, role="exit")
    return None


def reconcile_resting_order(
    intent: Optional[OrderIntent],
    resting: List[Mapping[str, Any]],
    price_precision: int,
) -> RestingDecision:
    if intent is None:
        return RestingDecision(cancel=bool(resting), place=None)
    if len(resting) == 1 and _matches(intent, resting[0], price_precision):
        return RestingDecision(cancel=False, place=None)
    return RestingDecision(cancel=bool(resting), place=intent)


def _positive(value: Any, name: str) -> float:
    number = _float(value, name)
    if not math.isfinite(number) or not number > 0:
        raise InvalidParameter("%s must be > 0" % name)
    return number


def _direction(value: Any) -> int:
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise InvalidParameter("direction must be 1 or -1")
        value = value[0]
    number = _float(value, "direction")
    if number == 1:
        return 1
    if number == -1:
        return -1
    raise InvalidParameter("direction must be 1 or -1")


def _float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise InvalidParameter("%s is not a number" % name)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            raise InvalidParameter("%s is not a number" % name) from None
    return float(value)


def _matches(intent: OrderIntent, order: Mapping[str, Any], price_precision: int) -> bool:
    try:
        side = int(order["side"])
        price = round(float(order["price"]), price_precision)
        qty = float(order["qty"])
    except (KeyError, TypeError, ValueError):
        return False
    return (
        side == intent.side
        and price == round(float(intent.price), price_precision)
        and qty == float(intent.qty)
    )
