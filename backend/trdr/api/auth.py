"""Authentification par compte Google : l'API vérifie le jeton d'identité rendu par le bouton
« Se connecter avec Google », puis émet son propre jeton JWT."""

from datetime import datetime, timedelta

import jwt

from ..config import Settings
from ..db import utcnow

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
# Seul compte Google admis pour l'instant. Les futurs utilisateurs (clé Kraken et tableau de bord
# propres) seront créés par ce compte.
SUPER_ADMIN_EMAIL = "benjamin.pongy@gmail.com"


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class AuthService:
    def __init__(self, settings: Settings):
        self._settings = settings
        # Clés publiques de Google, mises en cache par le client
        self._google_keys = jwt.PyJWKClient(GOOGLE_CERTS_URL)

    def login_google(self, credential: str) -> str:
        """Vérifie le jeton d'identité Google (signature, destiné à notre client, compte super admin)."""
        if not self._settings.auth_configured:
            raise AuthError(503, "Authentification non configurée")
        try:
            key = self._google_keys.get_signing_key_from_jwt(credential)
            claims = jwt.decode(
                credential, key, algorithms=["RS256"], audience=self._settings.google_client_id, issuer=GOOGLE_ISSUERS
            )
        except jwt.PyJWKClientConnectionError:
            raise AuthError(503, "Google injoignable, réessayez") from None
        except jwt.PyJWTError:
            raise AuthError(401, "Jeton Google invalide") from None
        email = str(claims.get("email", "")).strip().lower()
        if not (claims.get("email_verified") and email == SUPER_ADMIN_EMAIL):
            raise AuthError(403, "Compte Google non autorisé")
        return self.issue_token(email)

    def issue_token(self, subject: str, now: datetime | None = None) -> str:
        now = now or utcnow()
        expires = now + timedelta(minutes=self._settings.jwt_ttl_minutes)
        return jwt.encode({"sub": subject, "iat": now, "exp": expires}, self._settings.jwt_secret, algorithm="HS256")

    def verify_token(self, token: str) -> bool:
        if not self._settings.auth_configured:
            return False
        try:
            jwt.decode(token, self._settings.jwt_secret, algorithms=["HS256"])
        except jwt.PyJWTError:
            return False
        return True
