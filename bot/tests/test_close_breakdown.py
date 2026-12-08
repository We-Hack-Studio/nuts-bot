import asyncio

import pytest

from bot.enums import OrderType
from bot.exceptions import InvalidParameter
from bot.close_breakdown import (
    CloseExtreme,
    parameter_families_conflict,
    parse_close_extreme,
    plan_close_extreme,
)
from bot.limit_entry_exit import OrderIntent
from bot.strategy import Strategy

GRID = {
    "openPosPercent": 0.01,
    "longAdditionDistance": 0.1,
    "shortAdditionDistance": 0.1,
    "maxLeverage": 3,
    "allowLong": True,
    "allowShort": True,
    "candlePeriod": "1m",
}

SHORT = CloseExtreme(
    lookback=2, exit_lookback=2, amount=1.0, side=-1, stop_pct=None
)
LONG = CloseExtreme(lookback=2, exit_lookback=2, amount=1.0, side=1, stop_pct=None)


def _raw(**overrides):
    raw = {
        "lookback": 20,
        "exit_lookback": 10,
        "amount": 0.05,
        "trade_side": "short",
    }
    raw.update(overrides)
    return raw


def test_grid_and_limit_parameters_are_not_this_strategy():
    assert parse_close_extreme(GRID) is None
    assert parse_close_extreme(
        {"entry_price": 102, "exit_price": 110, "direction": 1, "amount": 0.2}
    ) is None
    assert parameter_families_conflict(GRID) is False


def test_short_keys_parse_and_missing_side_stays_long():
    assert parse_close_extreme(_raw()) == CloseExtreme(20, 10, 0.05, -1, None)
    assert parse_close_extreme(_raw(trade_side=["short", "做空"])) == CloseExtreme(
        20, 10, 0.05, -1, None
    )
    for side in (None, "", "long", ["long", "做多"]):
        parsed = parse_close_extreme(_raw(trade_side=side))
        assert parsed is not None
        assert parsed.side == 1
    omitted = dict(_raw())
    omitted.pop("trade_side")
    assert parse_close_extreme(omitted).side == 1


@pytest.mark.parametrize("trade_side", ["up", "SHORT", 1, -1, True, ["short"]])
def test_bad_trade_side_raises(trade_side):
    with pytest.raises(InvalidParameter):
        parse_close_extreme(_raw(trade_side=trade_side))


@pytest.mark.parametrize(
    "overrides",
    [
        {"lookback": 0},
        {"lookback": -1},
        {"lookback": 1.5},
        {"lookback": True},
        {"lookback": "nope"},
        {"exit_lookback": 0},
        {"lookback": "1.5"},
        {"amount": 0},
        {"amount": -0.1},
        {"amount": True},
        {"stop_pct": 0},
        {"stop_pct": -1},
        {"stop_pct": True},
        {"stop_pct": "nope"},
    ],
)
def test_bad_numbers_raise(overrides):
    with pytest.raises(InvalidParameter):
        parse_close_extreme(_raw(**overrides))


def test_omitted_stop_is_absent():
    assert parse_close_extreme(_raw()).stop_pct is None
    assert parse_close_extreme(_raw(stop_pct=None)).stop_pct is None
    assert parse_close_extreme(_raw(stop_pct="")).stop_pct is None
    assert parse_close_extreme(_raw(stop_pct=10)).stop_pct == 10
    assert parse_close_extreme(_raw(stop_pct=0.123456789)).stop_pct == 0.12345679


def test_numeric_strings_parse():
    parsed = parse_close_extreme(
        _raw(lookback="20", exit_lookback="10", amount="0.05")
    )
    assert parsed == CloseExtreme(20, 10, 0.05, -1, None)


def test_mixed_families_conflict_and_do_not_parse():
    mixed = _raw(entry_price=100)
    assert parameter_families_conflict(mixed) is True
    assert parse_close_extreme(mixed) is None


def test_current_bar_is_outside_the_entry_window():
    intent = plan_close_extreme(SHORT, [5, 4, 3], 0, 0, 0)
    assert intent == OrderIntent(side=-1, price=3, qty=1.0, role="entry")


def test_equal_low_does_not_enter():
    assert plan_close_extreme(SHORT, [5, 4, 4], 0, 0, 0) is None


def test_equal_high_does_not_exit_and_a_new_high_covers():
    held = plan_close_extreme(
        CloseExtreme(1, 1, 1.0, -1, None), [10, 9, 9], -1, 0.4, 9
    )
    assert held is None
    cover = plan_close_extreme(
        CloseExtreme(1, 1, 1.0, -1, None), [10, 9, 10], -1, 0.4, 9
    )
    assert cover == OrderIntent(side=1, price=10, qty=0.4, role="exit")


def test_stop_covers_at_the_triggering_close():
    spec = CloseExtreme(1, 50, 1.0, -1, 10.0)
    at_stop = plan_close_extreme(spec, [110, 100, 110], -1, 1, 100)
    assert at_stop == OrderIntent(side=1, price=110, qty=1, role="exit")
    beyond = plan_close_extreme(spec, [110, 100, 115], -1, 1, 100)
    assert beyond == OrderIntent(side=1, price=115, qty=1, role="exit")


def test_missing_stop_leaves_the_short_open():
    spec = CloseExtreme(1, 50, 1.0, -1, None)
    assert plan_close_extreme(spec, [110, 100, 110], -1, 1, 100) is None


def test_zero_entry_does_not_stop():
    spec = CloseExtreme(1, 50, 1.0, -1, 10.0)
    assert plan_close_extreme(spec, [110, 100, 110], -1, 1, 0) is None


def test_opposite_position_is_not_traded():
    assert plan_close_extreme(SHORT, [5, 4, 3], 1, 1, 5) is None


def test_long_breakout_enters_above_the_prior_max():
    intent = plan_close_extreme(LONG, [1, 2, 3], 0, 0, 0)
    assert intent == OrderIntent(side=1, price=3, qty=1.0, role="entry")


def test_short_series_does_not_signal():
    assert plan_close_extreme(SHORT, [3], 0, 0, 0) is None


class _Book:
    def __init__(self, closes, position):
        self.closes = list(closes)
        self.position = position
        self.orders = []
        self.placed = []
        self.cancels = 0
        self.periods = []

    async def fetch_total_balance(self, currency):
        return 1000.0

    async def fetch_position(self, pair):
        return dict(self.position)

    async def fetch_candles(self, pair, period):
        self.periods.append(period)
        return [
            [index, close + 3, close + 2, close + 1, close, 1.0]
            for index, close in enumerate(self.closes)
        ]

    async def fetch_current_orders(self, pair):
        return [dict(order) for order in self.orders]

    async def cancel_current_orders(self, pair):
        self.cancels += 1
        self.orders.clear()

    async def place_order(self, *, pair, order_type, side, qty, price=None, extras=None):
        order = {
            "pair": pair,
            "order_type": order_type,
            "side": side,
            "qty": qty,
            "price": price,
        }
        self.orders.append(order)
        self.placed.append(dict(order))

    async def place_orders_batch(self, orders):
        for order in orders:
            await self.place_order(**order)


def _drain(strategy):
    messages = []
    while not strategy.log_queue.empty():
        messages.append(strategy.log_queue.get_nowait())
    return messages


def _strategy(exchange, parameters):
    strategy = Strategy(exchange)
    strategy.set_trading_context(
        {
            "pair": "ETHUSDT",
            "target_currency": "USDT",
            "market_type": "linear_perpetual",
            "price_precision": 2,
            "price_tick": 0.01,
            "qty_precision": 3,
        }
    )
    strategy.parameters = parameters
    return strategy


FLAT = {
    "qty": 0.0,
    "side": 0,
    "liq_price": 0.0,
    "avg_price": 0.0,
    "unrealized_pnl": 0.0,
}


def test_trade_once_places_short_entry_then_leaves_the_resting_order():
    closes = [100.0] * 20 + [99.0]
    book = _Book(closes, FLAT)
    strategy = _strategy(book, _raw(amount=0.05))
    assert "maxLeverage" not in strategy.parameters

    async def run():
        await strategy.trade_once()
        first = _drain(strategy)
        await strategy.trade_once()
        second = _drain(strategy)
        return first, second

    first, second = asyncio.run(run())
    assert book.placed == [
        {
            "pair": "ETHUSDT",
            "order_type": OrderType.limit,
            "side": -1,
            "qty": 0.05,
            "price": 99.0,
        }
    ]
    assert book.cancels == 0
    assert book.periods == ["4h", "4h"]
    assert first == ["收盘跌破策略挂入场单"]
    assert second == ["收盘策略本轮无需改单"]


def test_trade_once_long_breakout_does_not_fall_through_to_the_grid():
    book = _Book([100.0] * 20 + [101.0], FLAT)
    raw = _raw(amount=0.2)
    raw.pop("trade_side")
    strategy = _strategy(book, raw)

    async def run():
        await strategy.trade_once()
        return _drain(strategy)

    assert asyncio.run(run()) == ["收盘突破策略挂入场单"]
    assert book.placed == [
        {
            "pair": "ETHUSDT",
            "order_type": OrderType.limit,
            "side": 1,
            "qty": 0.2,
            "price": 101.0,
        }
    ]
    assert book.cancels == 0


def test_trade_once_mixed_parameters_place_nothing():
    book = _Book([100.0] * 20 + [99.0], FLAT)
    book.orders.append({"side": 1, "price": 1, "qty": 1})
    strategy = _strategy(book, _raw(entry_price=100, direction=1))

    async def run():
        await strategy.trade_once()
        return _drain(strategy)

    assert asyncio.run(run()) == ["策略参数混有指定价格和收盘字段，本轮不交易"]
    assert book.placed == []
    assert book.cancels == 0
    assert book.periods == []
