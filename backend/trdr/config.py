"""Configuration, lue depuis les variables d'environnement (ou un fichier .env)."""

from functools import lru_cache
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class MarketSettings(BaseModel):
    """Réglages d'un marché. Valeurs communes dans le .env ; MARKETS redéfinit celles d'un marché."""

    model_config = ConfigDict(extra="forbid")  # une faute de frappe dans MARKETS arrête le démarrage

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
    # Montant d'un achat, en devise de cotation (USDT pour ETH/USDT, USD pour EUR/USD).
    # L'ancien nom TRADE_SIZE_USDT reste lu : un .env pas encore mis à jour garde son montant.
    trade_size: float = Field(20.0, validation_alias=AliasChoices("trade_size", "trade_size_usdt"))
    # Positions ouvertes en même temps sur le marché, par compte
    max_open_positions: int = 1
    # Durée de validité d'un signal et de son ordre limite, validation manuelle comprise
    signal_ttl_hours: float = 12.0

    # Frais Kraken Pro, premier palier de volume : ordre au marché (ventes) et ordre
    # limite exécuté sans croiser le carnet (achats). Paires de devises : 0,2 % dans les deux cas.
    fee_pct: float = 0.004
    maker_fee_pct: float = 0.0025

    # Historique long des backtests (Kraken ne fournit que 720 bougies) : plateforme ccxt qui cote le marché
    history_source: str = "bybit"
    # Carnet mince (EUR/USD) : des transactions isolées loin du cours faussent les mèches. Dans les
    # backtests, mèche bornée à cette distance du corps de la bougie (0.005 = 0,5 %), 0 : mèches telles quelles.
    wick_cap_pct: float = 0.0

    @model_validator(mode="after")
    def _check_market(self) -> "MarketSettings":
        if self.sma_fast >= self.sma_slow:
            raise ValueError("SMA_FAST doit être inférieur à SMA_SLOW")
        for name in ("stop_loss_pct", "take_profit_pct"):
            if not 0 < getattr(self, name) < 1:
                raise ValueError(f"{name.upper()} doit être compris entre 0 et 1 (0.05 = 5 %)")
        if self.take_profit_pct <= self.stop_loss_pct:
            raise ValueError("TAKE_PROFIT_PCT doit être supérieur à STOP_LOSS_PCT (gain visé > perte acceptée)")
        for name in ("fee_pct", "maker_fee_pct", "entry_offset_pct", "wick_cap_pct"):
            if not 0 <= getattr(self, name) < 0.1:
                raise ValueError(f"{name.upper()} doit être compris entre 0 et 0.1 (0.004 = 0,4 %)")
        if self.trade_size <= 0 or self.max_open_positions < 1:
            raise ValueError("TRADE_SIZE et MAX_OPEN_POSITIONS doivent être positifs")
        return self


class Settings(MarketSettings, BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./trdr.db"

    # Marchés suivis (paires Kraken) et, pour chacun, les réglages de MarketSettings qu'il redéfinit :
    # MARKETS='{"ETH/USDT": {}, "EUR/USD": {"fee_pct": 0.002, "maker_fee_pct": 0.002}}'
    markets: dict[str, dict[str, Any]] = {"ETH/USDT": {}}

    # Boucle du robot
    tick_seconds: int = 60

    # Compte réel : vrais ordres Kraken. Le compte test (simulation) est toujours actif.
    # Clé API Kraken limitée à « Query Funds » et « Create & Modify Orders » (jamais de retrait).
    real_enabled: bool = False
    kraken_api_key: str = ""
    kraken_api_secret: str = ""

    # Notifications Telegram (sans jeton : simple écriture dans les logs)
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Analyse des actualités ETH par une IA, via une API compatible OpenAI (chat/completions).
    # Sans clé : les actualités sont affichées sans note et sans alerte.
    news_ai_base_url: str = "https://opencode.ai/zen/v1"
    news_ai_api_key: str = ""
    news_ai_model: str = "deepseek-v4.1-flash"
    # Alerte Telegram à partir de cette note d'impact (0 à 10)
    news_alert_min_impact: int = 7

    # Authentification de l'interface : identifiant du client OAuth Google « Application Web »
    # (le compte admis est dans api/auth.py) et signature des jetons de session
    google_client_id: str = ""
    jwt_secret: str = ""
    jwt_ttl_minutes: int = 720
    cors_origins: str = ""

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        if not self.markets:
            raise ValueError("MARKETS doit contenir au moins un marché")
        for symbol in self.markets:
            self.market(symbol)
        if self.real_enabled and not (self.kraken_api_key and self.kraken_api_secret):
            raise ValueError("REAL_ENABLED demande KRAKEN_API_KEY et KRAKEN_API_SECRET")
        return self

    def market(self, symbol: str) -> MarketSettings:
        """Réglages d'un marché : les valeurs communes, sauf celles que MARKETS redéfinit pour lui.

        Un marché retiré de MARKETS garde les valeurs communes : ses positions restent surveillées.
        """
        common = {name: getattr(self, name) for name in MarketSettings.model_fields}
        try:
            return MarketSettings(**common | self.markets.get(symbol, {}))
        except ValueError as exc:
            raise ValueError(f"MARKETS, marché {symbol} : {exc}") from None

    @property
    def auth_configured(self) -> bool:
        return bool(self.google_client_id and self.jwt_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
