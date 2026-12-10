from datetime import date, datetime, timedelta, timezone

from fiscal import (
    APROBADO,
    EN_REVISION,
    EN_RIESGO,
    VENCIDO,
    alertas_vencimiento,
    clasificar_credito,
    creditos_vencidos,
    fecha_limite_credito,
    filas_exportacion,
    nombre_periodo,
    resumen_por_periodo,
    totales,
)
from novedades import novedades_recientes


HOY = date(2026, 12, 10)


def factura(**cambios) -> dict:
    datos = {
        "id": 1,
        "tipo_documento": "Factura",
        "rut_emisor": "76123456-0",
        "proveedor": "Ferretería Demo",
        "folio": "100",
        "fecha_documento": "2026-12-01",
        "categoria": "Materiales",
        "monto_neto": 40000,
        "iva": 7600,
        "monto_total": 47600,
        "estado": "Aprobada",
    }
    datos.update(cambios)
    return datos


# =========================================================
# PLAZO (art. 24 DL 825)
# =========================================================

def test_fecha_limite_segundo_mes_siguiente():
    assert fecha_limite_credito(date(2026, 10, 15)) == date(2026, 12, 31)


def test_fecha_limite_cruza_de_anio():
    assert fecha_limite_credito(date(2026, 11, 3)) == date(2027, 1, 31)
    assert fecha_limite_credito(date(2026, 12, 31)) == date(2027, 2, 28)


# =========================================================
# CLASIFICACIÓN
# =========================================================

def test_boleta_no_da_credito():
    assert clasificar_credito(factura(tipo_documento="Boleta"), HOY) is None


def test_factura_sin_iva_no_da_credito():
    assert clasificar_credito(factura(iva=0), HOY) is None


def test_clasificacion_por_estado():
    assert clasificar_credito(factura(estado="Aprobada"), HOY) == APROBADO
    assert clasificar_credito(factura(estado="Pendiente"), HOY) == EN_REVISION
    assert clasificar_credito(factura(estado="Reenviada"), HOY) == EN_REVISION
    assert clasificar_credito(factura(estado="Rechazada"), HOY) == EN_RIESGO


def test_factura_no_aprobada_fuera_de_plazo_esta_vencida():
    # Emitida en septiembre: plazo hasta el 30-11-2026.
    vieja = factura(fecha_documento="2026-09-10", estado="Pendiente")
    assert clasificar_credito(vieja, HOY) == VENCIDO


def test_factura_aprobada_no_se_marca_vencida():
    vieja = factura(fecha_documento="2026-09-10", estado="Aprobada")
    assert clasificar_credito(vieja, HOY) == APROBADO


# =========================================================
# HU15: RESUMEN
# =========================================================

def test_resumen_suma_iva_por_estado_y_periodo():
    datos = [
        factura(id=1, estado="Aprobada"),
        factura(id=2, estado="Pendiente", folio="101"),
        factura(id=3, estado="Rechazada", folio="102"),
        factura(id=4, tipo_documento="Boleta", iva=0, monto_total=5000, folio="9"),
        factura(id=5, fecha_documento="2026-11-20", folio="50"),
    ]

    resumen = resumen_por_periodo(datos, HOY)

    assert [fila["periodo"] for fila in resumen] == ["2026-12", "2026-11"]

    diciembre = resumen[0]
    assert diciembre["facturas"] == 3
    assert diciembre["iva_aprobado"] == 7600
    assert diciembre["iva_en_revision"] == 7600
    assert diciembre["iva_en_riesgo"] == 7600
    assert diciembre["gasto_sin_credito"] == 5000
    assert diciembre["iva_total"] == 22800

    total = totales(resumen)
    assert total["iva_aprobado"] == 15200
    assert total["facturas"] == 4


def test_resumen_ignora_documentos_sin_fecha():
    assert resumen_por_periodo([factura(fecha_documento=None)], HOY) == []


def test_nombre_periodo():
    assert nombre_periodo("2026-11") == "noviembre 2026"


# =========================================================
# HU14: ALERTAS
# =========================================================

def test_alerta_factura_por_vencer():
    # Emitida en octubre: plazo 31-12-2026, faltan 21 días.
    por_vencer = factura(fecha_documento="2026-10-05", estado="Pendiente")
    lejana = factura(id=2, fecha_documento="2026-12-01", estado="Pendiente")

    alertas = alertas_vencimiento([por_vencer, lejana], HOY, dias_alerta=30)

    assert len(alertas) == 1
    assert alertas[0]["dias_restantes"] == 21
    assert alertas[0]["accion"] == "Revisar y decidir ahora"


def test_alertas_ordenadas_por_urgencia():
    octubre = factura(id=1, fecha_documento="2026-10-30", estado="Rechazada")   # vence 31-12
    septiembre = factura(id=2, fecha_documento="2026-09-15", estado="Aprobada")  # vence 30-11

    alertas = alertas_vencimiento([octubre, septiembre], date(2026, 11, 25), dias_alerta=40)

    assert [x["id"] for x in alertas] == [2, 1]
    assert [x["dias_restantes"] for x in alertas] == [5, 36]
    assert alertas[0]["accion"] == "Enviar al contador para registrarla"


def test_vencidas_no_aparecen_como_alerta_sino_como_vencidas():
    vieja = factura(fecha_documento="2026-08-10", estado="Rechazada")

    assert alertas_vencimiento([vieja], HOY) == []
    assert len(creditos_vencidos([vieja], HOY)) == 1


# =========================================================
# HU16: EXPORTACIÓN
# =========================================================

def test_exporta_solo_aprobadas_del_periodo_con_total():
    datos = [
        factura(id=1, folio="200"),
        factura(id=2, folio="201", estado="Pendiente"),
        factura(id=3, folio="202", fecha_documento="2026-11-15"),
    ]

    filas = filas_exportacion(datos, "2026-12")

    assert len(filas) == 2
    assert filas[0]["Folio"] == "200"
    assert filas[-1]["Tipo"] == "TOTAL"
    assert filas[-1]["IVA"] == 7600
    assert filas[-1]["Monto total"] == 47600


def test_exportacion_vacia_sin_aprobadas():
    assert filas_exportacion([factura(estado="Rechazada")], "2026-12") == []


# =========================================================
# HU12: NOVEDADES
# =========================================================

def test_novedades_ultimos_siete_dias():
    ahora = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    reciente = factura(id=1, fecha_revision=(ahora - timedelta(days=1)).isoformat())
    antigua = factura(id=2, fecha_revision=(ahora - timedelta(days=20)).isoformat())
    pendiente = factura(id=3, estado="Pendiente", fecha_revision=None)
    rechazada = factura(id=4, estado="Rechazada", fecha_revision=(ahora - timedelta(hours=2)).isoformat())

    resultado = novedades_recientes([reciente, antigua, pendiente, rechazada], ahora)

    assert [r["id"] for r in resultado] == [4, 1]
