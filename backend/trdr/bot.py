"""Boucle du robot.

À chaque passage : expire les signaux trop vieux, cherche un signal sur la dernière
bougie clôturée, vérifie si l'ordre limite des signaux validés est atteint, puis
surveille les positions ouvertes.
La stratégie est évaluée une fois ; chaque compte actif (test, et réel s'il est
configuré) reçoit son propre signal, a son propre mode et passe ses ordres sur son
propre exchange. Le robot est le seul processus qui passe les ordres : l'API ne fait
que marquer les signaux et les positions, il s'en charge au passage suivant.
"""

import logging
import signal as os_signal
import threading
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings, get_settings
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
    set_setting,
)
from .notifier import Notifier, make_notifier
from .strategy import Proposal, StrategyParams, entry_price, evaluate, last_closed_candle_open, levels, timeframe_delta

log = logging.getLogger("trdr.bot")

LAST_CANDLE_KEY = "last_evaluated_candle"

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


class Bot:
    def __init__(self, settings: Settings, exchanges: dict[str, Exchange], notifier: Notifier, session_factory: sessionmaker[Session]):
        self.settings = settings
        self.exchanges = exchanges  # par compte ; le compte test est toujours présent
        self.market = exchanges[Account.TEST]  # cours et bougies, communs aux comptes
        self.notifier = notifier
        self.session_factory = session_factory
        self.params = StrategyParams.from_settings(settings)
        self.tf = timeframe_delta(settings.timeframe)
        self._sell_errors: set[int] = set()

    # --- boucle -----------------------------------------------------------------

    def notify(self, account: str, text: str) -> None:
        self.notifier.send(f"[{Account.LABELS[account]}] {text}")

    def run_forever(self, stop: threading.Event) -> None:
        self.startup_check()
        log.info("robot démarré : %s %s, comptes %s", self.settings.symbol, self.settings.timeframe, ", ".join(self.exchanges))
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
        steps = (self._expire_signals, self._evaluate, self._execute_approved, self._manage_positions)
        with self.session_factory() as session:
            for step in steps:
                # Une étape en échec (réseau, Kraken) ne doit pas bloquer les suivantes,
                # en particulier la surveillance des positions.
                try:
                    step(session, now)
                except Exception:
                    session.rollback()
                    log.exception("étape %s en échec", step.__name__)

    # --- étapes -----------------------------------------------------------------

    def _expire_signals(self, session: Session, now: datetime) -> None:
        limit = now - timedelta(hours=self.settings.signal_ttl_hours)
        waiting = (SignalStatus.PENDING, SignalStatus.APPROVED)
        stale = session.scalars(select(Signal).where(Signal.status.in_(waiting), Signal.created_at < limit)).all()
        for sig in stale:
            if sig.status == SignalStatus.APPROVED:
                sig.note = "ordre limite non exécuté"
                self.notify(sig.account, f"Signal #{sig.id} expiré : le cours n'a pas atteint l'ordre limite.")
            sig.status = SignalStatus.EXPIRED
            sig.decided_at = now
        session.commit()

    def _evaluate(self, session: Session, now: datetime) -> None:
        expected = last_closed_candle_open(now, self.tf)
        if get_setting(session, LAST_CANDLE_KEY) == expected.isoformat():
            return

        candles = self.market.fetch_candles(self.settings.symbol, self.settings.timeframe, self.params.warmup)
        candles = candles[candles["time"] <= expected]  # écarte la bougie en cours
        if candles.empty or candles["time"].iloc[-1] != expected:
            return  # bougie pas encore publiée : nouvel essai au prochain passage
        if len(candles) < self.params.sma_slow + 1:
            log.warning("historique insuffisant : %d bougies pour une moyenne sur %d", len(candles), self.params.sma_slow)

        proposal = evaluate(candles, self.params)
        set_setting(session, LAST_CANDLE_KEY, expected.isoformat())
        session.commit()
        if proposal is None:
            return
        for account in self.exchanges:
            self._propose(session, account, proposal, now)

    def _propose(self, session: Session, account: str, proposal: Proposal, now: datetime) -> None:
        if count_open_positions(session, account) + count_active_signals(session, account) >= self.settings.max_open_positions:
            log.info("signal ignoré sur le compte %s : limite de positions atteinte", account)
            return

        auto = get_mode(session, account) == Mode.AUTO
        sig = Signal(
            account=account,
            created_at=now,
            symbol=self.settings.symbol,
            timeframe=self.settings.timeframe,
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
            f"Clôture : {sig.price:.2f} | Ordre limite : {entry_price(sig.price, self.params):.2f}"
            f" (valable {self.settings.signal_ttl_hours:g} h)\n"
            f"Stop-loss : {sig.stop_loss:.2f} | Take-profit : {sig.take_profit:.2f}\n"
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
            if count_open_positions(session, sig.account) >= self.settings.max_open_positions:
                sig.status = SignalStatus.FAILED
                sig.note = "limite de positions atteinte"
                session.commit()
                continue

            # Enregistré avant l'ordre : en cas d'arrêt brutal, le signal n'est pas rejoué.
            sig.status = SignalStatus.EXECUTING
            session.commit()
            try:
                fill = exchange.limit_buy(sig.symbol, self.settings.trade_size_usdt, entry_price(sig.price, self.params))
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

            stop_loss, take_profit = levels(fill.price, self.params)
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
                f"Achat exécuté : {fill.quantity:.5f} {sig.symbol} à {fill.price:.2f} ({fill.cost:.2f} USDT)\n"
                f"Stop-loss : {stop_loss:.2f} | Take-profit : {take_profit:.2f}",
            )

    def _manage_positions(self, session: Session, now: datetime) -> None:
        positions = session.scalars(select(Position).where(Position.status == PositionStatus.OPEN)).all()
        if not positions:
            return
        price = self.market.fetch_price(self.settings.symbol)
        max_hold = timedelta(days=self.settings.max_hold_days)
        for position in positions:
            reason = exit_reason(position, price, now, max_hold)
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
                f"Position #{position.id} clôturée ({EXIT_LABELS[reason]})\n"
                f"Vente à {fill.price:.2f} | Résultat : {position.pnl:+.2f} USDT",
            )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    exchanges: dict[str, Exchange] = {Account.TEST: KrakenPaper(settings.fee_pct, settings.maker_fee_pct)}
    if settings.real_enabled:
        exchanges[Account.REAL] = KrakenLive(settings.kraken_api_key, settings.kraken_api_secret)
    bot = Bot(settings, exchanges, make_notifier(settings), make_session_factory(settings.database_url))

    stop = threading.Event()
    for signum in (os_signal.SIGINT, os_signal.SIGTERM):
        os_signal.signal(signum, lambda *_: stop.set())
    bot.run_forever(stop)


if __name__ == "__main__":
    main()
