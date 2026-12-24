from __future__ import annotations

import logging
from dataclasses import dataclass

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config.settings import get_settings
from app.core.exceptions import UnauthorizedError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VerifiedIdentity:
    user_id: str
    email: str | None
    name: str | None
    provider: str = "firebase"


def verify_firebase_id_token(token: str) -> VerifiedIdentity:
    """
    Verifies a Firebase ID token using Google's public certs (RS256) via google-auth.
    Does not require a service-account private key — only FIREBASE_PROJECT_ID.
    """
    settings = get_settings()
    if not token or not token.strip():
        raise UnauthorizedError("Missing bearer token.")

    if not settings.firebase_project_id:
        raise UnauthorizedError(
            "Firebase authentication is not configured on the server. "
            "Set FIREBASE_PROJECT_ID in the environment."
        )

    try:
        request = google_requests.Request()
        claims = id_token.verify_firebase_token(
            token.strip(),
            request,
            audience=settings.firebase_project_id,
        )
    except Exception as exc:
        logger.warning("Firebase token verification failed: %s", type(exc).__name__)
        raise UnauthorizedError("Invalid or expired authentication token.") from exc

    uid = claims.get("sub") or claims.get("user_id")
    if not uid:
        raise UnauthorizedError("Token missing subject claim.")

    return VerifiedIdentity(
        user_id=str(uid),
        email=claims.get("email"),
        name=claims.get("name"),
        provider="firebase",
    )
