import os
from collections import Counter

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from busqueda import asegurar_busqueda, limpiar
from resaltar import SQL_REQUIERE_HOJA, TEXTO_CONTROL, marcar_pendientes

# Configuración de la página (DEBE SER LO PRIMERO)
st.set_page_config(page_title="Sistema de Revisión de Pagos", layout="wide")

# Directorio base donde se encuentran las bases de datos
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ESTILO_PENDIENTE_HOJA = "background-color: rgba(255, 193, 7, 0.30)"
ESTILO_MARCADO_USUARIO = "background-color: rgba(56, 189, 248, 0.32)"

st.markdown("""
    <style>
    html, body, [class*="css"] {
        font-family: "Source Sans Pro", "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif !important;
    }
    </style>
""", unsafe_allow_html=True)


@st.cache_resource
def conectar_db(db_name):
    db_path = os.path.join(BASE_DIR, f"{db_name}.db")
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool
    )
    asegurar_busqueda(engine)  # prepara la búsqueda sin tildes (la primera vez tarda unos segundos)
    return engine


def _clave_fila(row):
    return (
        str(row.get("Fecha") or ""),
        str(row.get("N° Depósito") or ""),
        str(row.get("Nombre Completo") or ""),
        str(row.get("Monto (Bs)") or ""),
    )


def _estilo_tabla(df, mask_pend, claves_marcadas):
    def _aplicar_fila(fila):
        estilos = []
        pend = bool(mask_pend.loc[fila.name])
        marcado = _clave_fila(fila) in claves_marcadas
        for col in df.columns:
            if col == "Marcar":
                estilos.append(ESTILO_MARCADO_USUARIO if marcado else "")
            elif marcado:
                estilos.append(ESTILO_MARCADO_USUARIO)
            elif pend:
                estilos.append(ESTILO_PENDIENTE_HOJA)
            else:
                estilos.append("")
        return estilos

    return df.style.apply(_aplicar_fila, axis=1)


def _variantes_orden_nombre(palabras):
    """Genera las variantes de orden normal e invertido (Nombre(s) <-> Apellidos)."""
    if not palabras:
        return []
    if len(palabras) == 1:
        return [palabras[0]]
    variantes = [" ".join(palabras)]
    # Rotaciones de bloque (ej. [JUAN, QUISPE, QUISPE] -> [QUISPE, QUISPE, JUAN] y [QUISPE, JUAN, QUISPE])
    for corte in range(1, len(palabras)):
        invertida = " ".join(palabras[corte:] + palabras[:corte])
        if invertida not in variantes:
            variantes.append(invertida)
    return variantes


def _coincide_exacto_fila(row, frase_limpia, palabras_objetivo):
    """Verifica que el N° de depósito sea exacto o que el nombre completo coincida
    exactamente en palabras (en orden normal o invertido, sin nombres extra)."""
    if frase_limpia.isdigit():
        nro = str(row.get("nro_deposito") or "").strip()
        if nro.endswith(".0"):
            nro = nro[:-2]
        if nro == frase_limpia:
            return True

    objetivo_counter = Counter(palabras_objetivo)
    for campo in ("nombre", "participante"):
        val = limpiar(row.get(campo) or "")
        if not val:
            continue
        tokens = val.split()
        # Quitamos posibles terminaciones de CI al final si el texto tiene formato "NOMBRE CI 1234567 LP"
        if "CI" in tokens:
            idx_ci = tokens.index("CI")
            tokens_nombre = tokens[:idx_ci]
        else:
            tokens_nombre = tokens

        if Counter(tokens_nombre) == objetivo_counter or Counter(tokens) == objetivo_counter:
            return True
    return False


# --- BARRA LATERAL ---
st.sidebar.title("Revisión de Pagos")
st.sidebar.markdown("---")

modo = st.sidebar.radio("Modo", ["Consulta de pagos", "Verificar kardex"])
if modo == "Verificar kardex":
    from kardex import pantalla_verificar
    pantalla_verificar(conectar_db)
    st.stop()

cuenta_seleccionada = st.sidebar.selectbox(
    "Seleccione la Cuenta a Revisar:",
    ["db_cuenta_33", "db_cuenta_14"]
)

try:
    engine = conectar_db(cuenta_seleccionada)
except Exception as e:
    st.error(f"Error al conectar con la base de datos local: {e}")
    st.stop()

# Encabezado principal
nombre_cuenta_visible = "Cuenta 33" if "33" in cuenta_seleccionada else "Cuenta 14"
st.title(f"Consulta de Pagos - {nombre_cuenta_visible}")
st.markdown("Escriba los criterios de búsqueda y presione **Enter** para filtrar los datos.")

# --- SECCIÓN DE FILTROS COMPACTA ---
st.markdown("### Búsqueda y Filtros")

col_busq, col_monto, col_fecha = st.columns([2, 1.3, 1.3])

with col_busq:
    busqueda = st.text_input(
        "Nombre, apellido o N° de depósito (Presione Enter):",
        placeholder="Ej: Juan Pérez o 15271987"
    )
    c_opt1, c_opt2 = st.columns(2)
    with c_opt1:
        busqueda_exacta = st.checkbox(
            "Búsqueda exacta",
            help="Encuentra el nombre exacto (en orden normal o apellidos primero, ej. JUAN QUISPE QUISPE o QUISPE QUISPE JUAN) o el N° de depósito exacto."
        )
    with c_opt2:
        solo_sin_hoja = st.checkbox("Solo sin Hoja de Ruta")

with col_monto:
    tipo_filtro_monto = st.selectbox(
        "Filtrar por Monto:",
        ["Desactivado", "Monto Exacto", "Rango (Mín - Máx)"]
    )
    monto_buscado = 0.0
    monto_min, monto_max = 0.0, 0.0
    if tipo_filtro_monto == "Monto Exacto":
        monto_buscado = st.number_input("Monto exacto en Bs:", value=0.0, step=10.0)
    elif tipo_filtro_monto == "Rango (Mín - Máx)":
        col_min, col_max = st.columns(2)
        with col_min:
            monto_min = st.number_input("Mínimo Bs:", value=0.0, step=50.0)
        with col_max:
            monto_max = st.number_input("Máximo Bs:", value=5000.0, step=50.0)

with col_fecha:
    st.markdown("<div style='padding-top: 4px;'></div>", unsafe_allow_html=True)
    filtrar_fecha = st.checkbox("Filtrar por fechas")
    fecha_inicio = pd.to_datetime("2025-01-01").date()
    fecha_fin = pd.to_datetime("2026-12-31").date()
    if filtrar_fecha:
        d1, d2 = st.columns(2)
        with d1:
            fecha_inicio = st.date_input(
                "Desde:",
                value=fecha_inicio,
                min_value=pd.to_datetime("2015-01-01").date(),
                max_value=pd.to_datetime("2030-12-31").date()
            )
        with d2:
            fecha_fin = st.date_input(
                "Hasta:",
                value=fecha_fin,
                min_value=pd.to_datetime("2015-01-01").date(),
                max_value=pd.to_datetime("2030-12-31").date()
            )

st.markdown("---")

# --- CONSTRUCCIÓN DINÁMICA DE LA CONSULTA SQL ---
where_clauses = []
params = []

frase_limpia = " ".join(limpiar(busqueda).split())
palabras = frase_limpia.split()  # sin tildes ni mayúsculas
usar_filtro_exacto_memoria = False

if palabras:
    if busqueda_exacta:
        usar_filtro_exacto_memoria = True
        variantes = _variantes_orden_nombre(palabras)
        cond_exacta = []
        for var in variantes:
            cond_exacta.append("(' ' || TRIM(COALESCE(busqueda, '')) || ' ') LIKE ?")
            params.append(f"% {var} %")
        if frase_limpia.isdigit():
            cond_exacta.append("(nro_deposito = ? OR nro_deposito = ?)")
            params.extend([frase_limpia, f"{frase_limpia}.0"])
        where_clauses.append("(" + " OR ".join(cond_exacta) + ")")
    else:
        condiciones_palabras = []
        for p in palabras:
            condiciones_palabras.append("(busqueda LIKE ? OR nro_deposito LIKE ?)")
            params.extend([f"%{p}%", f"%{p}%"])
        where_clauses.append("(" + " AND ".join(condiciones_palabras) + ")")

if solo_sin_hoja:
    where_clauses.append(SQL_REQUIERE_HOJA)  # no cuenta pagos CPT ni con nombre en Participante

if tipo_filtro_monto == "Monto Exacto" and monto_buscado > 0:
    where_clauses.append("monto = ?")
    params.append(monto_buscado)
elif tipo_filtro_monto == "Rango (Mín - Máx)":
    where_clauses.append("monto BETWEEN ? AND ?")
    params.extend([monto_min, monto_max])

if filtrar_fecha:
    where_clauses.append("fecha BETWEEN ? AND ?")
    params.extend([str(fecha_inicio), str(fecha_fin)])

where_sql = ""
if where_clauses:
    where_sql = "WHERE " + " AND ".join(where_clauses)

if "depositos_marcados" not in st.session_state:
    st.session_state["depositos_marcados"] = set()

# --- RESULTADOS ---
with st.container():
    try:
        with engine.connect() as conn:
            if usar_filtro_exacto_memoria:
                query_candidatos = f"SELECT * FROM pagos {where_sql}"
                df_cand = pd.read_sql(query_candidatos, con=conn, params=tuple(params) if params else None)
                if not df_cand.empty:
                    mask_exacto = df_cand.apply(
                        lambda r: _coincide_exacto_fila(r, frase_limpia, palabras), axis=1
                    )
                    df_filtrado = df_cand[mask_exacto].copy()
                else:
                    df_filtrado = df_cand

                total_registros = len(df_filtrado)
                monto_global = float(pd.to_numeric(df_filtrado["monto"], errors="coerce").fillna(0.0).sum()) if total_registros > 0 else 0.0
                total_pend = int(marcar_pendientes(df_filtrado).sum()) if total_registros > 0 else 0
                df = df_filtrado.head(500).copy()
            else:
                query_total = f"SELECT COUNT(*) AS total_registros, SUM(monto) AS total_monto FROM pagos {where_sql}"
                query_tabla = f"SELECT * FROM pagos {where_sql} LIMIT 500"
                where_pend = (where_sql + " AND " if where_sql else "WHERE ") + SQL_REQUIERE_HOJA
                query_pend = f"SELECT COUNT(*) FROM pagos {where_pend}"

                df_totales = pd.read_sql(query_total, con=conn, params=tuple(params) if params else None)
                total_registros = int(df_totales["total_registros"].iloc[0]) if not df_totales.empty and pd.notna(df_totales["total_registros"].iloc[0]) else 0
                monto_global = float(df_totales["total_monto"].iloc[0]) if not df_totales.empty and pd.notna(df_totales["total_monto"].iloc[0]) else 0.0

                df_pend = pd.read_sql(query_pend, con=conn, params=tuple(params) if params else None)
                total_pend = int(df_pend.iloc[0, 0])

                df = pd.read_sql(query_tabla, con=conn, params=tuple(params) if params else None) if total_registros > 0 else pd.DataFrame()

            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric(label="Monto Total General Acumulado", value=f"{monto_global:,.2f} Bs")
            with c2:
                texto_registros = f"{total_registros:,} (Mostrando primeros 500)" if total_registros > 500 else f"{total_registros:,}"
                st.metric(label="Registros Coincidentes", value=texto_registros)
            with c3:
                st.metric(label="📄 Faltan Hoja de Ruta", value=f"{total_pend:,}")

            st.markdown("#### Detalle de Transacciones")

            if total_registros > 0:
                df = df.drop(columns=["busqueda"], errors="ignore")
                mask_pend = marcar_pendientes(df)
                df.insert(0, "Control", mask_pend.map({True: TEXTO_CONTROL, False: ""}))

                df = df.rename(columns={
                    "fecha": "Fecha",
                    "nro_deposito": "N° Depósito",
                    "nombre": "Nombre Completo",
                    "participante": "Participante",
                    "monto": "Monto (Bs)",
                    "hoja_de_ruta": "Hoja de Ruta",
                    "programa_descripcion": "Descripción",
                    "mes_declaracion": "Mes Declaración",
                    "fecha_canje": "Fecha de Canje",
                    "obs": "Observaciones"
                })

                df_editable = df.copy()
                for col_txt in ["Fecha", "N° Depósito", "Nombre Completo", "Participante",
                                "Hoja de Ruta", "Descripción", "Mes Declaración", "Fecha de Canje", "Observaciones"]:
                    df_editable[col_txt] = df_editable[col_txt].fillna("").astype(str)
                df_editable["Monto (Bs)"] = pd.to_numeric(df_editable["Monto (Bs)"], errors="coerce").fillna(0.0).map(lambda x: f"{x:,.2f}")

                claves_marcadas = st.session_state["depositos_marcados"]
                df_editable.insert(0, "Marcar", [_clave_fila(r) in claves_marcadas for _, r in df_editable.iterrows()])

                col_modo_vis, col_limpiar = st.columns([2, 1])
                with col_modo_vis:
                    solo_marcados = st.checkbox("Mostrar solo depósitos marcados", value=False)
                with col_limpiar:
                    if claves_marcadas and st.button("Limpiar marcas"):
                        st.session_state["depositos_marcados"] = set()
                        st.rerun()

                if solo_marcados:
                    df_mostrar = df_editable[df_editable["Marcar"]].reset_index(drop=True)
                    mask_mostrar = pd.Series(False, index=df_mostrar.index)
                else:
                    df_mostrar = df_editable.reset_index(drop=True)
                    mask_mostrar = mask_pend.reset_index(drop=True)

                cols_deshabilitadas = [c for c in df_mostrar.columns if c != "Marcar"]
                editada = st.data_editor(
                    _estilo_tabla(df_mostrar, mask_mostrar, claves_marcadas),
                    column_config={
                        "Marcar": st.column_config.CheckboxColumn("Marcar", help="Marca o resalta depósitos para identificar cuáles faltan o ya están revisados")
                    },
                    disabled=cols_deshabilitadas,
                    use_container_width=True,
                    height=500,
                    hide_index=True,
                    key=f"tabla_pagos_{cuenta_seleccionada}_{solo_marcados}_{len(df_mostrar)}"
                )

                # Sincronizar marcas seleccionadas por el usuario
                nuevas_marcas = set(claves_marcadas)
                for _, r_ed in editada.iterrows():
                    k = _clave_fila(r_ed)
                    if bool(r_ed["Marcar"]):
                        nuevas_marcas.add(k)
                    else:
                        nuevas_marcas.discard(k)
                if nuevas_marcas != claves_marcadas:
                    st.session_state["depositos_marcados"] = nuevas_marcas
                    st.rerun()

                if st.session_state["depositos_marcados"]:
                    st.caption(f"🔵 Depósitos marcados manualmente: {len(st.session_state['depositos_marcados'])}")
            else:
                st.info("No hay transacciones registradas o ningún elemento coincide con el filtro aplicado.")

    except Exception as e:
        st.error(f"Error al realizar la lectura: {e}")