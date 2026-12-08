import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from bot.exceptions import InvalidParameter
from bot.limit_entry_exit import OrderIntent

_TRIO = ("lookback", "exit_lookback", "amount")
_LIMIT_MARKERS = ("entry_price", "exit_price", "direction")
_BREAKOUT_MARKERS = ("lookback", "exit_lookback", "stop_pct", "trade_side")


@dataclass(frozen=True)
class CloseExtreme:
    lookback: int
    exit_lookback: int
    amount: float
    side: int
    stop_pct: Optional[float]


def parameter_families_conflict(parameters: Mapping[str, Any]) -> bool:
    if not isinstance(parameters, Mapping):
        return False
    return _has_any(parameters, _LIMIT_MARKERS) and _has_any(
        parameters, _BREAKOUT_MARKERS
    )


def parse_close_extreme(parameters: Mapping[str, Any]) -> Optional[CloseExtreme]:
    if not isinstance(parameters, Mapping):
        return None
    if any(key not in parameters for key in _TRIO):
        return None
    if _has_any(parameters, _LIMIT_MARKERS):
        return None
    return CloseExtreme(
        lookback=_positive_int(parameters["lookback"], "lookback"),
        exit_lookback=_positive_int(parameters["exit_lookback"], "exit_lookback"),
        amount=_positive(parameters["amount"], "amount"),
        side=_trade_side(parameters),
        stop_pct=_optional_stop(parameters),
    )


def plan_close_extreme(
    spec: CloseExtreme,
    closes: Sequence[float],
    position_side: int,
    position_qty: float,
    entry_price: float,
) -> Optional[OrderIntent]:
    series = [float(price) for price in closes]
    if not series:
        return None
    close = series[-1]
    side = int(position_side)
    qty = float(position_qty)
    if side == spec.side and qty > 0:
        if _stop_hit(spec, close, entry_price) or _extreme_exit(spec, series, close):
            return OrderIntent(side=-spec.side, price=close, qty=qty, role="exit")
        return None
    if side == 0 or qty == 0:
        if _extreme_entry(spec, series, close):
            return OrderIntent(
                side=spec.side, price=close, qty=spec.amount, role="entry"
            )
        return None
    return None


def _extreme_entry(spec: CloseExtreme, series: Sequence[float], close: float) -> bool:
    window = _prior(series, spec.lookback)
    if window is None:
        return False
    if spec.side == 1:
        return close > max(window)
    return close < min(window)


def _extreme_exit(spec: CloseExtreme, series: Sequence[float], close: float) -> bool:
    window = _prior(series, spec.exit_lookback)
    if window is None:
        return False
    if spec.side == 1:
        return close < min(window)
    return close > max(window)


def _prior(series: Sequence[float], count: int) -> Optional[Sequence[float]]:
    if len(series) < count + 1:
        return None
    return series[-(count + 1) : -1]


def _stop_hit(spec: CloseExtreme, close: float, entry_price: float) -> bool:
    if spec.stop_pct is None:
        return False
    entry = float(entry_price)
    if not entry > 0:
        return False
    if spec.side == -1:
        return close >= round(entry * (1 + spec.stop_pct / 100.0), 8)
    return close <= round(entry * (1 - spec.stop_pct / 100.0), 8)


def _trade_side(parameters: Mapping[str, Any]) -> int:
    if "trade_side" not in parameters:
        return 1
    value = parameters.get("trade_side")
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise InvalidParameter("trade_side must be long or short")
        value = value[0]
    if value is None or value == "" or value == "long":
        return 1
    if value == "short":
        return -1
    raise InvalidParameter("trade_side must be long or short")


def _optional_stop(parameters: Mapping[str, Any]) -> Optional[float]:
    if "stop_pct" not in parameters:
        return None
    value = parameters.get("stop_pct")
    if value is None or value == "":
        return None
    return _positive(value, "stop_pct")


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise InvalidParameter("%s must be a positive integer" % name)
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            raise InvalidParameter("%s must be a positive integer" % name) from None
    elif isinstance(value, (int, float)):
        number = float(value)
    else:
        raise InvalidParameter("%s must be a positive integer" % name)
    if not math.isfinite(number):
        raise InvalidParameter("%s must be a positive integer" % name)
    whole = int(number)
    if number <= 0 or number != whole:
        raise InvalidParameter("%s must be a positive integer" % name)
    return whole


def _positive(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise InvalidParameter("%s is not a number" % name)
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            raise InvalidParameter("%s is not a number" % name) from None
    else:
        number = float(value)
    if not math.isfinite(number) or not number > 0:
        raise InvalidParameter("%s must be > 0" % name)
    return round(number, 8)


def _has_any(parameters: Mapping[str, Any], keys: Sequence[str]) -> bool:
    return any(key in parameters for key in keys)
