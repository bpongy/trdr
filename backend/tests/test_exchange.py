import pytest

from trdr.config import Settings
from trdr.exchange import KrakenLive, KrakenPaper


class FakeCcxt:
    def fetch_ticker(self, symbol):
        return {"bid": 1999.0, "ask": 2001.0, "last": 2000.0}


@pytest.fixture
def exchange():
    instance = KrakenPaper(Settings(_env_file=None, fee_pct=0.004, maker_fee_pct=0.0025))
    instance._client = FakeCcxt()
    return instance


def test_client_has_no_keys():
    client = KrakenPaper(Settings(_env_file=None, fee_pct=0.004, maker_fee_pct=0.0025))._client
    assert not client.apiKey and not client.secret


def test_limit_buy_waits_for_ask(exchange):
    assert exchange.limit_buy("ETH/USDT", 20.0, 2000.0) is None


def test_limit_buy_at_limit_net_of_maker_fees(exchange):
    fill = exchange.limit_buy("ETH/USDT", 20.0, 2002.0)
    assert (fill.price, fill.cost) == (2002.0, 20.0)
    assert fill.quantity == pytest.approx(20.0 * 0.9975 / 2002.0)


def test_sell_at_bid_net_of_fees(exchange):
    fill = exchange.market_sell("ETH/USDT", 0.01)
    assert (fill.price, fill.quantity) == (1999.0, 0.01)
    assert fill.cost == pytest.approx(0.01 * 1999.0 * 0.996)


class FakeLiveCcxt(FakeCcxt):
    """Kraken avec un ordre IOC : exécuté en entier si le prix le permet, sinon annulé."""

    def __init__(self):
        self.orders = []

    def amount_to_precision(self, symbol, amount):
        return f"{amount:.8f}"

    def price_to_precision(self, symbol, price):
        return f"{price:.1f}"

    def create_order(self, symbol, type, side, amount, price=None, params=None):
        self.orders.append((type, side, amount, price, params))
        return {"id": str(len(self.orders))}

    def fetch_order(self, order_id, symbol=None):
        type, side, amount, price, _ = self.orders[int(order_id) - 1]
        ticker = self.fetch_ticker(symbol)
        executed = ticker["bid"] if side == "sell" else min(price, ticker["ask"])
        if side == "buy" and price < ticker["ask"]:
            return {"status": "canceled", "filled": 0.0, "average": None, "cost": 0.0, "fee": None}
        return {"status": "closed", "filled": amount, "average": executed, "cost": amount * executed, "fee": {"cost": amount * executed * 0.004, "currency": "USDT"}}


@pytest.fixture
def live():
    instance = KrakenLive(api_key="k", api_secret="s")
    instance._client = FakeLiveCcxt()
    return instance


def test_live_needs_keys():
    with pytest.raises(ValueError):
        KrakenLive(api_key="", api_secret="")


def test_live_limit_buy_is_immediate_or_cancel(live):
    assert live.limit_buy("ETH/USDT", 20.0, 2000.0) is None
    assert live._client.orders[-1] == ("limit", "buy", 0.01, 2000.0, {"timeInForce": "IOC"})

    fill = live.limit_buy("ETH/USDT", 20.0, 2002.0)
    assert fill.price == 2001.0  # exécuté au prix vendeur, sous la limite
    assert fill.quantity == pytest.approx(20.0 / 2002.0)
    assert fill.cost == pytest.approx(fill.quantity * 2001.0 * 1.004)  # frais ajoutés au coût


def test_live_market_sell_net_of_fees(live):
    fill = live.market_sell("ETH/USDT", 0.01)
    assert live._client.orders[-1][:3] == ("market", "sell", 0.01)
    assert (fill.price, fill.quantity) == (1999.0, 0.01)
    assert fill.cost == pytest.approx(0.01 * 1999.0 * 0.996)
