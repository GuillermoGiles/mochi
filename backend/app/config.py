"""Variables de entorno. Se leen en cada pedido, así los tests las pueden cambiar."""

import os

# Si cambia lo que se guarda o cómo se usa, se sube el número y se vuelve a pedir permiso.
CONSENTIMIENTO_VERSION = 1


class FaltaConfigurar(Exception):
    pass


def env(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        raise FaltaConfigurar(nombre)
    return valor


def activo() -> bool:
    """El interruptor general: sin RAG_ACTIVO=1, el backend no hace nada."""
    return os.environ.get("RAG_ACTIVO") == "1"


def habilitado(email: str) -> bool:
    """Solo las cuentas de RAG_USUARIOS (mails separados por coma). Vacía = nadie."""
    lista = os.environ.get("RAG_USUARIOS", "").lower().split(",")
    return email.lower() in {m.strip() for m in lista if m.strip()}
