import time
from datetime import date

import streamlit as st

from auth import (
    autenticar_usuario,
    cerrar_sesion,
    iniciar_sesion,
    inicializar_sesion,
    mostrar_sidebar_usuario,
    usuario_autenticado,
)
from database import (
    listar_rendiciones_control_fiscal,
    listar_rendiciones_usuario,
    resumen_rendiciones_empresa,
)
from fiscal import alertas_vencimiento, creditos_vencidos
from novedades import novedades_recientes
from ui import (
    aplicar_estilos,
    encabezado,
    formatear_fecha,
    formatear_moneda,
    kpis,
    marca_html,
    nav_activo_html,
    nav_seccion_html,
    ocultar_barra_lateral,
    pie_pagina,
    usuario_html,
)


# =========================================================
# CONFIGURACIÓN GLOBAL
# =========================================================

st.set_page_config(
    page_title="PymeGestiona",
    page_icon="📊",
    layout="wide",
    # "auto": abierta en el computador y cerrada en el celular.
    initial_sidebar_state="auto",
)

# Con st.navigation, app.py se ejecuta en cada página,
# por lo que los estilos quedan aplicados en todo el sistema.
aplicar_estilos()
inicializar_sesion()

# En el inicio de sesión no se muestra la barra lateral.
if not usuario_autenticado():
    ocultar_barra_lateral()


# =========================================================
# CONTROL DE INTENTOS DE INICIO DE SESIÓN
# =========================================================

MAX_INTENTOS_LOGIN = 5
SEGUNDOS_BLOQUEO_LOGIN = 300


def segundos_bloqueo_restantes() -> int:
    """
    Devuelve los segundos que faltan para desbloquear el login.
    """
    bloqueado_hasta = st.session_state.get("login_bloqueado_hasta", 0)
    return max(0, int(bloqueado_hasta - time.time()))


def registrar_intento_fallido() -> None:
    """
    Cuenta intentos fallidos y bloquea el formulario
    temporalmente al llegar al máximo.
    """
    intentos = st.session_state.get("login_intentos", 0) + 1
    st.session_state["login_intentos"] = intentos

    if intentos >= MAX_INTENTOS_LOGIN:
        st.session_state["login_bloqueado_hasta"] = (
            time.time() + SEGUNDOS_BLOQUEO_LOGIN
        )
        st.session_state["login_intentos"] = 0


# =========================================================
# INICIO DE SESIÓN
# =========================================================

def mostrar_login() -> None:
    """
    Formulario de acceso centrado, sin navegación interna.
    """
    _, centro, _ = st.columns([1, 1.6, 1])

    with centro:
        st.markdown("<div style='height:3rem'></div>", unsafe_allow_html=True)

        encabezado(
            "📊",
            "PymeGestiona",
            "Gestión y control de rendiciones de gastos para PYMEs.",
        )

        with st.container(border=True):
            with st.form("formulario_login"):
                st.markdown("#### 🔐 Iniciar sesión")

                correo = st.text_input(
                    "Correo electrónico",
                    placeholder="usuario@pymegestiona.cl",
                    max_chars=254,
                )

                password = st.text_input(
                    "Contraseña",
                    type="password",
                    placeholder="Ingresa tu contraseña",
                    max_chars=64,
                )

                ingresar = st.form_submit_button(
                    "Ingresar",
                    type="primary",
                    use_container_width=True,
                )

            restantes = segundos_bloqueo_restantes()

            if ingresar and restantes > 0:
                st.error(
                    "Demasiados intentos fallidos. Espera "
                    f"{restantes // 60 + 1} minuto(s) antes de "
                    "volver a intentarlo."
                )

            elif ingresar:
                if not correo.strip() or not password:
                    st.warning("Debes ingresar el correo y la contraseña.")

                else:
                    try:
                        usuario = autenticar_usuario(correo, password)

                        if usuario is None:
                            registrar_intento_fallido()
                            st.error("Correo o contraseña incorrectos.")

                        else:
                            st.session_state["login_intentos"] = 0
                            iniciar_sesion(usuario)
                            st.rerun()

                    except Exception:
                        st.error(
                            "No fue posible validar el inicio de sesión. "
                            "Inténtalo nuevamente."
                        )

        with st.expander("Credenciales demostrativas"):
            st.markdown(
                """
                **Trabajador:** `trabajador@pymegestiona.cl` · `Demo1234!`

                **Administrador:** `admin@pymegestiona.cl` · `Admin1234!`

                Estas cuentas contienen exclusivamente datos demostrativos.
                """
            )

        st.caption("Prototipo académico desplegado en la nube · INACAP")


# =========================================================
# PANEL PRINCIPAL
# =========================================================

def mostrar_inicio() -> None:
    """
    Panel principal según el rol activo.
    """
    mostrar_sidebar_usuario()

    nombre = st.session_state["nombre"]
    rol = st.session_state["rol"]

    encabezado(
        "👋",
        f"Hola, {nombre.split()[0] if nombre else 'usuario'}",
        "Panel del trabajador" if rol == "trabajador" else "Panel administrativo",
    )

    if rol == "trabajador":
        mostrar_panel_trabajador()

    elif rol == "administrador":
        mostrar_panel_administrador()

    pie_pagina()


def mostrar_panel_trabajador() -> None:
    # Acción principal primero: es lo que el trabajador viene a hacer.
    if st.button(
        "➕ Registrar un gasto",
        type="primary",
        use_container_width=True,
        help="Saca una foto a la boleta o factura y envíala a revisión.",
    ):
        st.switch_page("pages/nueva_rendicion.py")

    try:
        rendiciones = listar_rendiciones_usuario(
            empresa_id=st.session_state["empresa_id"],
            usuario_id=st.session_state["usuario_id"],
        )

        estados = [rendicion["estado"] for rendicion in rendiciones]
        por_corregir = estados.count("Rechazada")

        if por_corregir:
            with st.container(border=True):
                st.markdown(
                    f"**✏️ Tienes {por_corregir} rendición(es) por corregir.** "
                    "El administrador te indicó qué cambiar."
                )

                if st.button("Corregir ahora", icon="✏️", use_container_width=True):
                    st.session_state["mis_filtro_estado"] = "Rechazada"
                    st.switch_page("pages/mis_rendiciones.py")

        kpis(
            [
                ("En revisión", estados.count("Pendiente") + estados.count("Reenviada")),
                ("Aprobadas", estados.count("Aprobada"), "", "verde"),
                ("Por corregir", por_corregir, "", "ambar" if por_corregir else ""),
            ]
        )

        mostrar_novedades(rendiciones)

    except Exception:
        st.warning("No fue posible cargar el resumen de tus rendiciones.")

    st.write("")

    if st.button("📋 Ver todas mis rendiciones", use_container_width=True):
        st.switch_page("pages/mis_rendiciones.py")


def mostrar_novedades(rendiciones: list) -> None:
    """
    HU12: avisa al trabajador el resultado de sus rendiciones
    revisadas en los últimos días.
    """
    novedades = novedades_recientes(rendiciones)

    if not novedades:
        return

    with st.container(border=True):
        st.markdown(f"#### 🔔 Novedades ({len(novedades)})")

        for rendicion in novedades[:5]:
            fecha = formatear_fecha(rendicion.get("fecha_revision"))
            proveedor = rendicion.get("proveedor") or "Proveedor"
            folio = rendicion.get("folio") or "—"

            if rendicion["estado"] == "Aprobada":
                st.success(
                    f"Rendición #{rendicion['id']} ({proveedor}, folio {folio}) "
                    f"fue **aprobada** el {fecha}.",
                    icon="✅",
                )

            else:
                st.error(
                    f"Rendición #{rendicion['id']} ({proveedor}, folio {folio}) "
                    f"fue **rechazada** el {fecha}. Motivo: "
                    f"{rendicion.get('motivo_rechazo') or 'sin detalle'}.",
                    icon="❌",
                )


def mostrar_panel_administrador() -> None:
    por_revisar, alto_riesgo, monto_aprobado = [], [], 0.0
    por_vencer, vencidas = [], []

    try:
        rendiciones = resumen_rendiciones_empresa(
            empresa_id=st.session_state["empresa_id"],
        )

        por_revisar = [
            r for r in rendiciones if r["estado"] in ["Pendiente", "Reenviada"]
        ]
        alto_riesgo = [r for r in por_revisar if r.get("nivel_riesgo") == "Alto"]
        monto_aprobado = sum(
            float(r["monto_total"] or 0)
            for r in rendiciones
            if r["estado"] == "Aprobada"
        )

    except Exception:
        st.warning("No fue posible cargar el resumen de la empresa.")

    try:
        datos_fiscales = listar_rendiciones_control_fiscal(
            empresa_id=st.session_state["empresa_id"],
        )
        por_vencer = alertas_vencimiento(datos_fiscales, date.today())
        vencidas = creditos_vencidos(datos_fiscales, date.today())

    except Exception:
        pass

    # Tareas pendientes primero, cada una con su botón de acción.
    st.markdown("##### Tareas de hoy")
    tarea_1, tarea_2 = st.columns(2)

    with tarea_1:
        with st.container(border=True):
            if por_revisar:
                st.markdown(f"#### 📥 {len(por_revisar)} rendición(es) por revisar")
                st.caption(
                    f"{len(alto_riesgo)} con riesgo alto. Las más antiguas aparecen primero."
                    if alto_riesgo else "Las más antiguas aparecen primero."
                )

                if st.button("Revisar ahora", type="primary", use_container_width=True):
                    st.switch_page("pages/revision.py")

            else:
                st.markdown("#### ✅ Estás al día")
                st.caption("No hay rendiciones esperando tu decisión.")

    with tarea_2:
        with st.container(border=True):
            if por_vencer or vencidas:
                st.markdown(f"#### ⏰ {len(por_vencer)} factura(s) por vencer")
                st.caption(
                    f"{len(vencidas)} ya vencida(s). El IVA de una factura vencida "
                    "no se puede usar como crédito."
                )
                tipo = "primary" if por_vencer else "secondary"

            else:
                st.markdown("#### 🧮 Crédito fiscal al día")
                st.caption("No hay facturas por vencer en los próximos 30 días.")
                tipo = "secondary"

            if st.button("Ver control fiscal", type=tipo, use_container_width=True):
                st.switch_page("pages/control_fiscal.py")

    st.write("")
    st.markdown("##### Resumen")

    kpis(
        [
            ("Por revisar", len(por_revisar)),
            ("Riesgo alto por revisar", len(alto_riesgo), "", "ambar" if alto_riesgo else ""),
            ("Por vencer", len(por_vencer), "facturas en 30 días", "ambar" if por_vencer else ""),
            ("Monto aprobado", formatear_moneda(monto_aprobado), "", "verde"),
        ]
    )

    st.write("")
    st.page_link(
        "pages/trazabilidad.py",
        label="Ver trazabilidad: quién hizo qué y cuándo",
        icon="🔎",
    )


# =========================================================
# BARRA LATERAL
# =========================================================

def mostrar_barra_lateral(secciones: dict, pagina_actual) -> None:
    """
    Marca, tarjeta del usuario, menú por secciones con la página
    activa destacada y botón para cerrar sesión.
    """
    with st.sidebar:
        st.markdown(
            marca_html()
            + usuario_html(st.session_state.get("nombre"), st.session_state.get("rol")),
            unsafe_allow_html=True,
        )

        for seccion, paginas in secciones.items():
            st.markdown(nav_seccion_html(seccion), unsafe_allow_html=True)

            for pagina in paginas:
                if pagina.title == pagina_actual.title:
                    st.markdown(nav_activo_html(pagina.icon, pagina.title), unsafe_allow_html=True)

                else:
                    st.page_link(pagina, label=pagina.title, icon=pagina.icon)

        st.divider()

        if st.button("Cerrar sesión", icon="🚪", use_container_width=True):
            cerrar_sesion()


def barra_navegacion_trabajador(paginas: list, pagina_actual) -> None:
    """
    Menú horizontal siempre visible para el trabajador. En el celular
    la barra lateral queda escondida, así que esta es su navegación.
    """
    etiquetas = {
        "Inicio": "🏠 Inicio",
        "Nueva rendición": "➕ Registrar",
        "Mis rendiciones": "📋 Mis rendiciones",
    }
    por_titulo = {pagina.title: pagina for pagina in paginas}

    elegido = st.segmented_control(
        "Navegación",
        options=list(por_titulo),
        format_func=lambda titulo: etiquetas.get(titulo, titulo),
        default=pagina_actual.title,
        key=f"nav_trabajador_{pagina_actual.title}",
        label_visibility="collapsed",
    )

    if elegido and elegido != pagina_actual.title:
        st.switch_page(por_titulo[elegido])


# =========================================================
# DEFINICIÓN DE PÁGINAS
# =========================================================

pagina_login = st.Page(mostrar_login, title="Iniciar sesión", icon="🔐", default=True)
pagina_inicio = st.Page(mostrar_inicio, title="Inicio", icon="🏠", default=True)
pagina_nueva_rendicion = st.Page("pages/nueva_rendicion.py", title="Nueva rendición", icon="🧾")
pagina_mis_rendiciones = st.Page("pages/mis_rendiciones.py", title="Mis rendiciones", icon="📋")
pagina_revision = st.Page("pages/revision.py", title="Revisión administrativa", icon="✅")
pagina_trazabilidad = st.Page("pages/trazabilidad.py", title="Trazabilidad", icon="🔎")
pagina_control_fiscal = st.Page("pages/control_fiscal.py", title="Control fiscal", icon="🧮")


# =========================================================
# NAVEGACIÓN DINÁMICA SEGÚN ROL
# =========================================================

if not usuario_autenticado():
    navegacion = st.navigation([pagina_login], position="hidden")

else:
    rol_actual = st.session_state.get("rol")

    if rol_actual == "trabajador":
        paginas_disponibles = {
            "General": [pagina_inicio],
            "Rendiciones": [pagina_nueva_rendicion, pagina_mis_rendiciones],
        }

    elif rol_actual == "administrador":
        paginas_disponibles = {
            "General": [pagina_inicio],
            "Administración": [pagina_revision, pagina_trazabilidad, pagina_control_fiscal],
        }

    else:
        st.error("La cuenta no tiene un rol válido configurado.")

        if st.button("Cerrar sesión", use_container_width=True):
            cerrar_sesion()

        st.stop()

    # El menú propio reemplaza al de Streamlit para poder darle estilo.
    navegacion = st.navigation(paginas_disponibles, position="hidden")
    mostrar_barra_lateral(paginas_disponibles, navegacion)

    if rol_actual == "trabajador":
        barra_navegacion_trabajador(
            [pagina for grupo in paginas_disponibles.values() for pagina in grupo],
            navegacion,
        )


navegacion.run()