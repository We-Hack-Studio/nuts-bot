import asyncio

import pytest

from bot.enums import OrderType
from bot.exceptions import InvalidParameter
from bot.limit_entry_exit import (
    LimitEntryExit,
    OrderIntent,
    parse_limit_entry_exit,
    plan_limit_entry_exit,
    reconcile_resting_order,
)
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

LONG = LimitEntryExit(entry_price=100, exit_price=110, direction=1, amount=0.2)
SHORT = LimitEntryExit(entry_price=100, exit_price=90, direction=-1, amount=0.2)


def _spec(**overrides):
    raw = {
        "entry_price": 102,
        "exit_price": 110,
        "direction": 1,
        "amount": 0.2,
    }
    raw.update(overrides)
    return raw


def test_grid_parameters_parse_to_none():
    assert parse_limit_entry_exit(GRID) is None
    assert parse_limit_entry_exit({"entry_price": 1, "exit_price": 2, "direction": 1}) is None


def test_four_keys_parse():
    assert parse_limit_entry_exit(_spec()) == LimitEntryExit(102, 110, 1, 0.2)
    assert parse_limit_entry_exit(_spec(direction=[1, "做多"])) == LimitEntryExit(
        102, 110, 1, 0.2
    )
    assert parse_limit_entry_exit(
        _spec(direction=-1.0, amount="0.2", entry_price="102")
    ) == LimitEntryExit(102, 110, -1, 0.2)


@pytest.mark.parametrize("direction", [0, 2, 1.5, "做多", None, True, [1], [2, "做多"]])
def test_bad_direction_raises(direction):
    with pytest.raises(InvalidParameter):
        parse_limit_entry_exit(_spec(direction=direction))


@pytest.mark.parametrize(
    "overrides",
    [
        {"entry_price": 0},
        {"entry_price": -1},
        {"exit_price": "0"},
        {"amount": -0.1},
        {"amount": None},
        {"entry_price": "nope"},
    ],
)
def test_bad_number_raises(overrides):
    with pytest.raises(InvalidParameter):
        parse_limit_entry_exit(_spec(**overrides))


@pytest.mark.parametrize(
    "spec, close, side, qty, expected",
    [
        (LONG, 100, 0, 0, OrderIntent(1, 100, 0.2, "entry")),
        (LONG, 99, 1, 0, OrderIntent(1, 100, 0.2, "entry")),
        (SHORT, 100, 0, 0, OrderIntent(-1, 100, 0.2, "entry")),
        (SHORT, 101, 0, 0, OrderIntent(-1, 100, 0.2, "entry")),
        (LONG, 110, 1, 0.5, OrderIntent(-1, 110, 0.5, "exit")),
        (SHORT, 90, -1, 0.4, OrderIntent(1, 90, 0.4, "exit")),
        (LONG, 101, 0, 0, None),
        (LONG, 109, 1, 0.5, None),
        (SHORT, 99, 0, 0, None),
        (LONG, 110, -1, 0.5, None),
        (SHORT, 90, 1, 0.5, None),
    ],
)
def test_plan_on_latest_close(spec, close, side, qty, expected):
    assert plan_limit_entry_exit(spec, close, side, qty) == expected


def test_matching_resting_order_is_left_alone():
    intent = OrderIntent(side=1, price=102, qty=0.2, role="entry")
    resting = [{"side": 1, "price": 102.004, "qty": 0.2}]
    decision = reconcile_resting_order(intent, resting, price_precision=2)
    assert decision.cancel is False
    assert decision.place is None


def test_different_resting_order_is_replaced():
    intent = OrderIntent(side=1, price=102, qty=0.2, role="entry")
    decision = reconcile_resting_order(
        intent,
        [{"side": -1, "price": 102, "qty": 0.2}],
        price_precision=2,
    )
    assert decision.cancel is True
    assert decision.place == intent


def test_two_resting_orders_are_replaced_with_one():
    intent = OrderIntent(side=1, price=102, qty=0.2, role="entry")
    one = {"side": 1, "price": 102, "qty": 0.2}
    decision = reconcile_resting_order(intent, [one, dict(one)], price_precision=2)
    assert decision.cancel is True
    assert decision.place == intent


def test_no_intent_cancels_only_when_orders_rest():
    resting = [{"side": 1, "price": 102, "qty": 0.2}]
    cancel_only = reconcile_resting_order(None, resting, price_precision=2)
    assert cancel_only.cancel is True
    assert cancel_only.place is None
    idle = reconcile_resting_order(None, [], price_precision=2)
    assert idle.cancel is False
    assert idle.place is None


class _Book:
    def __init__(self, close, position):
        self.close = close
        self.position = position
        self.orders = []
        self.placed = []
        self.cancels = 0
        self.periods = []
        self.currencies = []

    async def fetch_total_balance(self, currency):
        self.currencies.append(currency)
        return 1000.0

    async def fetch_position(self, pair):
        return dict(self.position)

    async def fetch_candles(self, pair, period):
        self.periods.append(period)
        close = self.close
        return [[0, close, close, close, close, 0.0]]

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
        if extras is not None:
            order["extras"] = extras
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


def _limit_strategy(exchange, parameters):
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


def test_trade_once_places_entry_then_leaves_the_resting_order():
    book = _Book(
        close=102,
        position={
            "qty": 0.0,
            "side": 0,
            "liq_price": 0.0,
            "avg_price": 0.0,
            "unrealized_pnl": 0.0,
        },
    )
    strategy = _limit_strategy(
        book,
        {
            "entry_price": 102,
            "exit_price": 110,
            "direction": 1,
            "amount": 0.2,
        },
    )
    assert "maxLeverage" not in strategy.parameters

    async def run():
        await strategy.trade_once()
        first_logs = _drain(strategy)
        await strategy.trade_once()
        second_logs = _drain(strategy)
        return first_logs, second_logs

    first_logs, second_logs = asyncio.run(run())
    expected = {
        "pair": "ETHUSDT",
        "order_type": OrderType.limit,
        "side": 1,
        "qty": 0.2,
        "price": 102.0,
    }
    assert book.placed == [expected]
    assert book.cancels == 0
    assert book.periods == ["1m", "1m"]
    assert book.currencies == ["USDT", "USDT"]
    assert strategy.balance == 1000.0
    assert first_logs == ["指定价格策略挂入场单"]
    assert second_logs == ["指定价格策略本轮无需改单"]


def test_trade_once_places_exit_for_the_held_qty():
    book = _Book(
        close=110,
        position={
            "qty": 0.5,
            "side": 1,
            "liq_price": 0.0,
            "avg_price": 100.0,
            "unrealized_pnl": 1.0,
        },
    )
    strategy = _limit_strategy(
        book,
        {
            "entry_price": 100,
            "exit_price": 110,
            "direction": 1,
            "amount": 0.2,
        },
    )

    async def run():
        await strategy.trade_once()
        return _drain(strategy)

    assert asyncio.run(run()) == ["指定价格策略挂出场单"]
    assert book.placed == [
        {
            "pair": "ETHUSDT",
            "order_type": OrderType.limit,
            "side": -1,
            "qty": 0.5,
            "price": 110.0,
        }
    ]
    assert book.cancels == 0
