"""Quién hace el pedido, según la cookie de sesión de Mochi.

La cookie la crea api/_shared.ts (seal) al entrar con Google: base64url(iv de 12 bytes + AES-GCM),
con clave SHA-256(SESSION_SECRET). AES-GCM autentica, así que si alguien cambia un solo byte no abre.
Por eso alcanza para saber quién es, sin creerle ningún id que mande el navegador.
"""

import base64
import hashlib
import hmac
import json

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import env

COOKIE = "facu_session"


def email_de_sesion(cookie: str | None) -> str | None:
    if not cookie:
        return None
    clave = hashlib.sha256(env("SESSION_SECRET").encode()).digest()
    try:
        datos = base64.urlsafe_b64decode(cookie + "=" * (-len(cookie) % 4))
        sesion = json.loads(AESGCM(clave).decrypt(datos[:12], datos[12:], None))
        # Los permisos del conector (api/_mcp.ts) usan la misma clave y llevan "k": no son una sesión.
        if "k" in sesion:
            return None
        email = sesion["user"]["email"]
    except (InvalidTag, ValueError, KeyError, TypeError):
        return None
    # Del refresh token de Google, que también viene en la cookie, no se guarda ni se usa nada.
    return email if isinstance(email, str) and email else None


def id_usuario(email: str) -> str:
    """Código estable para la base, que no permite volver al mail sin conocer SESSION_SECRET."""
    return hmac.new(env("SESSION_SECRET").encode(), f"rag:{email.lower()}".encode(), hashlib.sha256).hexdigest()
