from collections import Counter

import pandas as pd
import streamlit as st

from busqueda import asegurar_busqueda, limpiar
from resaltar import SQL_REQUIERE_HOJA, TEXTO_CONTROL, marcar_pendientes
from sqlite_db import MotorSQLite, leer_sql_df, ruta_base

st.set_page_config(page_title="Revisión de Pagos", page_icon="🧾", layout="wide")

ESTILO_PENDIENTE_HOJA = "background-color: rgba(255, 193, 7, 0.30)"
ESTILO_MARCADO_USUARIO = "background-color: rgba(56, 189, 248, 0.32)"
CUENTAS = {"Cuenta 33": "db_cuenta_33", "Cuenta 14": "db_cuenta_14"}
POR_PAGINA = 200
NOMBRES = {
    "fecha": "Fecha", "nro_deposito": "N° Depósito", "nombre": "Nombre Completo",
    "participante": "Participante", "monto": "Monto (Bs)", "hoja_de_ruta": "Hoja de Ruta",
    "programa_descripcion": "Descripción", "mes_declaracion": "Mes Declaración",
    "fecha_canje": "Fecha de Canje", "obs": "Observaciones",
}

st.markdown("""<style>
.block-container {padding-top: 3.5rem;}
[data-testid="stMetric"] {border: 1px solid rgba(31,58,95,.18); border-left: 5px solid #1F3A5F;
  border-radius: 6px; padding: 12px 16px;}
</style>""", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Preparando la base de datos...")
def conectar_db(db_name):
    engine = MotorSQLite(db_name)
    asegurar_busqueda(engine)
    return engine


@st.cache_data(show_spinner="Buscando...", max_entries=50)
def consultar(db_name, sql, params, version):
    """Guarda el resultado en memoria; `version` cambia si cambia el archivo .db."""
    with conectar_db(db_name).connect() as con:
        return leer_sql_df(sql, con, params)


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
    if not palabras:
        return []
    if len(palabras) == 1:
        return [palabras[0]]
    variantes = [" ".join(palabras)]
    for corte in range(1, len(palabras)):
        invertida = " ".join(palabras[corte:] + palabras[:corte])
        if invertida not in variantes:
            variantes.append(invertida)
    return variantes


def _coincide_exacto_fila(row, frase_limpia, palabras_objetivo):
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
        if "CI" in tokens:
            idx_ci = tokens.index("CI")
            tokens_nombre = tokens[:idx_ci]
        else:
            tokens_nombre = tokens

        if Counter(tokens_nombre) == objetivo_counter or Counter(tokens) == objetivo_counter:
            return True
    return False


st.sidebar.title("🧾 Revisión de Pagos")
st.sidebar.caption("Caja y Valores · Universidad Pedagógica")
modo = st.sidebar.radio("Sección", ["Consulta de pagos", "Verificar kardex"])
if modo == "Verificar kardex":
    from kardex import pantalla_verificar
    pantalla_verificar(conectar_db)
    st.stop()

nombre_cuenta = st.sidebar.radio("Cuenta", list(CUENTAS))
cuenta = CUENTAS[nombre_cuenta]
try:
    conectar_db(cuenta)
    version = __import__("os").path.getmtime(ruta_base(cuenta))
except Exception as e:
    st.error(f"No se pudo abrir la base {cuenta}.db: {e}")
    st.stop()

st.title(f"Consulta de pagos: {nombre_cuenta}")

with st.container(border=True):
    busqueda = st.text_input("Nombre, apellido o N° de depósito", placeholder="Ej: Juan Pérez o 15271987 (presione Enter)")
    c1, c2, c3 = st.columns(3)
    exacta = c1.checkbox("Búsqueda exacta", help="Nombre exacto (en cualquier orden de apellidos) o N° de depósito exacto.")
    sin_hoja = c1.checkbox("Solo sin Hoja de Ruta")
    tipo_monto = c2.selectbox("Filtrar por monto", ["Desactivado", "Monto exacto", "Rango"])
    if tipo_monto == "Monto exacto":
        monto = c2.number_input("Monto en Bs", value=0.0, step=10.0)
    elif tipo_monto == "Rango":
        a, b = c2.columns(2)
        monto_min = a.number_input("Mínimo Bs", value=0.0, step=50.0)
        monto_max = b.number_input("Máximo Bs", value=5000.0, step=50.0)
    por_fecha = c3.checkbox("Filtrar por fechas")
    if por_fecha:
        a, b = c3.columns(2)
        limites = dict(min_value=pd.Timestamp("2015-01-01").date(), max_value=pd.Timestamp("2030-12-31").date(), format="DD/MM/YYYY")
        desde = a.date_input("Desde", value=pd.Timestamp("2025-01-01").date(), **limites)
        hasta = b.date_input("Hasta", value=pd.Timestamp("2026-12-31").date(), **limites)

where, params = [], []
frase = limpiar(busqueda)
palabras = frase.split()
if palabras and exacta:
    conds = []
    for var in _variantes_orden_nombre(palabras):
        conds.append("(' ' || TRIM(COALESCE(busqueda, '')) || ' ') LIKE ?")
        params.append(f"% {var} %")
    if frase.isdigit():
        conds.append("nro_deposito IN (?, ?)")
        params += [frase, f"{frase}.0"]
    where.append("(" + " OR ".join(conds) + ")")
else:
    for p in palabras:
        where.append("(busqueda LIKE ? OR nro_deposito LIKE ?)")
        params += [f"%{p}%"] * 2
if sin_hoja:
    where.append(f"({SQL_REQUIERE_HOJA})")
if tipo_monto == "Monto exacto" and monto > 0:
    where.append("monto = ?")
    params.append(monto)
elif tipo_monto == "Rango":
    where.append("monto BETWEEN ? AND ?")
    params += [monto_min, monto_max]
if por_fecha:
    where.append("fecha >= ? AND fecha < ?")
    params += [str(desde), str(hasta + pd.Timedelta(days=1))]

filtro = ("WHERE " + " AND ".join(where)) if where else ""
params = tuple(params)
marcas = st.session_state.setdefault("depositos_marcados", set())

try:
    base = f"SELECT * FROM pagos {filtro} ORDER BY fecha DESC"
    if palabras and exacta:
        todo = consultar(cuenta, base, params, version)
        if not todo.empty:
            todo = todo[todo.apply(lambda r: _coincide_exacto_fila(r, frase, palabras), axis=1)]
        total = len(todo)
        suma = pd.to_numeric(todo["monto"], errors="coerce").sum()
        pendientes = int(marcar_pendientes(todo).sum()) if total else 0
    else:
        todo = None
        r = consultar(cuenta, f"SELECT COUNT(*) AS n, COALESCE(SUM(monto), 0) AS s FROM pagos {filtro}", params, version)
        total, suma = int(r.n[0]), float(r.s[0])
        extra = (filtro + " AND " if filtro else "WHERE ") + f"({SQL_REQUIERE_HOJA})"
        pendientes = int(consultar(cuenta, f"SELECT COUNT(*) AS n FROM pagos {extra}", params, version).n[0])

    m1, m2, m3 = st.columns(3)
    m1.metric("Monto total", f"{suma:,.2f} Bs")
    m2.metric("Registros encontrados", f"{total:,}")
    m3.metric("Faltan hoja de ruta", f"{pendientes:,}")

    if not total:
        st.info("Sin resultados. Revise la escritura o quite algún filtro.")
        st.stop()

    paginas = (total - 1) // POR_PAGINA + 1
    a, b, c = st.columns([1, 2, 1])
    pagina = a.number_input(f"Página (de {paginas:,})", 1, paginas, 1, key=f"pag_{cuenta}_{filtro}_{params}") if paginas > 1 else 1
    solo_marcados = b.checkbox("Mostrar solo marcados de esta página")
    if marcas and c.button(f"Limpiar marcas ({len(marcas)})"):
        marcas.clear()
        st.session_state["version_tabla"] = st.session_state.get("version_tabla", 0) + 1
        st.rerun()

    ini = (pagina - 1) * POR_PAGINA
    if todo is None:
        df = consultar(cuenta, f"{base} LIMIT {POR_PAGINA} OFFSET {ini}", params, version)
    else:
        df = todo.iloc[ini:ini + POR_PAGINA]
    df = df.drop(columns=["busqueda"], errors="ignore").reset_index(drop=True)
    mask = marcar_pendientes(df)
    df.insert(0, "Control", mask.map({True: TEXTO_CONTROL, False: ""}))
    df = df.rename(columns=NOMBRES)
    for col in NOMBRES.values():
        if col in df and col != "Monto (Bs)":
            df[col] = df[col].fillna("").astype(str)
    df["Monto (Bs)"] = pd.to_numeric(df["Monto (Bs)"], errors="coerce").fillna(0.0).map("{:,.2f}".format)
    df.insert(0, "Marcar", [_clave_fila(r) in marcas for _, r in df.iterrows()])
    if solo_marcados:
        df, mask = df[df.Marcar].reset_index(drop=True), mask[df.Marcar].reset_index(drop=True)

    editada = st.data_editor(
        _estilo_tabla(df, mask, marcas),
        column_config={"Marcar": st.column_config.CheckboxColumn(help="Resalta los depósitos ya revisados")},
        disabled=[x for x in df.columns if x != "Marcar"],
        use_container_width=True, height=520, hide_index=True,
        key=f"tabla_{cuenta}_{filtro}_{params}_{pagina}_{solo_marcados}_{st.session_state.get('version_tabla', 0)}",
    )
    nuevas = set(marcas)
    for _, r in editada.iterrows():
        (nuevas.add if r["Marcar"] else nuevas.discard)(_clave_fila(r))
    if nuevas != marcas:
        st.session_state["depositos_marcados"] = nuevas
        st.rerun()
    st.caption("Amarillo: falta hoja de ruta. Celeste: marcado por usted.")

    if st.checkbox("Preparar descarga de todos los resultados"):
        if total > 20000:
            st.warning("Son más de 20.000 registros. Agregue un filtro para descargarlos.")
        else:
            completo = todo if todo is not None else consultar(cuenta, base, params, version)
            csv = completo.drop(columns=["busqueda"], errors="ignore").rename(columns=NOMBRES)
            st.download_button("Descargar CSV (se abre en Excel)", csv.to_csv(index=False, sep=";").encode("utf-8-sig"), "pagos.csv", "text/csv")
except Exception as e:
    st.error(f"Error al leer los datos: {e}")
