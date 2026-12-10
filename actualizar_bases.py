"""
App de Actualización y Generación de Bases SQLite (Cuenta 33, Cuenta 14 y Pagos CPT).

Ejecutar desde la carpeta del proyecto:
    streamlit run actualizar_bases.py
"""
import os
import re
import sqlite3
import tempfile
import unicodedata
from datetime import datetime

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Actualizador de Bases SQLite", layout="wide")


# ==============================================================================
# UTILIDADES DE LIMPIEZA Y NORMALIZACIÓN
# ==============================================================================

def limpiar_texto(texto):
    if texto is None:
        return ""
    s = str(texto).strip()
    if s.lower() in ("none", "nan", "nat", "null"):
        return ""
    t = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9]+", " ", t.upper()).strip()


def norm_encabezado(texto):
    return limpiar_texto(texto).replace(" ", "")


def txt_limpio(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    if not s or s.lower() in ("none", "nan", "nat", "null"):
        return None
    return s


def norm_nro(v):
    s = txt_limpio(v)
    if not s:
        return None
    s = re.sub(r"\.0$", "", s.strip())
    solo_digitos = re.sub(r"\D", "", s)
    return solo_digitos if solo_digitos else s.upper()


def fecha_iso(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)):
        try:
            if 1 <= float(v) <= 200000:
                base = pd.Timestamp("1899-12-30")
                return (base + pd.to_timedelta(float(v), unit="D")).strftime("%Y-%m-%d")
        except Exception:
            pass
    s = str(v).strip()
    if not s or s.lower() in ("none", "nan", "nat", "null"):
        return None
    s_clean = re.sub(r"\.0$", "", s)
    if re.fullmatch(r"\d{4,6}", s_clean):
        try:
            val_num = float(s_clean)
            if 1 <= val_num <= 200000:
                base = pd.Timestamp("1899-12-30")
                return (base + pd.to_timedelta(val_num, unit="D")).strftime("%Y-%m-%d")
        except Exception:
            pass
    s_norm = re.sub(r"[.-]", "/", s_clean)
    if re.match(r"^\d{4}/\d{1,2}/\d{1,2}", s_norm):
        d = pd.to_datetime(s_norm[:10], format="%Y/%m/%d", errors="coerce")
        if not pd.isna(d):
            return d.strftime("%Y-%m-%d")
    d = pd.to_datetime(s_norm, dayfirst=True, errors="coerce")
    if pd.isna(d):
        d = pd.to_datetime(s_norm, errors="coerce")
    return None if pd.isna(d) else d.strftime("%Y-%m-%d")


def monto_num(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip().replace("Bs", "").replace("bs", "").strip()
    if not s or s.lower() in ("none", "nan", "null"):
        return None
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def fmt_monto(val):
    if val is None or pd.isna(val):
        return ""
    num = round(float(val), 2)
    if num.is_integer():
        return f"{int(num):,}"
    return f"{num:,.2f}".rstrip("0").rstrip(".")


def clave_registro_cuenta(fecha, nro, monto):
    f = fecha or ""
    n = nro or ""
    m = f"{monto:.2f}" if monto is not None else ""
    return (f, n, m)


def clave_registro_cpt(fecha, tra, seg, monto):
    f = fecha or ""
    t = tra or ""
    s = seg or ""
    m = f"{monto:.2f}" if monto is not None else ""
    return (f, t, s, m)


# ==============================================================================
# MAPEO DE COLUMNAS DE EXCEL (CUENTAS 14/33 Y CPT)
# ==============================================================================

ALIAS_CUENTAS = {
    "FECHA": "fecha",
    "FECHADEPAGO": "fecha",
    "FECHADEPOSITO": "fecha",
    "N": "fecha",
    "NO": "fecha",
    "NDEDEPOSITO": "nro_deposito",
    "NDEPOSITO": "nro_deposito",
    "NODEPOSITO": "nro_deposito",
    "NUMERODEPOSITO": "nro_deposito",
    "NRODEPOSITO": "nro_deposito",
    "NRODEDEPOSITO": "nro_deposito",
    "NUMERODEDEPOSITO": "nro_deposito",
    "DEPOSITO": "nro_deposito",
    "NOMBRE": "nombre",
    "NOMBREYAPELLIDO": "nombre",
    "NOMBRECOMPLETO": "nombre",
    "PARTICIPANTE": "participante",
    "CTAORIGEN": "participante",
    "CUENTAORIGEN": "participante",
    "MONTO": "monto",
    "IMPORTE": "monto",
    "HOJADERUTA": "hoja_de_ruta",
    "HOJARUTA": "hoja_de_ruta",
    "HR": "hoja_de_ruta",
    "PROGRAMADESCRIPCION": "programa_descripcion",
    "DESCRIPCION": "programa_descripcion",
    "PROGRAMA": "programa_descripcion",
    "MESDECLARACION": "mes_declaracion",
    "MESDEDECLARACION": "mes_declaracion",
    "FECHADECANJE": "fecha_canje",
    "FECHACANJE": "fecha_canje",
    "OBS": "obs",
    "OBSERVACION": "obs",
    "OBSERVACIONES": "obs",
}

COLS_CUENTAS = [
    "fecha", "nro_deposito", "nombre", "participante", "monto",
    "hoja_de_ruta", "programa_descripcion", "mes_declaracion",
    "fecha_canje", "obs"
]

ETIQUETAS_CUENTAS = {
    "fecha": "Fecha",
    "nro_deposito": "N° Depósito",
    "nombre": "Nombre",
    "participante": "Participante / Cta Origen",
    "monto": "Monto (Bs)",
    "hoja_de_ruta": "Hoja de Ruta",
    "programa_descripcion": "Descripción / Programa",
    "mes_declaracion": "Mes Declaración",
    "fecha_canje": "Fecha de Canje",
    "obs": "Observaciones",
}

ALIAS_CPT = {
    "FECHADEPAGO": "fecha",
    "FECHA": "fecha",
    "DESCRIPCION": "descripcion",
    "METODOPAGO": "metodo",
    "METODODEPAGO": "metodo",
    "CANALPAGO": "canal",
    "CANALDEPAGO": "canal",
    "CODIGOSEGUIMIENTO": "codigo_seguimiento",
    "CODIGODESEGUIMIENTO": "codigo_seguimiento",
    "CODIGOTRANSACCION": "codigo_transaccion",
    "CODIGODETRANSACCION": "codigo_transaccion",
    "NOMBRE": "nombre",
    "MONTO": "monto",
    "PROGRAMA": "programa",
    "SEDEESFM": "sede",
    "SEDE": "sede",
    "DEPARTAMENTO": "departamento",
}

COLS_CPT = [
    "fecha", "descripcion", "metodo", "canal", "codigo_seguimiento",
    "codigo_transaccion", "nombre", "monto", "programa", "sede", "departamento"
]

ETIQUETAS_CPT = {
    "fecha": "Fecha",
    "descripcion": "Descripción",
    "metodo": "Método Pago",
    "canal": "Canal Pago",
    "codigo_seguimiento": "Cód. Seguimiento",
    "codigo_transaccion": "Cód. Transacción",
    "nombre": "Nombre",
    "monto": "Monto (Bs)",
    "programa": "Programa",
    "sede": "Sede ESFM",
    "departamento": "Departamento",
}


# ==============================================================================
# LECTURA DE ARCHIVOS EXCEL Y BASES SQLITE EXISTENTES
# ==============================================================================

def leer_excels_cuentas(archivos_excel, leer_todas_hojas=True):
    filas = []
    avisos = []
    for archivo in archivos_excel:
        xls = pd.ExcelFile(archivo, engine="openpyxl")
        hojas = xls.sheet_names if leer_todas_hojas else xls.sheet_names[:1]
        for h in hojas:
            df_raw = xls.parse(h, header=None, dtype=object)
            fila_enc = None
            destino = {}
            for i in range(min(25, len(df_raw))):
                temp_dest = {}
                for j, c in enumerate(df_raw.iloc[i]):
                    if txt_limpio(c):
                        campo = ALIAS_CUENTAS.get(norm_encabezado(c))
                        if campo and campo not in temp_dest.values():
                            temp_dest[j] = campo
                campos_hallados = set(temp_dest.values())
                if "monto" in campos_hallados and ("nro_deposito" in campos_hallados or "fecha" in campos_hallados):
                    fila_enc = i
                    destino = temp_dest
                    break
            if fila_enc is None:
                muestra_enc = []
                for i in range(min(5, len(df_raw))):
                    vals = [str(x).strip() for x in df_raw.iloc[i] if txt_limpio(x)]
                    if vals:
                        muestra_enc.append(f"fila {i+1}: {vals[:8]}")
                avisos.append(
                    f"⚠️ {archivo.name} (hoja '{h}'): no se reconocieron encabezados de Cuenta. "
                    f"Visto -> {' | '.join(muestra_enc) if muestra_enc else 'hoja vacía'}"
                )
                continue

            if "monto" not in destino.values():
                avisos.append(f"⚠️ {archivo.name} (hoja '{h}'): falta columna de Monto.")
                continue

            # Respaldo: si no se detectó columna de fecha, probar la primera columna con fechas válidas
            if "fecha" not in destino.values() and len(df_raw.columns) > 0:
                muestra_col0 = df_raw.iloc[fila_enc + 1 : fila_enc + 30, 0]
                validas_col0 = sum(1 for v in muestra_col0 if fecha_iso(v) is not None)
                if validas_col0 >= 2:
                    destino[0] = "fecha"

            mapeo_legible = {
                campo: str(df_raw.iloc[fila_enc, col_idx]).strip()
                for col_idx, campo in destino.items()
            }
            col_fecha_idx = next((j for j, c in destino.items() if c == "fecha"), None)
            muestra_col_fecha = []
            if col_fecha_idx is not None:
                for val_c in df_raw.iloc[fila_enc + 1 : fila_enc + 8, col_fecha_idx]:
                    muestra_col_fecha.append(repr(val_c))

            datos = df_raw.iloc[fila_enc + 1:]
            cont_hoja = 0
            vacios_fecha = 0
            no_parseados_fecha = []
            for idx, row in datos.iterrows():
                r = {campo: row[j] for j, campo in destino.items()}
                if all(txt_limpio(v) is None for v in r.values()):
                    continue
                val_fecha_orig = r.get("fecha")
                f = fecha_iso(val_fecha_orig)
                nro = norm_nro(r.get("nro_deposito"))
                mo = monto_num(r.get("monto"))
                if not f and not nro and mo is None:
                    continue
                f_raw_str = (
                    str(val_fecha_orig).strip()
                    if val_fecha_orig is not None and not pd.isna(val_fecha_orig)
                    else ""
                )
                if f is None:
                    if f_raw_str and f_raw_str.lower() not in ("none", "nan", "nat", "null"):
                        no_parseados_fecha.append(f_raw_str)
                    else:
                        vacios_fecha += 1
                reg = {
                    "fecha": f,
                    "nro_deposito": nro,
                    "nombre": txt_limpio(r.get("nombre")),
                    "participante": txt_limpio(r.get("participante")),
                    "monto": mo,
                    "hoja_de_ruta": txt_limpio(r.get("hoja_de_ruta")),
                    "programa_descripcion": txt_limpio(r.get("programa_descripcion")),
                    "mes_declaracion": txt_limpio(r.get("mes_declaracion")),
                    "fecha_canje": txt_limpio(r.get("fecha_canje")),
                    "obs": txt_limpio(r.get("obs")),
                    "_origen": f"{archivo.name} [{h}] fila {idx + 1}",
                    "_fecha_cruda": f_raw_str if f is None else "",
                }
                filas.append(reg)
                cont_hoja += 1

            info_mapeo = f"Mapeo: {mapeo_legible} | Primeros valores en col fecha: {muestra_col_fecha}"
            if no_parseados_fecha or vacios_fecha:
                ejemplos_np = sorted(set(no_parseados_fecha))[:8]
                avisos.append(
                    f"✅ {archivo.name} (hoja '{h}'): {cont_hoja:,} filas leídas — "
                    f"vacías en Excel: {vacios_fecha:,}, texto/valor no reconocido: {len(no_parseados_fecha):,} "
                    f"(ejemplos no reconocidos: {ejemplos_np}) || {info_mapeo}"
                )
            else:
                avisos.append(f"✅ {archivo.name} (hoja '{h}'): {cont_hoja:,} filas leídas || {info_mapeo}")
    return pd.DataFrame(filas), avisos


def leer_excels_cpt(archivos_excel, leer_todas_hojas=True):
    filas = []
    avisos = []
    for archivo in archivos_excel:
        xls = pd.ExcelFile(archivo, engine="openpyxl")
        hojas = xls.sheet_names if leer_todas_hojas else xls.sheet_names[:1]
        for h in hojas:
            df_raw = xls.parse(h, header=None, dtype=object)
            fila_enc = None
            for i in range(min(20, len(df_raw))):
                claves = {norm_encabezado(c) for c in df_raw.iloc[i] if txt_limpio(c)}
                if {"CODIGOSEGUIMIENTO", "CODIGOTRANSACCION"} & claves and "MONTO" in claves:
                    fila_enc = i
                    break
            if fila_enc is None:
                avisos.append(f"⚠️ {archivo.name} (hoja '{h}'): no se encontraron encabezados de CPT.")
                continue

            destino = {}
            for j, c in enumerate(df_raw.iloc[fila_enc]):
                campo = ALIAS_CPT.get(norm_encabezado(c)) if txt_limpio(c) else None
                if campo and campo not in destino.values():
                    destino[j] = campo

            datos = df_raw.iloc[fila_enc + 1:]
            cont_hoja = 0
            for idx, row in datos.iterrows():
                r = {campo: row[j] for j, campo in destino.items()}
                if all(txt_limpio(v) is None for v in r.values()):
                    continue
                f = fecha_iso(r.get("fecha"))
                seg = norm_nro(r.get("codigo_seguimiento"))
                tra = norm_nro(r.get("codigo_transaccion"))
                mo = monto_num(r.get("monto"))
                if not f and not seg and not tra and mo is None:
                    continue
                reg = {
                    "fecha": f,
                    "descripcion": txt_limpio(r.get("descripcion")),
                    "metodo": txt_limpio(r.get("metodo")),
                    "canal": txt_limpio(r.get("canal")),
                    "codigo_seguimiento": seg,
                    "codigo_transaccion": tra,
                    "nombre": txt_limpio(r.get("nombre")),
                    "monto": mo,
                    "programa": txt_limpio(r.get("programa")),
                    "sede": txt_limpio(r.get("sede")),
                    "departamento": txt_limpio(r.get("departamento")),
                    "_origen": f"{archivo.name} [{h}] fila {idx + 1}",
                }
                filas.append(reg)
                cont_hoja += 1
            avisos.append(f"✅ {archivo.name} (hoja '{h}'): {cont_hoja:,} filas leídas.")
    return pd.DataFrame(filas), avisos


def leer_db_existente(uploaded_db, tipo_base):
    if uploaded_db is None:
        return pd.DataFrame()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp.write(uploaded_db.getvalue())
        tmp_path = tmp.name
    try:
        con = sqlite3.connect(tmp_path)
        tabla = "cpt" if tipo_base == "Pagos CPT" else "pagos"
        cols_req = COLS_CPT if tipo_base == "Pagos CPT" else COLS_CUENTAS
        tablas_db = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        if tabla not in tablas_db:
            con.close()
            raise ValueError(f"La base subida no contiene la tabla '{tabla}'.")
        cols_existentes = [r[1] for r in con.execute(f"PRAGMA table_info({tabla})").fetchall()]
        sel_cols = [c for c in cols_req if c in cols_existentes]
        df = pd.read_sql(f"SELECT {', '.join(sel_cols)} FROM {tabla}", con)
        con.close()
        for c in cols_req:
            if c not in df.columns:
                df[c] = None
        df["fecha"] = df["fecha"].map(fecha_iso)
        df["monto"] = df["monto"].map(monto_num)
        if tipo_base == "Pagos CPT":
            df["codigo_seguimiento"] = df["codigo_seguimiento"].map(norm_nro)
            df["codigo_transaccion"] = df["codigo_transaccion"].map(norm_nro)
            for c in ["descripcion", "metodo", "canal", "nombre", "programa", "sede", "departamento"]:
                df[c] = df[c].map(txt_limpio)
        else:
            df["nro_deposito"] = df["nro_deposito"].map(norm_nro)
            for c in ["nombre", "participante", "hoja_de_ruta", "programa_descripcion", "mes_declaracion", "fecha_canje", "obs"]:
                df[c] = df[c].map(txt_limpio)
        return df[cols_req]
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


# ==============================================================================
# MOTOR DE COMPARACIÓN Y FUSIÓN (DIFF + MERGE)
# ==============================================================================

def comparar_y_fusionar_cuentas(df_base, df_excel):
    registros_finales = []
    indice_base = {}

    if not df_base.empty:
        for r in df_base.to_dict("records"):
            idx = len(registros_finales)
            registros_finales.append(r.copy())
            k = clave_registro_cuenta(r.get("fecha"), r.get("nro_deposito"), r.get("monto"))
            indice_base.setdefault(k, []).append(idx)

    ocurrencias_excel = {}
    novedades = []
    nuevos_cnt = 0
    actualizados_cnt = 0
    sin_cambios_cnt = 0

    campos_comparables = [
        "hoja_de_ruta", "participante", "nombre",
        "programa_descripcion", "mes_declaracion", "fecha_canje", "obs"
    ]

    for r_xl in df_excel.to_dict("records"):
        k = clave_registro_cuenta(r_xl.get("fecha"), r_xl.get("nro_deposito"), r_xl.get("monto"))
        pos = ocurrencias_excel.get(k, 0)
        ocurrencias_excel[k] = pos + 1

        lista_indices = indice_base.get(k, [])
        if pos < len(lista_indices):
            idx_destino = lista_indices[pos]
            r_act = registros_finales[idx_destino]
            cambios = []
            for campo in campos_comparables:
                val_nuevo = txt_limpio(r_xl.get(campo))
                val_viejo = txt_limpio(r_act.get(campo))
                if val_nuevo and val_nuevo != val_viejo:
                    etiqueta = ETIQUETAS_CUENTAS[campo]
                    cambios.append(f"{etiqueta}: '{val_viejo or 'vacío'}' → '{val_nuevo}'")
                    r_act[campo] = val_nuevo

            if cambios:
                actualizados_cnt += 1
                novedades.append({
                    "Tipo": "✏️ Actualizado",
                    "Fecha": r_act.get("fecha") or "",
                    "N° Depósito": r_act.get("nro_deposito") or "",
                    "Monto (Bs)": r_act.get("monto"),
                    "Nombre": r_act.get("nombre") or "",
                    "Participante": r_act.get("participante") or "",
                    "Hoja de Ruta": r_act.get("hoja_de_ruta") or "",
                    "Detalle de lo agregado / modificado": " | ".join(cambios),
                    "Origen Excel": r_xl.get("_origen", ""),
                })
            else:
                sin_cambios_cnt += 1
        else:
            nuevo_reg = {c: r_xl.get(c) for c in COLS_CUENTAS}
            registros_finales.append(nuevo_reg)
            nuevos_cnt += 1

            extras = []
            for campo in ["hoja_de_ruta", "participante", "programa_descripcion", "mes_declaracion", "fecha_canje", "obs"]:
                val = txt_limpio(nuevo_reg.get(campo))
                if val:
                    extras.append(f"{ETIQUETAS_CUENTAS[campo]}: {val}")

            f_cruda = r_xl.get("_fecha_cruda", "")
            detalle_base = "Registro nuevo" + (f" ({' | '.join(extras)})" if extras else "")
            if not nuevo_reg.get("fecha") and f_cruda:
                detalle_base += f" [⚠️ Fecha no parseada en Excel: '{f_cruda}']"
            novedades.append({
                "Tipo": "🆕 Nuevo depósito",
                "Fecha": nuevo_reg.get("fecha") or "",
                "N° Depósito": nuevo_reg.get("nro_deposito") or "",
                "Monto (Bs)": nuevo_reg.get("monto"),
                "Nombre": nuevo_reg.get("nombre") or "",
                "Participante": nuevo_reg.get("participante") or "",
                "Hoja de Ruta": nuevo_reg.get("hoja_de_ruta") or "",
                "Detalle de lo agregado / modificado": detalle_base,
                "Origen Excel": r_xl.get("_origen", ""),
            })

    df_final = pd.DataFrame(registros_finales, columns=COLS_CUENTAS)
    df_novedades = pd.DataFrame(novedades)
    stats = {
        "nuevos": nuevos_cnt,
        "actualizados": actualizados_cnt,
        "sin_cambios": sin_cambios_cnt,
        "total_anterior": len(df_base),
        "total_final": len(df_final),
    }
    return df_final, df_novedades, stats


def comparar_y_fusionar_cpt(df_base, df_excel):
    registros_finales = []
    indice_base = {}

    if not df_base.empty:
        for r in df_base.to_dict("records"):
            idx = len(registros_finales)
            registros_finales.append(r.copy())
            k = clave_registro_cpt(
                r.get("fecha"), r.get("codigo_transaccion"), r.get("codigo_seguimiento"), r.get("monto")
            )
            indice_base.setdefault(k, []).append(idx)

    ocurrencias_excel = {}
    novedades = []
    nuevos_cnt = 0
    actualizados_cnt = 0
    sin_cambios_cnt = 0

    campos_comparables = [
        "descripcion", "metodo", "canal", "codigo_seguimiento",
        "codigo_transaccion", "nombre", "programa", "sede", "departamento"
    ]

    for r_xl in df_excel.to_dict("records"):
        k = clave_registro_cpt(
            r_xl.get("fecha"), r_xl.get("codigo_transaccion"), r_xl.get("codigo_seguimiento"), r_xl.get("monto")
        )
        pos = ocurrencias_excel.get(k, 0)
        ocurrencias_excel[k] = pos + 1

        lista_indices = indice_base.get(k, [])
        if pos < len(lista_indices):
            idx_destino = lista_indices[pos]
            r_act = registros_finales[idx_destino]
            cambios = []
            for campo in campos_comparables:
                val_nuevo = txt_limpio(r_xl.get(campo))
                val_viejo = txt_limpio(r_act.get(campo))
                if val_nuevo and val_nuevo != val_viejo:
                    etiqueta = ETIQUETAS_CPT[campo]
                    cambios.append(f"{etiqueta}: '{val_viejo or 'vacío'}' → '{val_nuevo}'")
                    r_act[campo] = val_nuevo

            if cambios:
                actualizados_cnt += 1
                novedades.append({
                    "Tipo": "✏️ Actualizado",
                    "Fecha": r_act.get("fecha") or "",
                    "Cód. Transacción": r_act.get("codigo_transaccion") or "",
                    "Cód. Seguimiento": r_act.get("codigo_seguimiento") or "",
                    "Monto (Bs)": r_act.get("monto"),
                    "Nombre": r_act.get("nombre") or "",
                    "Programa": r_act.get("programa") or "",
                    "Detalle de lo agregado / modificado": " | ".join(cambios),
                    "Origen Excel": r_xl.get("_origen", ""),
                })
            else:
                sin_cambios_cnt += 1
        else:
            nuevo_reg = {c: r_xl.get(c) for c in COLS_CPT}
            registros_finales.append(nuevo_reg)
            nuevos_cnt += 1
            novedades.append({
                "Tipo": "🆕 Nuevo pago CPT",
                "Fecha": nuevo_reg.get("fecha") or "",
                "Cód. Transacción": nuevo_reg.get("codigo_transaccion") or "",
                "Cód. Seguimiento": nuevo_reg.get("codigo_seguimiento") or "",
                "Monto (Bs)": nuevo_reg.get("monto"),
                "Nombre": nuevo_reg.get("nombre") or "",
                "Programa": nuevo_reg.get("programa") or "",
                "Detalle de lo agregado / modificado": f"Nuevo registro ({nuevo_reg.get('programa') or ''} - {nuevo_reg.get('sede') or ''})".strip(" -()"),
                "Origen Excel": r_xl.get("_origen", ""),
            })

    df_final = pd.DataFrame(registros_finales, columns=COLS_CPT)
    df_novedades = pd.DataFrame(novedades)
    stats = {
        "nuevos": nuevos_cnt,
        "actualizados": actualizados_cnt,
        "sin_cambios": sin_cambios_cnt,
        "total_anterior": len(df_base),
        "total_final": len(df_final),
    }
    return df_final, df_novedades, stats


# ==============================================================================
# RESUMEN POR AÑO Y GENERACIÓN DE ARCHIVO SQLITE (.db)
# ==============================================================================

def construir_resumen_anual(df_base, df_final, df_novedades):
    def agrupar(df, col_cant, col_monto):
        if df.empty or "fecha" not in df.columns:
            return pd.DataFrame(columns=["Año", col_cant, col_monto])
        tmp = df.copy()
        tmp["Año"] = tmp["fecha"].fillna("").astype(str).str[:4]
        tmp["Año"] = tmp["Año"].where(tmp["Año"].str.match(r"^\d{4}$"), "Sin fecha")
        tmp["monto"] = pd.to_numeric(tmp["monto"], errors="coerce").fillna(0.0)
        return tmp.groupby("Año", as_index=False).agg(
            **{col_cant: ("monto", "size"), col_monto: ("monto", "sum")}
        )

    g_ant = agrupar(df_base, "Pagos Anteriores", "Monto Anterior (Bs)")
    g_fin = agrupar(df_final, "Total Pagos Final", "Monto Total Final (Bs)")

    if not df_novedades.empty and "Tipo" in df_novedades.columns:
        solo_nuevos = df_novedades[df_novedades["Tipo"].str.startswith("🆕")].copy()
        solo_nuevos = solo_nuevos.rename(columns={"Fecha": "fecha", "Monto (Bs)": "monto"})
        g_nvo = agrupar(solo_nuevos, "Pagos Nuevos (+)", "Monto Nuevo (+) (Bs)")
    else:
        g_nvo = pd.DataFrame(columns=["Año", "Pagos Nuevos (+)", "Monto Nuevo (+) (Bs)"])

    res = pd.merge(g_fin, g_ant, on="Año", how="outer")
    res = pd.merge(res, g_nvo, on="Año", how="outer")
    for c in ["Pagos Anteriores", "Pagos Nuevos (+)", "Total Pagos Final"]:
        res[c] = res[c].fillna(0).astype(int)
    for c in ["Monto Anterior (Bs)", "Monto Nuevo (+) (Bs)", "Monto Total Final (Bs)"]:
        res[c] = res[c].fillna(0.0)

    res = res.sort_values("Año").reset_index(drop=True)
    res = res[[
        "Año",
        "Pagos Anteriores",
        "Pagos Nuevos (+)",
        "Total Pagos Final",
        "Monto Anterior (Bs)",
        "Monto Nuevo (+) (Bs)",
        "Monto Total Final (Bs)",
    ]]
    return res


def generar_bytes_sqlite(df_final, tipo_base):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp_path = tmp.name
    try:
        con = sqlite3.connect(tmp_path)
        if tipo_base == "Pagos CPT":
            con.execute("""
                CREATE TABLE cpt (
                    fecha TEXT, descripcion TEXT, metodo TEXT, canal TEXT,
                    codigo_seguimiento TEXT, codigo_transaccion TEXT, nombre TEXT,
                    monto REAL, programa TEXT, sede TEXT, departamento TEXT
                )
            """)
            registros = [
                tuple(None if pd.isna(r[c]) else r[c] for c in COLS_CPT)
                for r in df_final.to_dict("records")
            ]
            con.executemany("INSERT INTO cpt VALUES (?,?,?,?,?,?,?,?,?,?,?)", registros)
            con.execute("CREATE INDEX ix_cpt_seg ON cpt(codigo_seguimiento)")
            con.execute("CREATE INDEX ix_cpt_tra ON cpt(codigo_transaccion)")
        else:
            con.execute("""
                CREATE TABLE pagos (
                    fecha TEXT, nro_deposito TEXT, nombre TEXT, participante TEXT,
                    monto REAL, hoja_de_ruta TEXT, programa_descripcion TEXT,
                    mes_declaracion TEXT, fecha_canje TEXT, obs TEXT, busqueda TEXT
                )
            """)
            registros = []
            for r in df_final.to_dict("records"):
                nombre = None if pd.isna(r["nombre"]) else r["nombre"]
                part = None if pd.isna(r["participante"]) else r["participante"]
                busq = limpiar_texto(f"{nombre or ''} {part or ''}")
                fila = [None if pd.isna(r[c]) else r[c] for c in COLS_CUENTAS] + [busq]
                registros.append(tuple(fila))
            con.executemany("INSERT INTO pagos VALUES (?,?,?,?,?,?,?,?,?,?,?)", registros)
            con.execute("CREATE INDEX ix_pagos_nro ON pagos(nro_deposito)")
            con.execute("CREATE INDEX ix_pagos_fecha ON pagos(fecha)")
        con.commit()
        con.close()
        with open(tmp_path, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


# ==============================================================================
# INTERFAZ DE USUARIO (STREAMLIT)
# ==============================================================================

st.title("🔄 Actualizador de Bases de Datos SQLite")
st.markdown(
    "Sube tu base `.db` actual (opcional) y los archivos **Excel por año** de la cuenta seleccionada. "
    "El sistema comparará los registros, te mostrará qué se agregará o modificará, y al confirmar "
    "generará el nuevo archivo `.db` listo para descargar."
)

col_cfg1, col_cfg2 = st.columns([2, 1])
with col_cfg1:
    tipo_base = st.selectbox(
        "1. Selecciona qué base de datos vas a actualizar:",
        ["Cuenta 33 (db_cuenta_33.db)", "Cuenta 14 (db_cuenta_14.db)", "Pagos CPT (db_cpt.db)"]
    )
with col_cfg2:
    leer_todas_hojas = st.checkbox("Leer TODAS las hojas de cada Excel", value=True)

nombre_archivo_salida = (
    "db_cuenta_33.db" if "33" in tipo_base
    else "db_cuenta_14.db" if "14" in tipo_base
    else "db_cpt.db"
)
tipo_corto = (
    "Cuenta 33" if "33" in tipo_base
    else "Cuenta 14" if "14" in tipo_base
    else "Pagos CPT"
)

col_up1, col_up2 = st.columns(2)
with col_up1:
    db_actual = st.file_uploader(
        f"2. Sube tu base actual ({nombre_archivo_salida}) — opcional si creas desde cero:",
        type=["db", "sqlite", "sqlite3"],
        key="up_db"
    )
with col_up2:
    excels_subidos = st.file_uploader(
        "3. Sube los archivos Excel (puedes seleccionar varios años a la vez):",
        type=["xlsx", "xls"],
        accept_multiple_files=True,
        key="up_excels"
    )

if st.button("🔍 Analizar y comparar datos", type="primary", disabled=not excels_subidos):
    with st.spinner("Leyendo archivos Excel y comparando contra la base de datos..."):
        try:
            df_base = leer_db_existente(db_actual, tipo_corto)
            if tipo_corto == "Pagos CPT":
                df_excel, avisos = leer_excels_cpt(excels_subidos, leer_todas_hojas)
                if df_excel.empty:
                    st.error("No se encontraron registros válidos en los archivos Excel subidos.")
                    with st.expander("📋 Diagnóstico de archivos Excel", expanded=True):
                        for av in avisos:
                            st.write(av)
                    st.stop()
                df_final, df_novedades, stats = comparar_y_fusionar_cpt(df_base, df_excel)
            else:
                df_excel, avisos = leer_excels_cuentas(excels_subidos, leer_todas_hojas)
                if df_excel.empty:
                    st.error("No se encontraron registros válidos en los archivos Excel subidos.")
                    st.stop()
                df_final, df_novedades, stats = comparar_y_fusionar_cuentas(df_base, df_excel)

            df_anual = construir_resumen_anual(df_base, df_final, df_novedades)
            st.session_state["analisis_actualizacion"] = {
                "tipo_corto": tipo_corto,
                "nombre_salida": nombre_archivo_salida,
                "df_final": df_final,
                "df_novedades": df_novedades,
                "df_anual": df_anual,
                "stats": stats,
                "avisos": avisos,
            }
            st.session_state.pop("db_generada_bytes", None)
        except Exception as e:
            st.error(f"Ocurrió un error al procesar los archivos: {e}")

analisis = st.session_state.get("analisis_actualizacion")
if analisis:
    st.markdown("---")
    with st.expander("📋 Detalle de lectura de archivos Excel", expanded=False):
        for av in analisis["avisos"]:
            st.write(av)

    stats = analisis["stats"]
    df_final = analisis["df_final"]
    df_novedades = analisis["df_novedades"]
    df_anual = analisis["df_anual"]

    monto_total_final = pd.to_numeric(df_final["monto"], errors="coerce").fillna(0.0).sum()

    st.subheader(f"📊 Resumen General — {analisis['tipo_corto']}")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Registros anteriores", f"{stats['total_anterior']:,}")
    m2.metric("🆕 Nuevos a agregar", f"{stats['nuevos']:,}")
    m3.metric("✏️ Actualizados", f"{stats['actualizados']:,}")
    m4.metric("Total registros final", f"{stats['total_final']:,}")
    m5.metric("Monto total final", f"{fmt_monto(monto_total_final)} Bs")

    st.subheader("📅 Resumen de Pagos y Montos por Año")
    tabla_anual_fmt = df_anual.style.format({
        "Pagos Anteriores": "{:,}",
        "Pagos Nuevos (+)": "{:,}",
        "Total Pagos Final": "{:,}",
        "Monto Anterior (Bs)": fmt_monto,
        "Monto Nuevo (+) (Bs)": fmt_monto,
        "Monto Total Final (Bs)": fmt_monto,
    })
    st.dataframe(tabla_anual_fmt, use_container_width=True, hide_index=True)

    st.subheader(f"📝 Detalle de Información Nueva o Modificada ({len(df_novedades):,} registros)")
    if df_novedades.empty:
        st.info("No se detectaron depósitos nuevos ni cambios respecto a la base de datos actual.")
    else:
        col_f1, col_f2 = st.columns([1, 2])
        with col_f1:
            filtro_tipo = st.selectbox(
                "Filtrar novedades por tipo:",
                ["Todos", "🆕 Solo nuevos", "✏️ Solo actualizados"]
            )
        with col_f2:
            filtro_texto = st.text_input(
                "Buscar en novedades (N° depósito, nombre, hoja de ruta, fecha...):",
                placeholder="Ej: 6042808990 o 4521/2026"
            )

        vista_nov = df_novedades.copy()
        if filtro_tipo == "🆕 Solo nuevos":
            vista_nov = vista_nov[vista_nov["Tipo"].str.startswith("🆕")]
        elif filtro_tipo == "✏️ Solo actualizados":
            vista_nov = vista_nov[vista_nov["Tipo"].str.startswith("✏️")]

        if filtro_texto.strip():
            q = limpiar_texto(filtro_texto)
            mask_txt = vista_nov.astype(str).apply(
                lambda col: col.map(limpiar_texto).str.contains(q, regex=False)
            ).any(axis=1)
            vista_nov = vista_nov[mask_txt]

        vista_nov_tabla = vista_nov.copy()
        vista_nov_tabla["Monto (Bs)"] = vista_nov_tabla["Monto (Bs)"].map(fmt_monto)
        vista_nov_tabla = vista_nov_tabla.fillna("")

        limite_vista = 1000
        if len(vista_nov_tabla) > limite_vista:
            st.caption(
                f"Mostrando los primeros {limite_vista:,} de {len(vista_nov_tabla):,} registros filtrados "
                f"para mantener fluida la pantalla. Descarga el CSV para ver todos."
            )
            st.dataframe(
                vista_nov_tabla.head(limite_vista),
                use_container_width=True,
                height=420,
                hide_index=True,
            )
        else:
            st.caption(f"Mostrando {len(vista_nov_tabla):,} de {len(df_novedades):,} novedades.")
            st.dataframe(
                vista_nov_tabla,
                use_container_width=True,
                height=420,
                hide_index=True,
            )

        st.download_button(
            "📥 Descargar detalle de novedades (CSV)",
            data=vista_nov.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"novedades_{analisis['nombre_salida'].replace('.db', '')}.csv",
            mime="text/csv",
        )

    st.markdown("---")
    st.subheader("✅ Confirmar y Generar Nueva Base SQLite")
    st.warning(
        f"Al confirmar se generará el archivo **{analisis['nombre_salida']}** con "
        f"**{stats['total_final']:,} registros** y un monto acumulado de **{fmt_monto(monto_total_final)} Bs**."
    )

    if st.button(f"🚀 Confirmar y convertir a {analisis['nombre_salida']}", type="primary"):
        with st.spinner("Generando archivo SQLite con índices y búsqueda optimizada..."):
            db_bytes = generar_bytes_sqlite(df_final, analisis["tipo_corto"])
            st.session_state["db_generada_bytes"] = db_bytes

    if "db_generada_bytes" in st.session_state:
        st.success(f"¡Base **{analisis['nombre_salida']}** generada correctamente! Descárgala y reemplaza tu archivo anterior.")
        st.download_button(
            label=f"💾 Descargar {analisis['nombre_salida']}",
            data=st.session_state["db_generada_bytes"],
            file_name=analisis["nombre_salida"],
            mime="application/octet-stream",
            type="primary",
        )