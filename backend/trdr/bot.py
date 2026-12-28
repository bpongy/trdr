"""Boucle du robot.

À chaque passage : expire les signaux trop vieux, cherche un signal sur la dernière
bougie clôturée de chaque marché, vérifie si l'ordre limite des signaux validés est atteint,
puis surveille les positions ouvertes. Publie enfin l'état de chaque marché pour l'interface,
et une fois par jour les fréquences de gain observées sur son historique.
Chaque marché (MARKETS) a ses réglages, ses signaux et ses positions ; un marché en échec ne
bloque pas les autres. La stratégie est évaluée une fois par marché ; chaque compte actif
(test, et réel s'il est configuré) reçoit son propre signal, a son propre mode et passe ses
ordres sur son propre exchange. Le robot est le seul processus qui passe les ordres : l'API ne fait
que marquer les signaux et les positions, il s'en charge au passage suivant.
"""

import json
import logging
import signal as os_signal
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .backtest import HISTORY_START, cap_wicks, fetch_history, odds
from .config import MarketSettings, Settings, get_settings
from .db import make_session_factory, utcnow
from .exchange import Exchange, KrakenLive, KrakenPaper
from .models import (
    Account,
    Mode,
    Position,
    PositionStatus,
    Signal,
    SignalStatus,
    count_active_signals,
    count_open_positions,
    get_mode,
    get_setting,
    market_key,
    odds_key,
    set_setting,
)
from .notifier import Notifier, make_notifier
from .strategy import (
    Proposal,
    StrategyParams,
    add_indicators,
    candle_state,
    entry_price,
    evaluate,
    format_price,
    last_closed_candle_open,
    levels,
    timeframe_delta,
)

log = logging.getLogger("trdr.bot")



def last_candle_key(symbol: str) -> str:
    return f"last_evaluated_candle:{symbol}"


EXIT_LABELS = {
    "stop_loss": "stop-loss atteint",
    "take_profit": "take-profit atteint",
    "time_stop": "durée maximale atteinte",
    "manual": "clôture demandée",
}


def exit_reason(position: Position, price: float, now: datetime, max_hold: timedelta) -> str | None:
    if position.close_requested:
        return "manual"
    if price <= position.stop_loss:
        return "stop_loss"
    if price >= position.take_profit:
        return "take_profit"
    if now - position.opened_at >= max_hold:
        return "time_stop"
    return None


def quote(symbol: str) -> str:
    """Devise de cotation : 'EUR/USD' -> 'USD'."""
    return symbol.partition("/")[2]


@dataclass(frozen=True)
class Market:
    """Un marché et ses réglages."""

    symbol: str
    settings: MarketSettings
    params: StrategyParams
    tf: timedelta

    @classmethod
    def of(cls, settings: Settings, symbol: str) -> "Market":
        own = settings.market(symbol)
        return cls(symbol, own, StrategyParams.from_settings(own), timeframe_delta(own.timeframe))


class Bot:
    def __init__(
        self,
        settings: Settings,
        exchanges: dict[str, Exchange],
        notifier: Notifier,
        session_factory: sessionmaker[Session],
        history: Callable[[Market], pd.DataFrame] | None = None,
    ):
        self.settings = settings
        self.exchanges = exchanges  # par compte ; le compte test est toujours présent
        self.feed = exchanges[Account.TEST]  # cours et bougies, communs aux comptes
        self.notifier = notifier
        self.session_factory = session_factory
        self.markets = {symbol: Market.of(settings, symbol) for symbol in settings.markets}
        self._sell_errors: set[int] = set()
        self.history = history  # long historique de bougies d'un marché pour les fréquences de gain, None : pas de calcul
        self._odds_due: dict[str, datetime] = {}  # par marché

    def market(self, symbol: str) -> Market:
        """Marché d'un signal ou d'une position. Retiré de MARKETS depuis, il garde les réglages communs."""
        return self.markets.get(symbol) or Market.of(self.settings, symbol)

    # --- boucle -----------------------------------------------------------------

    def notify(self, account: str, text: str) -> None:
        self.notifier.send(f"[{Account.LABELS[account]}] {text}")

    def run_forever(self, stop: threading.Event) -> None:
        self.startup_check()
        markets = ", ".join(f"{m.symbol} {m.settings.timeframe}" for m in self.markets.values())
        log.info("robot démarré : %s, comptes %s", markets, ", ".join(self.exchanges))
        while not stop.is_set():
            self.tick()
            stop.wait(self.settings.tick_seconds)
        log.info("robot arrêté")

    def startup_check(self) -> None:
        """Un signal resté en cours d'exécution = arrêt brutal pendant un achat."""
        with self.session_factory() as session:
            for sig in session.scalars(select(Signal).where(Signal.status == SignalStatus.EXECUTING)):
                text = f"Signal #{sig.id} interrompu pendant l'achat : vérifier chez Kraken si une position existe."
                log.warning(text)
                self.notify(sig.account, text)

    def tick(self, now: datetime | None = None) -> None:
        now = now or utcnow()
        markets = list(self.markets.values())
        steps: list[tuple[Callable, tuple]] = [(self._expire_signals, ())]
        steps += [(self._evaluate, (market,)) for market in markets]
        steps += [(self._execute_approved, ()), (self._manage_positions, ())]
        steps += [(step, (market,)) for market in markets for step in (self._publish_market, self._refresh_odds)]
        with self.session_factory() as session:
            for step, args in steps:
                # Une étape en échec (réseau, Kraken) ne doit bloquer ni les suivantes ni les
                # autres marchés, en particulier la surveillance des positions.
                try:
                    step(session, now, *args)
                except Exception:
                    session.rollback()
                    log.exception("étape %s%s en échec", step.__name__, "".join(f" {market.symbol}" for market in args))

    # --- étapes -----------------------------------------------------------------

    def _expire_signals(self, session: Session, now: datetime) -> None:
        waiting = (SignalStatus.PENDING, SignalStatus.APPROVED)
        for sig in session.scalars(select(Signal).where(Signal.status.in_(waiting))).all():
            if now - sig.created_at <= timedelta(hours=self.market(sig.symbol).settings.signal_ttl_hours):
                continue
            if sig.status == SignalStatus.APPROVED:
                sig.note = "ordre limite non exécuté"
                self.notify(sig.account, f"Signal #{sig.id} expiré : le cours n'a pas atteint l'ordre limite.")
            sig.status = SignalStatus.EXPIRED
            sig.decided_at = now
        session.commit()

    def _evaluate(self, session: Session, now: datetime, market: Market) -> None:
        expected = last_closed_candle_open(now, market.tf)
        key = last_candle_key(market.symbol)
        if get_setting(session, key) == expected.isoformat():
            return

        candles = self.feed.fetch_candles(market.symbol, market.settings.timeframe, market.params.warmup)
        candles = candles[candles["time"] <= expected]  # écarte la bougie en cours
        if candles.empty or candles["time"].iloc[-1] != expected:
            return  # bougie pas encore publiée : nouvel essai au prochain passage
        if len(candles) < market.params.sma_slow + 1:
            log.warning("%s : historique insuffisant, %d bougies pour une moyenne sur %d", market.symbol, len(candles), market.params.sma_slow)

        proposal = evaluate(candles, market.params)
        set_setting(session, key, expected.isoformat())
        session.commit()
        if proposal is None:
            return
        for account in self.exchanges:
            self._propose(session, account, market, proposal, now)

    def _propose(self, session: Session, account: str, market: Market, proposal: Proposal, now: datetime) -> None:
        busy = count_open_positions(session, account, market.symbol) + count_active_signals(session, account, market.symbol)
        if busy >= market.settings.max_open_positions:
            log.info("signal %s ignoré sur le compte %s : limite de positions atteinte", market.symbol, account)
            return

        auto = get_mode(session, account) == Mode.AUTO
        sig = Signal(
            account=account,
            created_at=now,
            symbol=market.symbol,
            timeframe=market.settings.timeframe,
            candle_time=proposal.candle_time,
            price=proposal.price,
            stop_loss=proposal.stop_loss,
            take_profit=proposal.take_profit,
            rsi=proposal.rsi,
            sma_fast=proposal.sma_fast,
            sma_slow=proposal.sma_slow,
            status=SignalStatus.APPROVED if auto else SignalStatus.PENDING,
            decided_at=now if auto else None,
        )
        session.add(sig)
        session.commit()
        self.notify(
            account,
            f"Signal d'achat {sig.symbol} ({sig.timeframe})\n"
            f"Clôture : {format_price(sig.price)} | Ordre limite : {format_price(entry_price(sig.price, market.params))}"
            f" (valable {market.settings.signal_ttl_hours:g} h)\n"
            f"Stop-loss : {format_price(sig.stop_loss)} | Take-profit : {format_price(sig.take_profit)}\n"
            f"RSI : {sig.rsi:.1f}\n"
            + ("Mode automatique : ordre placé." if auto else "Mode manuel : à valider dans l'interface."),
        )

    def _execute_approved(self, session: Session, now: datetime) -> None:
        approved = session.scalars(select(Signal).where(Signal.status == SignalStatus.APPROVED).order_by(Signal.id)).all()
        for sig in approved:
            exchange = self.exchanges.get(sig.account)
            if exchange is None:
                sig.status = SignalStatus.FAILED
                sig.note = "compte désactivé"
                session.commit()
                continue
            market = self.market(sig.symbol)
            if count_open_positions(session, sig.account, sig.symbol) >= market.settings.max_open_positions:
                sig.status = SignalStatus.FAILED
                sig.note = "limite de positions atteinte"
                session.commit()
                continue

            # Enregistré avant l'ordre : en cas d'arrêt brutal, le signal n'est pas rejoué.
            sig.status = SignalStatus.EXECUTING
            session.commit()
            try:
                fill = exchange.limit_buy(sig.symbol, market.settings.trade_size, entry_price(sig.price, market.params))
            except Exception as exc:
                log.exception("achat en échec pour le signal %s", sig.id)
                sig.status = SignalStatus.FAILED
                sig.note = str(exc)[:500]
                session.commit()
                self.notify(sig.account, f"Achat {sig.symbol} en échec (signal #{sig.id}).")
                continue
            if fill is None:  # cours au-dessus de la limite : l'ordre reste en attente
                sig.status = SignalStatus.APPROVED
                session.commit()
                continue

            stop_loss, take_profit = levels(fill.price, market.params)
            position = Position(
                account=sig.account,
                signal_id=sig.id,
                symbol=sig.symbol,
                opened_at=now,
                entry_price=fill.price,
                quantity=fill.quantity,
                cost=fill.cost,
                stop_loss=stop_loss,
                take_profit=take_profit,
            )
            sig.status = SignalStatus.EXECUTED
            session.add(position)
            session.commit()
            self.notify(
                sig.account,
                f"Achat exécuté : {fill.quantity:.5f} {sig.symbol} à {format_price(fill.price)} ({fill.cost:.2f} {quote(sig.symbol)})\n"
                f"Stop-loss : {format_price(stop_loss)} | Take-profit : {format_price(take_profit)}",
            )

    def _manage_positions(self, session: Session, now: datetime) -> None:
        positions = session.scalars(select(Position).where(Position.status == PositionStatus.OPEN)).all()
        prices: dict[str, float | None] = {}
        for position in positions:
            if position.symbol not in prices:
                try:
                    prices[position.symbol] = self.feed.fetch_price(position.symbol)
                except Exception:  # les positions des autres marchés restent surveillées
                    log.exception("cours %s indisponible", position.symbol)
                    prices[position.symbol] = None
            price = prices[position.symbol]
            if price is None:
                continue
            reason = exit_reason(position, price, now, timedelta(days=self.market(position.symbol).settings.max_hold_days))
            if reason is None:
                continue
            try:
                exchange = self.exchanges.get(position.account)
                if exchange is None:
                    raise RuntimeError("compte désactivé : impossible de vendre")
                fill = exchange.market_sell(position.symbol, position.quantity)
            except Exception:
                log.exception("vente en échec pour la position %s", position.id)
                if position.id not in self._sell_errors:  # un seul message, puis nouvel essai à chaque passage
                    self._sell_errors.add(position.id)
                    self.notify(position.account, f"Vente {position.symbol} en échec (position #{position.id}), nouvel essai en cours.")
                continue

            self._sell_errors.discard(position.id)
            position.status = PositionStatus.CLOSED
            position.closed_at = now
            position.exit_price = fill.price
            position.exit_reason = reason
            position.pnl = fill.cost - position.cost
            session.commit()
            self.notify(
                position.account,
                f"Position #{position.id} {position.symbol} clôturée ({EXIT_LABELS[reason]})\n"
                f"Vente à {format_price(fill.price)} | Résultat : {position.pnl:+.2f} {quote(position.symbol)}",
            )

    def _publish_market(self, session: Session, now: datetime, market: Market) -> None:
        """Cours et conditions d'achat, sur la dernière bougie clôturée et sur la bougie en cours
        (comme si elle clôturait au cours actuel)."""
        last_closed = last_closed_candle_open(now, market.tf)
        ind = add_indicators(self.feed.fetch_candles(market.symbol, market.settings.timeframe, market.params.warmup), market.params)
        closed = ind[ind["time"] <= last_closed]
        if closed.empty:
            return
        live = ind.iloc[-1]
        day_ago = ind[ind["time"] <= live.time - timedelta(days=1)]
        snapshot = {
            "updated_at": now.isoformat(),
            "price": float(live.close),
            "change_24h": float(live.close / day_ago["close"].iloc[-1] - 1) if not day_ago.empty else None,
            "last_close": (last_closed + market.tf).isoformat(),  # dernière analyse
            "next_close": (last_closed + 2 * market.tf).isoformat(),  # prochaine analyse
            "closed": candle_state(closed.iloc[-1], market.params),
            "live": candle_state(live, market.params),
        }
        set_setting(session, market_key(market.symbol), json.dumps(snapshot))
        session.commit()

    def _refresh_odds(self, session: Session, now: datetime, market: Market) -> None:
        due = self._odds_due.get(market.symbol)
        if self.history is None or (due and now < due):
            return
        self._odds_due[market.symbol] = now + timedelta(hours=1)  # en cas d'échec, nouvel essai dans une heure
        df = self.history(market)
        result = odds(
            df,
            market.params,
            tf=market.tf,
            max_hold=timedelta(days=market.settings.max_hold_days),
            order_ttl=timedelta(hours=market.settings.signal_ttl_hours),
            fee_pct=market.settings.fee_pct,
            maker_fee_pct=market.settings.maker_fee_pct,
        )
        result |= {
            "computed_at": now.isoformat(),
            "since": df["time"].iloc[0].isoformat(),
            "until": (df["time"].iloc[-1] + market.tf).isoformat(),
        }
        set_setting(session, odds_key(market.symbol), json.dumps(result))
        session.commit()
        self._odds_due[market.symbol] = now + timedelta(days=1)


def load_history(market: Market) -> pd.DataFrame:
    """Historique public depuis HISTORY_START (Kraken ne fournit que 720 bougies)."""
    own = market.settings
    df = fetch_history(market.symbol, own.timeframe, (utcnow() - HISTORY_START).days, own.history_source)
    return cap_wicks(df, own.wick_cap_pct)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    exchanges: dict[str, Exchange] = {Account.TEST: KrakenPaper(settings)}
    if settings.real_enabled:
        exchanges[Account.REAL] = KrakenLive(settings.kraken_api_key, settings.kraken_api_secret)
    bot = Bot(settings, exchanges, make_notifier(settings), make_session_factory(settings.database_url), load_history)

    stop = threading.Event()
    for signum in (os_signal.SIGINT, os_signal.SIGTERM):
        os_signal.signal(signum, lambda *_: stop.set())
    bot.run_forever(stop)


if __name__ == "__main__":
    main()
