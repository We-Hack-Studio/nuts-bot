import asyncio
import logging
import os
from collections import namedtuple
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Optional

import ccxt.async_support as ccxt

from bot.enums import OrderType
from bot.exceptions import ExchangeException, ImproperConfig

OrderBookTicker = namedtuple("OrderBookTicker", ["ask0", "bid0"])

logger = logging.getLogger(__name__)

# Binance Demo Trading (https://demo-fapi.binance.com) is the current futures
# test environment. ccxt set_sandbox_mode still targets the legacy
# testnet.binancefuture.com host, and those keys are not interchangeable.
NETWORK_DEMO = "demo"
NETWORK_SANDBOX = "sandbox"


def resolve_test_net_mode(
    config: Optional[Mapping[str, Any]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    """Choose demo trading or the legacy sandbox when a robot is non-production.

    ``testNetMode`` in the runtime config wins over ``NUTS_BOT_TEST_NET_MODE``.
    When neither is set, demo trading is the default because that is the
    current Binance futures test host.
    """
    if config is None:
        config = {}
    if environ is None:
        environ = os.environ
    raw = config.get("testNetMode")
    if raw is None or str(raw).strip() == "":
        raw = environ.get("NUTS_BOT_TEST_NET_MODE", "")
    text = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in {"", NETWORK_DEMO, "demo_trading"}:
        return NETWORK_DEMO
    if text in {NETWORK_SANDBOX, "testnet", "test_net"}:
        return NETWORK_SANDBOX
    raise ImproperConfig(
        "Unknown testNetMode {!r}. Use 'demo' (Binance Demo Trading) "
        "or 'sandbox' (legacy testnet).".format(raw)
    )


def apply_exchange_network(exchange, test_net: bool, config=None, environ=None):
    """Apply a non-production network only when the robot asked for one.

    A production robot (``test_net`` false) is left on the live endpoints even
    if a demo/sandbox mode is present in the environment. That keeps the
    official mock verification path, whose stand-in robot is not on test net,
    from calling ``use_test_net`` or ``enable_demo_trading``.
    """
    if not test_net:
        return None
    mode = resolve_test_net_mode(config, environ)
    exchange.use_test_environment(mode)
    return mode


def select_market(entry, default_type: Optional[str]):
    """Pick one ccxt market when ``markets_by_id`` stores a list.

    Current ccxt groups every market that shares an id, and spot is inserted
    first. A linear perpetual such as ETHUSDT must not resolve to the spot
    symbol.
    """
    if not isinstance(entry, list):
        return entry
    if len(entry) == 0:
        raise ExchangeException("No ccxt market for this pair")

    def first(predicate):
        for market in entry:
            if predicate(market):
                return market
        return None

    chosen = None
    if default_type in {"future", "swap"}:
        chosen = first(lambda market: market.get("swap") and not market.get("inverse"))
        if chosen is None:
            chosen = first(
                lambda market: market.get("linear")
                and (market.get("future") or market.get("swap"))
                and not market.get("spot")
            )
    elif default_type == "delivery":
        chosen = first(
            lambda market: market.get("inverse")
            and (market.get("swap") or market.get("future"))
        )
    elif default_type == "spot":
        chosen = first(lambda market: market.get("spot") and not market.get("contract"))
        if chosen is None:
            chosen = first(lambda market: market.get("spot"))
    elif default_type == "margin":
        chosen = first(lambda market: market.get("margin"))
    return chosen or entry[0]


def precision_to_decimal_places(value, precision_mode: Optional[int]) -> int:
    """Return decimal places for ``round(price, precision)``.

    Newer ccxt reports Binance precision as a tick size (``precisionMode``
    ``TICK_SIZE``), for example ``0.01``. Older builds report an integer
    number of decimal places. Strategy code needs the integer form.
    """
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if precision_mode == ccxt.TICK_SIZE or _looks_like_tick_size(value, precision_mode):
        return _tick_size_to_decimal_places(value)
    if isinstance(value, int):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if number.is_integer():
        return int(number)
    return _tick_size_to_decimal_places(number)


def price_tick_from_precision(value, precision_mode: Optional[int]):
    if _precision_value_is_tick(value, precision_mode):
        return float(value)
    return 10 ** (-precision_to_decimal_places(value, precision_mode))


def _looks_like_tick_size(value, precision_mode: Optional[int]) -> bool:
    if precision_mode == ccxt.TICK_SIZE:
        return True
    if precision_mode is not None:
        return False
    return _precision_value_is_tick(value, precision_mode)


def _precision_value_is_tick(value, precision_mode: Optional[int]) -> bool:
    if precision_mode == ccxt.TICK_SIZE:
        return True
    if precision_mode is not None or isinstance(value, bool) or isinstance(value, int):
        return False
    try:
        return not float(value).is_integer()
    except (TypeError, ValueError):
        return False


def _tick_size_to_decimal_places(value) -> int:
    try:
        number = Decimal(str(value))
    except Exception:
        return 0
    if not number.is_finite() or number <= 0:
        return 0
    exponent = number.normalize().as_tuple().exponent
    if isinstance(exponent, int) and exponent < 0:
        return -exponent
    return 0


class Exchange:
    code: str = ""
    name: str = ""
    ccxt_exchange_class: Optional[ccxt.Exchange] = ccxt.Exchange
    trigger_order_type_table: Dict[str, str] = {}

    def __init__(self):
        self._ccxt_exchange = self.ccxt_exchange_class(
            {
                "enableRateLimit": True,
                "verbose": False,
                "options": {"adjustForTimeDifference": True},
            }
        )
        self.apply_proxy_environment()

        # Public market data
    async def fetch_last_price(self, pair: str) -> float:
        ccxt_symbol = self._pair_to_ccxt_symbol(pair)
        try:
            ticker = await self._ccxt_exchange.fetch_ticker(ccxt_symbol)
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to fetch last price")
        return ticker["last"]

    async def fetch_order_book_ticker(self, pair: str) -> OrderBookTicker:
        ccxt_symbol = self._pair_to_ccxt_symbol(pair)
        try:
            order_book = await self._ccxt_exchange.fetch_order_book(ccxt_symbol)
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to fetch order book ticker")

        return OrderBookTicker(
            ask0=order_book["asks"][0][0],
            bid0=order_book["bids"][0][0],
        )

    async def fetch_candles(self, pair: str, period: str):
        ccxt_symbol = self._pair_to_ccxt_symbol(pair)
        try:
            result = await self._ccxt_exchange.fetch_ohlcv(
                ccxt_symbol, timeframe=period, limit=201
            )
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to fetch candles")

        return result

    async def fetch_total_balance(self, currency: str) -> float:
        try:
            balance = await self._ccxt_exchange.fetch_total_balance()
            print('balance', balance)
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to fetch total balance")

        return balance.get(currency, 0)

    async def cancel_current_orders(self, pair: str):
        ccxt_cancel_all_orders_method = getattr(
            self._ccxt_exchange, "cancel_all_orders", None
        )

        if ccxt_cancel_all_orders_method is None:
            raise ExchangeException(
                "{} does not support batch cancel.".format(self.name)
            )

        ccxt_symbol = self._pair_to_ccxt_symbol(pair)
        try:
            await ccxt_cancel_all_orders_method(ccxt_symbol)
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to cancel current orders")

    def auth(self, credential_key: Dict[str, str]) -> None:
        api_key = credential_key.get("api_key", "")
        secret = credential_key.get("secret", "")
        passphrase = credential_key.get("passphrase", "")
        self._ccxt_exchange.apiKey = api_key
        self._ccxt_exchange.secret = secret
        if passphrase:
            self._ccxt_exchange.password = passphrase

    def configure_http_proxy(self, proxy: Optional[str], trust_env: bool) -> None:
        cleaned = None if proxy is None else (str(proxy).strip() or None)
        self._ccxt_exchange.aiohttp_proxy = cleaned
        self._ccxt_exchange.aiohttp_trust_env = trust_env

    def apply_proxy_environment(self, environ: Optional[Mapping[str, str]] = None) -> None:
        """Proxy is optional. Nothing here requires ``127.0.0.1:7890``.

        ``NUTS_BOT_HTTP_PROXY`` sets the proxy for this process. An empty
        value forces a direct connection and ignores ``HTTP_PROXY`` /
        ``HTTPS_PROXY``. When the variable is unset, ccxt may still honor
        those standard variables via aiohttp's trust-env.
        """
        if environ is None:
            environ = os.environ
        if "NUTS_BOT_HTTP_PROXY" in environ:
            self.configure_http_proxy(environ.get("NUTS_BOT_HTTP_PROXY", ""), trust_env=False)
            return
        self.configure_http_proxy(None, trust_env=True)

    def use_test_net(self) -> None:
        """Legacy exchange sandbox. Not Binance Demo Trading.

        Call positionally: ccxt 1.x named the flag ``enabled`` and current
        ccxt names it ``enable``.
        """
        self._ccxt_exchange.set_sandbox_mode(True)

    def use_demo_trading(self) -> None:
        enable = getattr(self._ccxt_exchange, "enable_demo_trading", None)
        if not callable(enable):
            raise ExchangeException(
                "Installed ccxt cannot enable Binance Demo Trading "
                "(missing enable_demo_trading; need ccxt >= 4.5.6). "
                "Legacy sandbox remains available with testNetMode=sandbox."
            )
        enable(True)

    def use_test_environment(self, mode: str) -> None:
        if mode == NETWORK_DEMO:
            self.use_demo_trading()
            return
        if mode == NETWORK_SANDBOX:
            self.use_test_net()
            return
        raise ImproperConfig(
            "Unknown exchange network mode {!r}. Use 'demo' or 'sandbox'.".format(mode)
        )

    async def place_orders_batch(self, orders: List[Dict[str, Any]]):
        place_order_tasks = [self.place_order(**order) for order in orders]
        await asyncio.gather(*place_order_tasks, return_exceptions=False)

    async def place_order(
        self,
        *,
        pair: str,
        order_type: OrderType,
        side: int,
        qty,
        price=None,
        extras=None,
    ):
        logger.debug(
            "Order args {pair: %s, order_type: %s, side: %s, qty: %s, price: %s}",
            pair,
            order_type,
            side,
            qty,
            price,
        )
        if extras is None:
            extras = {}

        ccxt_symbol = self._pair_to_ccxt_symbol(pair)
        if order_type == OrderType.trigger:
            order_type = self.trigger_order_type_table[OrderType.trigger]
            price = self._ccxt_exchange.price_to_precision(ccxt_symbol, price)
            trigger_order_extras = self.get_trigger_order_extras(price)
            extras.update(trigger_order_extras)

        qty = self._ccxt_exchange.amount_to_precision(ccxt_symbol, qty)
        if price is not None:
            price = self._ccxt_exchange.price_to_precision(ccxt_symbol, price)

        try:
            await self._ccxt_exchange.create_order(
                symbol=ccxt_symbol,
                type=order_type,
                side={-1: "sell", 1: "buy"}[side],
                amount=qty,
                price=price,
                params=extras,
            )
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to place order")

    async def prepare(self):
        await self._ccxt_exchange.load_markets()

    async def close(self):
        await self._ccxt_exchange.close()

    async def fetch_position(self, pair: str) -> Dict[str, Any]:
        raise NotImplementedError()

    async def fetch_current_orders(self, pair: str) -> List[Dict[str, Any]]:
        try:
            active_order_task = self._fetch_active_orders(pair)
            trigger_order_task = self._fetch_trigger_orders(pair)
            open_orders, trigger_orders = await asyncio.gather(
                active_order_task,
                trigger_order_task,
            )
        except (ccxt.ExchangeError, ccxt.NetworkError) as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to fetch current orders")

        return open_orders + trigger_orders

    async def _fetch_active_orders(self, pair: str):
        try:
            ccxt_symbol = self._pair_to_ccxt_symbol(pair)
            open_orders = await self._ccxt_exchange.fetch_open_orders(
                symbol=ccxt_symbol
            )
        except Exception as exc:
            logger.exception(exc)
            raise ExchangeException("Failed to fetch active orders")

        return [
            self._adapt_ccxt_open_order(o, overrides={"pair": pair})
            for o in open_orders
        ]

    async def _fetch_trigger_orders(self, pair: str):
        raise NotImplementedError()

    def _pair_to_ccxt_symbol(self, pair: str) -> str:
        entry = self._ccxt_exchange.markets_by_id[pair]
        options = getattr(self._ccxt_exchange, "options", None) or {}
        default_type = options.get("defaultType") if isinstance(options, dict) else None
        return select_market(entry, default_type)["symbol"]

    def _precision_mode(self) -> Optional[int]:
        return getattr(self._ccxt_exchange, "precisionMode", None)

    def _raw_precision(self, pair: str, key: str):
        ccxt_symbol = self._pair_to_ccxt_symbol(pair)
        return self._ccxt_exchange.markets[ccxt_symbol]["precision"][key]

    def price_precision(self, pair: str) -> int:
        return precision_to_decimal_places(
            self._raw_precision(pair, "price"), self._precision_mode()
        )

    def price_ticker(self, pair: str):
        raw = self._raw_precision(pair, "price")
        return price_tick_from_precision(raw, self._precision_mode())

    def qty_precision(self, pair: str) -> int:
        return precision_to_decimal_places(
            self._raw_precision(pair, "amount"), self._precision_mode()
        )

    @staticmethod
    def _adapt_ccxt_open_order(order, overrides=None):
        if overrides is None:
            overrides = {}

        order_type_table = {
            "limit": OrderType.limit,
            "market": OrderType.market,
        }
        adapted = {
            "order_id": order["id"],
            "client_order_id": order["clientOrderId"],
            "timestamp": order["timestamp"],  # in milliseconds
            "datetime": order["datetime"],
            "price": order["price"],
            "qty": order["amount"],
            "pair": order["symbol"],
            "order_type": order_type_table[order["type"]],
            "side": {"sell": -1, "buy": 1}[order["side"]],
        }
        adapted.update(overrides)
        return adapted

    @staticmethod
    def _adapt_ccxt_trigger_order(order, overrides=None):
        raise NotImplementedError()

    @staticmethod
    def get_trigger_order_extras(trigger_price: float):
        return {}

    @staticmethod
    def get_tp_order_extras():
        return {}
