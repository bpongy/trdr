import pytest

from trdr.exchange import KrakenPaper


class FakeCcxt:
    def fetch_ticker(self, symbol):
        return {"bid": 1999.0, "ask": 2001.0, "last": 2000.0}


@pytest.fixture
def exchange():
    instance = KrakenPaper(fee_pct=0.004, maker_fee_pct=0.0025)
    instance._client = FakeCcxt()
    return instance


def test_client_has_no_keys():
    client = KrakenPaper(fee_pct=0.004, maker_fee_pct=0.0025)._client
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
