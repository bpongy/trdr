from datetime import timedelta

import pytest
from sqlalchemy import select

from trdr import bot as bot_module
from trdr.bot import LAST_CANDLE_KEY, Bot
from trdr.models import Account, Mode, Position, PositionStatus, Signal, SignalStatus, get_setting, mode_key, set_setting
from trdr.strategy import Proposal

from .conftest import LAST_CLOSED, NOW, FakeExchange, RecordingNotifier, make_candles

TF = timedelta(hours=4)


@pytest.fixture
def exchange():
    return FakeExchange()


@pytest.fixture
def notifier():
    return RecordingNotifier()


@pytest.fixture
def bot(settings, exchange, notifier, session_factory):
    return Bot(settings, {Account.TEST: exchange}, notifier, session_factory)


@pytest.fixture
def buy_signal(monkeypatch):
    """Force la stratégie à proposer un achat sur la dernière bougie reçue."""
    seen = []

    def fake_evaluate(df, params):
        seen.append(df)
        return Proposal(df["time"].iloc[-1].to_pydatetime(), 100.0, 95.0, 110.0, 41.0, 105.0, 98.0)

    monkeypatch.setattr(bot_module, "evaluate", fake_evaluate)
    return seen


def one(session_factory, model):
    with session_factory() as session:
        return session.scalars(select(model)).one()


def set_mode(session_factory, mode, account=Account.TEST):
    with session_factory() as session:
        set_setting(session, mode_key(account), mode)
        session.commit()


def approve(session_factory):
    with session_factory() as session:
        session.scalars(select(Signal)).one().status = SignalStatus.APPROVED
        session.commit()


def test_manual_mode_waits_for_validation(bot, exchange, notifier, session_factory, buy_signal):
    bot.tick(NOW)
    sig = one(session_factory, Signal)
    assert sig.status == SignalStatus.PENDING
    assert sig.candle_time == LAST_CLOSED
    assert exchange.buys == []
    assert "à valider" in notifier.messages[0]

    bot.tick(NOW + timedelta(minutes=1))  # même bougie : ni nouveau signal ni nouvel appel
    assert exchange.candle_calls == 1
    assert exchange.buys == []

    approve(session_factory)
    bot.tick(NOW + timedelta(minutes=2))
    assert exchange.buys == [20.0]
    position = one(session_factory, Position)
    assert one(session_factory, Signal).status == SignalStatus.EXECUTED
    assert position.entry_price == pytest.approx(99.5)  # ordre limite 0,5 % sous la clôture de 100
    assert position.stop_loss == pytest.approx(99.5 * 0.96)  # niveaux calculés sur le prix d'exécution
    assert position.take_profit == pytest.approx(99.5 * 1.30)


def test_limit_order_waits_then_expires(bot, exchange, notifier, session_factory, buy_signal, monkeypatch):
    set_mode(session_factory, Mode.AUTO)
    exchange.price = 101.0  # au-dessus de la limite de 99,5
    bot.tick(NOW)
    bot.tick(NOW + timedelta(minutes=1))
    assert exchange.buys == []
    assert one(session_factory, Signal).status == SignalStatus.APPROVED

    monkeypatch.setattr(bot_module, "evaluate", lambda df, params: None)
    exchange.candles = make_candles(end=LAST_CLOSED + TF * 3)
    bot.tick(NOW + timedelta(hours=12, minutes=1))
    sig = one(session_factory, Signal)
    assert sig.status == SignalStatus.EXPIRED
    assert sig.note == "ordre limite non exécuté"
    assert "expiré" in notifier.messages[-1]
    assert exchange.buys == []


def test_auto_mode_buys_in_same_tick(bot, exchange, session_factory, buy_signal):
    set_mode(session_factory, Mode.AUTO)
    bot.tick(NOW)
    assert exchange.buys == [20.0]
    assert one(session_factory, Position).status == PositionStatus.OPEN


def test_in_progress_candle_is_ignored(bot, exchange, buy_signal):
    exchange.candles = make_candles(end=LAST_CLOSED + TF)  # contient la bougie de 12:00, pas encore clôturée
    bot.tick(NOW)
    assert buy_signal[0]["time"].iloc[-1] == LAST_CLOSED


def test_waits_for_candle_to_be_published(bot, exchange, session_factory, buy_signal):
    exchange.candles = make_candles(end=LAST_CLOSED - TF)
    bot.tick(NOW)
    assert buy_signal == []
    with session_factory() as session:
        assert get_setting(session, LAST_CANDLE_KEY) is None


@pytest.mark.parametrize(
    ("price", "elapsed", "reason"),
    [
        (95.0, timedelta(hours=1), "stop_loss"),
        (130.0, timedelta(hours=1), "take_profit"),
        (100.0, timedelta(days=7, minutes=1), "time_stop"),
    ],
)
def test_exits(bot, exchange, notifier, session_factory, buy_signal, monkeypatch, price, elapsed, reason):
    set_mode(session_factory, Mode.AUTO)
    bot.tick(NOW)
    monkeypatch.setattr(bot_module, "evaluate", lambda df, params: None)

    exchange.price = 100.5
    bot.tick(NOW + timedelta(minutes=1))
    assert exchange.sells == []

    quantity = 20.0 / 99.5
    exchange.price = price
    bot.tick(NOW + elapsed)
    position = one(session_factory, Position)
    assert position.status == PositionStatus.CLOSED
    assert position.exit_reason == reason
    assert position.pnl == pytest.approx(quantity * price - 20.0)
    assert exchange.sells == [pytest.approx(quantity)]
    assert "clôturée" in notifier.messages[-1]


def test_manual_close_request(bot, exchange, session_factory, buy_signal):
    set_mode(session_factory, Mode.AUTO)
    bot.tick(NOW)
    with session_factory() as session:
        session.scalars(select(Position)).one().close_requested = True
        session.commit()
    bot.tick(NOW + timedelta(minutes=1))
    assert one(session_factory, Position).exit_reason == "manual"


def test_position_limit_blocks_new_signals(bot, exchange, session_factory, buy_signal):
    set_mode(session_factory, Mode.AUTO)
    bot.tick(NOW)
    exchange.candles = make_candles(end=LAST_CLOSED + TF)
    bot.tick(NOW + TF)
    with session_factory() as session:
        assert len(session.scalars(select(Signal)).all()) == 1
    assert exchange.buys == [20.0]


def test_pending_signal_expires(bot, exchange, session_factory, buy_signal, monkeypatch):
    bot.tick(NOW)
    monkeypatch.setattr(bot_module, "evaluate", lambda df, params: None)
    exchange.candles = make_candles(end=LAST_CLOSED + TF * 3)
    bot.tick(NOW + timedelta(hours=12, minutes=1))
    assert one(session_factory, Signal).status == SignalStatus.EXPIRED
    assert exchange.buys == []


def test_failed_buy_is_not_retried(bot, exchange, notifier, session_factory, buy_signal):
    set_mode(session_factory, Mode.AUTO)
    exchange.fail_buy = True
    bot.tick(NOW)
    exchange.fail_buy = False
    bot.tick(NOW + timedelta(minutes=1))
    sig = one(session_factory, Signal)
    assert sig.status == SignalStatus.FAILED
    assert "solde insuffisant" in sig.note
    assert exchange.buys == []


def test_failed_sell_is_retried(bot, exchange, notifier, session_factory, buy_signal):
    set_mode(session_factory, Mode.AUTO)
    bot.tick(NOW)
    exchange.price, exchange.fail_sell = 90.0, True
    bot.tick(NOW + timedelta(minutes=1))
    bot.tick(NOW + timedelta(minutes=2))
    assert one(session_factory, Position).status == PositionStatus.OPEN
    assert sum("en échec" in m for m in notifier.messages) == 1  # une seule alerte

    exchange.fail_sell = False
    bot.tick(NOW + timedelta(minutes=3))
    assert one(session_factory, Position).status == PositionStatus.CLOSED


def test_candle_outage_does_not_stop_position_monitoring(bot, exchange, session_factory, buy_signal):
    set_mode(session_factory, Mode.AUTO)
    bot.tick(NOW)
    exchange.fail_candles = True
    exchange.price = 90.0
    bot.tick(NOW + TF)
    assert one(session_factory, Position).exit_reason == "stop_loss"


def test_startup_reports_interrupted_buy(bot, notifier, session_factory, buy_signal):
    bot.tick(NOW)
    with session_factory() as session:
        session.scalars(select(Signal)).one().status = SignalStatus.EXECUTING
        session.commit()
    bot.startup_check()
    assert "interrompu" in notifier.messages[-1]


def test_each_account_gets_its_own_signal(settings, exchange, notifier, session_factory, buy_signal):
    real = FakeExchange()
    bot = Bot(settings, {Account.TEST: exchange, Account.REAL: real}, notifier, session_factory)
    set_mode(session_factory, Mode.AUTO, Account.REAL)
    bot.tick(NOW)
    with session_factory() as session:
        signals = {s.account: s.status for s in session.scalars(select(Signal))}
        positions = [p.account for p in session.scalars(select(Position))]
    assert signals == {Account.TEST: SignalStatus.PENDING, Account.REAL: SignalStatus.EXECUTED}
    assert positions == [Account.REAL]
    assert exchange.buys == [] and real.buys == [20.0]
    assert exchange.candle_calls == 1  # bougies chargées une fois pour les deux comptes
    assert notifier.messages[0].startswith("[Test]") and notifier.messages[1].startswith("[Réel]")


def test_disabled_account_cannot_trade(bot, exchange, notifier, session_factory, buy_signal):
    """Compte réel désactivé après coup : son signal échoue, sa position ne peut pas être vendue."""
    with session_factory() as session:
        session.add(Signal(account=Account.REAL, status=SignalStatus.APPROVED, created_at=NOW, symbol="ETH/USDT", timeframe="4h",
                           candle_time=LAST_CLOSED, price=100.0, stop_loss=95.0, take_profit=110.0, rsi=41.0, sma_fast=105.0, sma_slow=98.0))
        session.add(Position(account=Account.REAL, symbol="ETH/USDT", opened_at=NOW, entry_price=100.0, quantity=0.2, cost=20.0,
                             stop_loss=95.0, take_profit=110.0, close_requested=True))
        session.commit()
    bot.tick(NOW)
    with session_factory() as session:
        sig = session.scalars(select(Signal).where(Signal.account == Account.REAL)).one()
        assert (sig.status, sig.note) == (SignalStatus.FAILED, "compte désactivé")
        assert session.scalars(select(Position)).one().status == PositionStatus.OPEN
    assert exchange.buys == [] and exchange.sells == []
    assert "[Réel] Vente ETH/USDT en échec" in notifier.messages[-1]
