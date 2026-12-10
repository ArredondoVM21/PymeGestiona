"""
Control del crédito fiscal IVA (HU14, HU15 y HU16).

Funciones puras, sin Streamlit ni Supabase, para poder probarlas
con pytest. Reciben la lista de rendiciones tal como la entrega
la base de datos (diccionarios) y la fecha de hoy.

Supuestos de esta versión:
- Solo las facturas con IVA mayor que cero dan derecho a crédito
  fiscal (las boletas, comprobantes y otros no).
- Plazo de uso (art. 24 DL 825): el crédito de una factura puede
  usarse en el período de su emisión o, si se recibe con atraso,
  dentro de los dos períodos tributarios siguientes. Se toma como
  fecha límite el último día del segundo mes siguiente al de emisión
  (simplificación: no considera el día de vencimiento del F29).
"""

from calendar import monthrange
from datetime import date, datetime


TIPO_CON_CREDITO = "Factura"
DIAS_ALERTA = 30

ESTADOS_EN_REVISION = {"Pendiente", "Reenviada"}

# Clasificación del crédito de cada factura.
APROBADO = "Aprobado"
EN_REVISION = "En revisión"
EN_RIESGO = "En riesgo"      # rechazada: no se usará si no se corrige
VENCIDO = "Vencido"          # no aprobada y fuera de plazo

NOMBRES_MES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


# =========================================================
# UTILIDADES
# =========================================================

def a_fecha(valor) -> date | None:
    """
    Convierte una fecha ISO de Supabase (o un date) en date.
    """
    if valor is None or valor == "":
        return None

    if isinstance(valor, datetime):
        return valor.date()

    if isinstance(valor, date):
        return valor

    try:
        return datetime.fromisoformat(
            str(valor).replace("Z", "+00:00")
        ).date()

    except ValueError:
        try:
            return date.fromisoformat(str(valor)[:10])

        except ValueError:
            return None


def a_numero(valor) -> float:
    try:
        return float(valor or 0)

    except (TypeError, ValueError):
        return 0.0


def periodo_de(fecha: date) -> str:
    """
    Período tributario en formato AAAA-MM.
    """
    return f"{fecha.year:04d}-{fecha.month:02d}"


def nombre_periodo(periodo: str) -> str:
    """
    "2026-11" -> "noviembre 2026".
    """
    try:
        anio, mes = periodo.split("-")
        return f"{NOMBRES_MES[int(mes) - 1]} {anio}"

    except (ValueError, IndexError):
        return periodo


def fecha_limite_credito(fecha_documento: date) -> date:
    """
    Último día del segundo mes siguiente al de emisión.

    Ejemplo: factura del 15-10-2026 -> 31-12-2026.
    """
    mes = fecha_documento.month + 2
    anio = fecha_documento.year + (mes - 1) // 12
    mes = (mes - 1) % 12 + 1

    return date(anio, mes, monthrange(anio, mes)[1])


def tiene_derecho_a_credito(rendicion: dict) -> bool:
    return (
        rendicion.get("tipo_documento") == TIPO_CON_CREDITO
        and a_numero(rendicion.get("iva")) > 0
        and a_fecha(rendicion.get("fecha_documento")) is not None
    )


# =========================================================
# CLASIFICACIÓN
# =========================================================

def clasificar_credito(rendicion: dict, hoy: date) -> str | None:
    """
    Devuelve Aprobado, En revisión, En riesgo o Vencido,
    o None si el documento no da derecho a crédito fiscal.
    """
    if not tiene_derecho_a_credito(rendicion):
        return None

    estado = rendicion.get("estado")

    if estado == "Aprobada":
        return APROBADO

    limite = fecha_limite_credito(a_fecha(rendicion["fecha_documento"]))

    if hoy > limite:
        return VENCIDO

    if estado in ESTADOS_EN_REVISION:
        return EN_REVISION

    return EN_RIESGO


def dias_para_vencer(rendicion: dict, hoy: date) -> int | None:
    fecha = a_fecha(rendicion.get("fecha_documento"))

    if fecha is None:
        return None

    return (fecha_limite_credito(fecha) - hoy).days


# =========================================================
# HU15: RESUMEN MENSUAL DEL CRÉDITO FISCAL
# =========================================================

def resumen_por_periodo(rendiciones: list, hoy: date) -> list[dict]:
    """
    Agrupa por período de emisión. Para cada uno entrega el IVA
    aprobado, en revisión, en riesgo y vencido, la cantidad de
    facturas y el gasto sin derecho a crédito.

    Ordena del período más reciente al más antiguo.
    """
    periodos: dict[str, dict] = {}

    for rendicion in rendiciones:
        fecha = a_fecha(rendicion.get("fecha_documento"))

        if fecha is None:
            continue

        periodo = periodo_de(fecha)
        fila = periodos.setdefault(
            periodo,
            {
                "periodo": periodo,
                "facturas": 0,
                "iva_aprobado": 0.0,
                "iva_en_revision": 0.0,
                "iva_en_riesgo": 0.0,
                "iva_vencido": 0.0,
                "gasto_sin_credito": 0.0,
                "fecha_limite": fecha_limite_credito(fecha),
            },
        )

        clase = clasificar_credito(rendicion, hoy)

        if clase is None:
            fila["gasto_sin_credito"] += a_numero(rendicion.get("monto_total"))
            continue

        fila["facturas"] += 1
        iva = a_numero(rendicion.get("iva"))

        if clase == APROBADO:
            fila["iva_aprobado"] += iva
        elif clase == EN_REVISION:
            fila["iva_en_revision"] += iva
        elif clase == EN_RIESGO:
            fila["iva_en_riesgo"] += iva
        else:
            fila["iva_vencido"] += iva

    for fila in periodos.values():
        fila["iva_total"] = (
            fila["iva_aprobado"]
            + fila["iva_en_revision"]
            + fila["iva_en_riesgo"]
            + fila["iva_vencido"]
        )

    return sorted(periodos.values(), key=lambda f: f["periodo"], reverse=True)


def totales(resumen: list[dict]) -> dict:
    """
    Suma los períodos del resumen.
    """
    claves = [
        "facturas", "iva_aprobado", "iva_en_revision", "iva_en_riesgo",
        "iva_vencido", "iva_total", "gasto_sin_credito",
    ]

    return {clave: sum(fila[clave] for fila in resumen) for clave in claves}


# =========================================================
# HU14: ALERTAS DE VENCIMIENTO
# =========================================================

ACCION_SUGERIDA = {
    "Pendiente": "Revisar y decidir ahora",
    "Reenviada": "Revisar y decidir ahora",
    "Rechazada": "Pedir la corrección al trabajador",
    "Aprobada": "Enviar al contador para registrarla",
}


def alertas_vencimiento(
    rendiciones: list,
    hoy: date,
    dias_alerta: int = DIAS_ALERTA,
) -> list[dict]:
    """
    Facturas con derecho a crédito cuyo plazo vence dentro de
    dias_alerta días (y aún no vence). Ordena por urgencia.
    """
    alertas = []

    for rendicion in rendiciones:
        if not tiene_derecho_a_credito(rendicion):
            continue

        dias = dias_para_vencer(rendicion, hoy)

        if dias is None or dias < 0 or dias > dias_alerta:
            continue

        alertas.append(
            {
                **rendicion,
                "dias_restantes": dias,
                "fecha_limite": fecha_limite_credito(
                    a_fecha(rendicion["fecha_documento"])
                ),
                "accion": ACCION_SUGERIDA.get(
                    rendicion.get("estado"), "Revisar"
                ),
            }
        )

    return sorted(alertas, key=lambda a: a["dias_restantes"])


def creditos_vencidos(rendiciones: list, hoy: date) -> list[dict]:
    """
    Facturas no aprobadas cuyo plazo ya venció (crédito perdido).
    """
    return [
        rendicion
        for rendicion in rendiciones
        if clasificar_credito(rendicion, hoy) == VENCIDO
    ]


# =========================================================
# HU16: EXPORTACIÓN PARA EL CONTADOR
# =========================================================

COLUMNAS_EXPORTACION = [
    "Tipo", "Folio", "Fecha emisión", "RUT emisor", "Razón social",
    "Monto neto", "IVA", "Monto total", "Categoría",
]


def filas_exportacion(rendiciones: list, periodo: str) -> list[dict]:
    """
    Documentos APROBADOS del período, con los campos del libro de
    compras, más una fila final de totales.
    """
    filas = []

    aprobadas = [
        r for r in rendiciones
        if r.get("estado") == "Aprobada"
        and a_fecha(r.get("fecha_documento")) is not None
        and periodo_de(a_fecha(r["fecha_documento"])) == periodo
    ]

    aprobadas.sort(key=lambda r: (a_fecha(r["fecha_documento"]), str(r.get("folio"))))

    for r in aprobadas:
        filas.append(
            {
                "Tipo": r.get("tipo_documento", ""),
                "Folio": r.get("folio", ""),
                "Fecha emisión": a_fecha(r["fecha_documento"]).strftime("%d-%m-%Y"),
                "RUT emisor": r.get("rut_emisor", ""),
                "Razón social": r.get("proveedor", ""),
                "Monto neto": round(a_numero(r.get("monto_neto"))),
                "IVA": round(a_numero(r.get("iva"))),
                "Monto total": round(a_numero(r.get("monto_total"))),
                "Categoría": r.get("categoria", ""),
            }
        )

    if filas:
        filas.append(
            {
                "Tipo": "TOTAL",
                "Folio": "",
                "Fecha emisión": "",
                "RUT emisor": "",
                "Razón social": f"{len(filas)} documento(s)",
                "Monto neto": sum(f["Monto neto"] for f in filas),
                "IVA": sum(f["IVA"] for f in filas),
                "Monto total": sum(f["Monto total"] for f in filas),
                "Categoría": "",
            }
        )

    return filas
