"""Tables : signaux, positions et réglages. Chaque signal et chaque position appartient à un compte."""

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, UTCDateTime, utcnow


class Account:
    TEST = "test"  # ordres simulés sur les cours Kraken
    REAL = "real"  # vrais ordres Kraken, avec clés API

    ALL = (TEST, REAL)
    LABELS = {TEST: "Test", REAL: "Réel"}


class SignalStatus:
    PENDING = "pending"  # en attente de validation (mode manuel)
    APPROVED = "approved"  # validé, ordre limite en attente d'exécution
    EXECUTING = "executing"  # ordre en cours d'envoi
    EXECUTED = "executed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    FAILED = "failed"

    ACTIVE = (PENDING, APPROVED, EXECUTING)


class PositionStatus:
    OPEN = "open"
    CLOSED = "closed"


class Mode:
    MANUAL = "manual"
    AUTO = "auto"


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("account", "symbol", "timeframe", "candle_time", name="uq_signals_account_candle"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(String(8), default=Account.TEST, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    symbol: Mapped[str] = mapped_column(String(20))
    timeframe: Mapped[str] = mapped_column(String(8))
    candle_time: Mapped[datetime] = mapped_column(UTCDateTime)
    price: Mapped[float]
    stop_loss: Mapped[float]
    take_profit: Mapped[float]
    rsi: Mapped[float]
    sma_fast: Mapped[float]
    sma_slow: Mapped[float]
    status: Mapped[str] = mapped_column(String(12), default=SignalStatus.PENDING, index=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    note: Mapped[str | None] = mapped_column(String(500), default=None)


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(String(8), default=Account.TEST, index=True)
    signal_id: Mapped[int | None] = mapped_column(ForeignKey("signals.id"), default=None)
    symbol: Mapped[str] = mapped_column(String(20))
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    entry_price: Mapped[float]
    quantity: Mapped[float]
    cost: Mapped[float]
    stop_loss: Mapped[float]
    take_profit: Mapped[float]
    status: Mapped[str] = mapped_column(String(8), default=PositionStatus.OPEN, index=True)
    close_requested: Mapped[bool] = mapped_column(default=False)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    exit_price: Mapped[float | None] = mapped_column(default=None)
    exit_reason: Mapped[str | None] = mapped_column(String(16), default=None)
    pnl: Mapped[float | None] = mapped_column(default=None)


class News(Base):
    """Actualité ETH lue sur un flux RSS, notée par l'IA (sans clé : pas de note)."""

    __tablename__ = "news"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    source: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(500))
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    impact: Mapped[int | None] = mapped_column(default=None)  # 0 à 10
    direction: Mapped[str | None] = mapped_column(String(8), default=None)  # up, down, neutral
    summary: Mapped[str | None] = mapped_column(String(1000), default=None)  # résumé en français
    notified: Mapped[bool] = mapped_column(default=False)  # alerte Telegram envoyée


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)  # texte ou JSON (état du marché publié par le robot)


# État d'un marché publié par le robot pour l'interface (JSON)
def market_key(symbol: str) -> str:
    return f"market:live:{symbol}"


def odds_key(symbol: str) -> str:
    return f"market:odds:{symbol}"


def get_setting(session: Session, key: str, default: str | None = None) -> str | None:
    row = session.get(Setting, key)
    return row.value if row else default


def set_setting(session: Session, key: str, value: str) -> None:
    row = session.get(Setting, key)
    if row:
        row.value = value
    else:
        session.add(Setting(key=key, value=value))


def mode_key(account: str) -> str:
    return f"mode:{account}"


def get_mode(session: Session, account: str) -> str:
    """Compte test toujours automatique. Compte réel : manuel par défaut, rien n'est acheté sans validation."""
    if account == Account.TEST:
        return Mode.AUTO
    return get_setting(session, mode_key(account), Mode.MANUAL)


def count_open_positions(session: Session, account: str, symbol: str) -> int:
    query = select(Position.id).where(Position.status == PositionStatus.OPEN, Position.account == account, Position.symbol == symbol)
    return len(session.scalars(query).all())


def count_active_signals(session: Session, account: str, symbol: str) -> int:
    query = select(Signal.id).where(Signal.status.in_(SignalStatus.ACTIVE), Signal.account == account, Signal.symbol == symbol)
    return len(session.scalars(query).all())
