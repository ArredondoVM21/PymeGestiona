import csv
import html
import io
from datetime import date

import streamlit as st

from auth import exigir_rol, mostrar_sidebar_usuario
from database import listar_rendiciones_control_fiscal
from fiscal import (
    COLUMNAS_EXPORTACION,
    DIAS_ALERTA,
    alertas_vencimiento,
    creditos_vencidos,
    filas_exportacion,
    nombre_periodo,
    resumen_por_periodo,
    totales,
)
from ui import (
    badge_estado,
    encabezado,
    formatear_moneda,
    kpis,
    pie_pagina,
)


exigir_rol(["administrador"])
mostrar_sidebar_usuario()

encabezado(
    "🧮",
    "Control fiscal",
    "Crédito fiscal IVA aprobado, en revisión y en riesgo, alertas de vencimiento y exportación para el contador.",
)

empresa_id = st.session_state["empresa_id"]
hoy = date.today()


# =========================================================
# CONSULTA
# =========================================================

try:
    rendiciones = listar_rendiciones_control_fiscal(empresa_id=empresa_id)

except Exception as error:
    st.error("No fue posible consultar los datos del control fiscal.")
    st.code(str(error))
    st.stop()

resumen = resumen_por_periodo(rendiciones, hoy)

if not resumen:
    st.info("Todavía no hay documentos registrados.", icon="📭")
    pie_pagina()
    st.stop()

alertas = alertas_vencimiento(rendiciones, hoy)
vencidos = creditos_vencidos(rendiciones, hoy)
total = totales(resumen)

kpis(
    [
        ("IVA aprobado", formatear_moneda(total["iva_aprobado"]), "crédito respaldado", "verde"),
        ("IVA en revisión", formatear_moneda(total["iva_en_revision"]), "pendiente de decisión"),
        ("IVA en riesgo", formatear_moneda(total["iva_en_riesgo"] + total["iva_vencido"]),
         "rechazado o vencido", "ambar"),
        ("Por vencer", len(alertas), f"en {DIAS_ALERTA} días o menos", "ambar" if alertas else ""),
    ]
)

with st.expander("ℹ️ ¿Cómo leer esta página?"):
    st.markdown(
        """
        - **IVA aprobado:** facturas ya aprobadas; su IVA se puede descontar en el Formulario 29.
        - **IVA en revisión:** facturas que esperan tu decisión.
        - **IVA en riesgo:** facturas rechazadas (no se usarán si el trabajador no las corrige)
          o vencidas (ya no se pueden usar).
        - **Por vencer:** facturas a las que les quedan 30 días o menos de plazo.

        Solo las **facturas** con IVA dan derecho a crédito fiscal; las boletas no.
        El plazo es el mes de emisión y los dos siguientes (art. 24 DL 825): se toma como
        límite el último día del segundo mes siguiente al de emisión.
        """
    )

st.write("")

vista_alertas, vista_resumen, vista_exportar = st.tabs(
    ["⏰ Alertas de vencimiento", "📊 Resumen por período", "⬇️ Exportar para el contador"]
)


# =========================================================
# HU14: ALERTAS
# =========================================================

with vista_alertas:
    if vencidos:
        st.error(
            f"{len(vencidos)} factura(s) no aprobada(s) ya superaron el plazo: "
            f"{formatear_moneda(sum(float(r.get('iva') or 0) for r in vencidos))} de IVA "
            "que ya no se puede usar como crédito.",
            icon="⛔",
        )

    if not alertas:
        st.success(
            f"No hay facturas que venzan en los próximos {DIAS_ALERTA} días.",
            icon="✅",
        )

    for alerta in alertas:
        with st.container(border=True):
            columna_1, columna_2 = st.columns([3, 1])

            with columna_1:
                st.markdown(
                    f"**{html.escape(str(alerta.get('proveedor') or 'Proveedor'))}** · "
                    f"Folio {html.escape(str(alerta.get('folio') or '—'))} · "
                    f"IVA {formatear_moneda(alerta.get('iva'))}"
                )
                st.caption(
                    f"Vence el {alerta['fecha_limite'].strftime('%d-%m-%Y')} "
                    f"({alerta['dias_restantes']} día(s)) · Acción: {alerta['accion']}"
                )

            with columna_2:
                st.markdown(badge_estado(alerta.get("estado", "")), unsafe_allow_html=True)

                if alerta.get("estado") in ("Pendiente", "Reenviada"):
                    if st.button("Revisar →", key=f"revisar_{alerta['id']}", use_container_width=True):
                        st.switch_page("pages/revision.py")


# =========================================================
# HU15: RESUMEN POR PERÍODO
# =========================================================

with vista_resumen:
    filas = [
        {
            "Período": nombre_periodo(fila["periodo"]),
            "Facturas": fila["facturas"],
            "IVA aprobado": formatear_moneda(fila["iva_aprobado"]),
            "IVA en revisión": formatear_moneda(fila["iva_en_revision"]),
            "IVA en riesgo": formatear_moneda(fila["iva_en_riesgo"]),
            "IVA vencido": formatear_moneda(fila["iva_vencido"]),
            "Plazo de uso": fila["fecha_limite"].strftime("%d-%m-%Y"),
            "Gasto sin crédito": formatear_moneda(fila["gasto_sin_credito"]),
        }
        for fila in resumen
    ]

    st.dataframe(filas, hide_index=True, use_container_width=True)
    st.caption(
        "«En riesgo»: facturas rechazadas que no se usarán si no se corrigen. "
        "«Vencido»: facturas no aprobadas que superaron el plazo de uso."
    )


# =========================================================
# HU16: EXPORTACIÓN
# =========================================================

with vista_exportar:
    periodos = [fila["periodo"] for fila in resumen]

    periodo = st.selectbox(
        "Período tributario",
        periodos,
        format_func=nombre_periodo,
    )

    filas_csv = filas_exportacion(rendiciones, periodo)

    if not filas_csv:
        st.info("No hay documentos aprobados en este período.", icon="📭")

    else:
        st.dataframe(filas_csv, hide_index=True, use_container_width=True)

        salida = io.StringIO()
        escritor = csv.DictWriter(salida, fieldnames=COLUMNAS_EXPORTACION, delimiter=";")
        escritor.writeheader()
        escritor.writerows(filas_csv)

        st.download_button(
            "⬇️ Descargar documentos aprobados (CSV)",
            data=salida.getvalue().encode("utf-8-sig"),
            file_name=f"pymegestiona_compras_{periodo}.csv",
            mime="text/csv",
        )


pie_pagina()
