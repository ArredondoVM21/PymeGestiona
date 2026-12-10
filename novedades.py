"""
Avisos al trabajador sobre el resultado de sus rendiciones (HU12).

Versión dentro de la aplicación: al entrar, el trabajador ve las
rendiciones aprobadas o rechazadas en los últimos días. El aviso
por correo queda para una versión posterior.
"""

from datetime import datetime, timedelta, timezone


DIAS_NOVEDADES = 7
ESTADOS_RESUELTOS = {"Aprobada", "Rechazada"}


def _a_datetime(valor) -> datetime | None:
    if not valor:
        return None

    try:
        fecha = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))

    except ValueError:
        return None

    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)

    return fecha


def novedades_recientes(
    rendiciones: list,
    ahora: datetime | None = None,
    dias: int = DIAS_NOVEDADES,
) -> list[dict]:
    """
    Rendiciones aprobadas o rechazadas en los últimos `dias` días,
    de la más reciente a la más antigua.
    """
    ahora = ahora or datetime.now(timezone.utc)
    desde = ahora - timedelta(days=dias)

    resultado = []

    for rendicion in rendiciones:
        if rendicion.get("estado") not in ESTADOS_RESUELTOS:
            continue

        fecha = _a_datetime(rendicion.get("fecha_revision"))

        if fecha is None or fecha < desde or fecha > ahora + timedelta(minutes=5):
            continue

        resultado.append({**rendicion, "_fecha_revision": fecha})

    return sorted(resultado, key=lambda r: r["_fecha_revision"], reverse=True)
