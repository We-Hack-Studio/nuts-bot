#!/usr/bin/env python3
"""Start the real nuts-bot ``main.py`` loop with the exchange factory swapped.

Verification scaffolding. The only production exchange is Binance via ccxt.
This process replaces that factory entry with ``MockExchange`` before
``main.py`` runs so prepare/trade never dials an exchange. The nuts API
client, strategy, and ``main.py`` loop are the ones in this checkout.
Do not point this run at ``127.0.0.1:7890`` or a real exchange.
"""

import os
import runpy
import sys

if os.environ.get("NUTS_BOT_VERIFY_MOCK") != "1":
    sys.stderr.write("refusing to start: NUTS_BOT_VERIFY_MOCK=1 is required\n")
    sys.exit(2)

repo = os.environ["NUTS_BOT_REPO"]
scripts = os.environ["NUTS_BOT_VERIFY_SCRIPTS"]
sys.path.insert(0, repo)
sys.path.insert(0, scripts)

import bot.exchanges as exchanges
from mock_exchange import MockExchange

exchanges.EXCHANGE_TABLE["binance"] = MockExchange
os.chdir(repo)
sys.argv = ["main.py", "--config-file", os.environ["NUTS_BOT_VERIFY_CONFIG"]]
runpy.run_path(os.path.join(repo, "main.py"), run_name="__main__")
