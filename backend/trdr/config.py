"""Configuration, lue depuis les variables d'environnement (ou un fichier .env)."""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./trdr.db"

    # Marché
    symbol: str = "ETH/USDT"
    timeframe: str = "4h"

    # Stratégie : cassure de la bande de Bollinger haute, RSI fort, cours au-dessus
    # de la moyenne mobile lente. La moyenne rapide n'est qu'indicative.
    sma_fast: int = 50
    sma_slow: int = 200
    rsi_period: int = 14
    rsi_min: float = 70.0
    bb_period: int = 20
    bb_std: float = 1.0
    # Ordre limite d'achat placé sous la clôture du signal (0.005 = 0,5 %)
    entry_offset_pct: float = 0.005

    # Risque
    stop_loss_pct: float = 0.04
    take_profit_pct: float = 0.30
    max_hold_days: float = 7.0
    trade_size_usdt: float = 20.0
    max_open_positions: int = 1
    # Durée de validité d'un signal et de son ordre limite, validation manuelle comprise
    signal_ttl_hours: float = 12.0

    # Boucle du robot
    tick_seconds: int = 60

    # Frais Kraken Pro, premier palier de volume : ordre au marché (ventes) et ordre
    # limite exécuté sans croiser le carnet (achats)
    fee_pct: float = 0.004
    maker_fee_pct: float = 0.0025

    # Compte réel : vrais ordres Kraken. Le compte test (simulation) est toujours actif.
    # Clé API Kraken limitée à « Query Funds » et « Create & Modify Orders » (jamais de retrait).
    real_enabled: bool = False
    kraken_api_key: str = ""
    kraken_api_secret: str = ""

    # Notifications Telegram (sans jeton : simple écriture dans les logs)
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Authentification de l'interface (voir `python -m trdr.cli init-auth`)
    auth_password_hash: str = ""
    auth_totp_secret: str = ""
    jwt_secret: str = ""
    jwt_ttl_minutes: int = 720
    cors_origins: str = ""

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        if self.sma_fast >= self.sma_slow:
            raise ValueError("SMA_FAST doit être inférieur à SMA_SLOW")
        for name in ("stop_loss_pct", "take_profit_pct"):
            if not 0 < getattr(self, name) < 1:
                raise ValueError(f"{name.upper()} doit être compris entre 0 et 1 (0.05 = 5 %)")
        if self.take_profit_pct <= self.stop_loss_pct:
            raise ValueError("TAKE_PROFIT_PCT doit être supérieur à STOP_LOSS_PCT (gain visé > perte acceptée)")
        for name in ("fee_pct", "maker_fee_pct", "entry_offset_pct"):
            if not 0 <= getattr(self, name) < 0.1:
                raise ValueError(f"{name.upper()} doit être compris entre 0 et 0.1 (0.004 = 0,4 %)")
        if self.trade_size_usdt <= 0 or self.max_open_positions < 1:
            raise ValueError("TRADE_SIZE_USDT et MAX_OPEN_POSITIONS doivent être positifs")
        if self.real_enabled and not (self.kraken_api_key and self.kraken_api_secret):
            raise ValueError("REAL_ENABLED demande KRAKEN_API_KEY et KRAKEN_API_SECRET")
        return self

    @property
    def auth_configured(self) -> bool:
        return bool(self.auth_password_hash and self.auth_totp_secret and self.jwt_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
