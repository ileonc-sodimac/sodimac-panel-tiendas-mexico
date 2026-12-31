from google.cloud import storage
from google.oauth2 import service_account
from pathlib import Path
import streamlit as st
import pandas as pd
import duckdb
import io
import time

# ==========================================
# CONFIGURACIÓN
# ==========================================

PROYECTO = "sod-mx-bi-sandbox"
BUCKET = "sod-mx-panel-tiendas-data"

# ==========================================
# AUTENTICACIÓN DE GOOGLE CLOUD STORAGE
# ==========================================


def obtener_cliente_storage():

    try:
        informacion_cuenta = dict(
            st.secrets["gcp_service_account"]
        )

    except (FileNotFoundError, KeyError):

        # Autenticación local mediante Google Cloud SDK
        return storage.Client(project=PROYECTO)

    # Autenticación mediante Streamlit Secrets
    credenciales = service_account.Credentials.from_service_account_info(
        informacion_cuenta
    )

    return storage.Client(
        project=PROYECTO,
        credentials=credenciales
    )

# ==========================================
# LEER ARCHIVOS PARQUET DESDE STORAGE
# ==========================================

def leer_parquet(ruta_gcs):

    client = obtener_cliente_storage()

    bucket = client.bucket(BUCKET)

    blob = bucket.blob(ruta_gcs)

    contenido = blob.download_as_bytes()

    df = pd.read_parquet(io.BytesIO(contenido))

    return df


# ==========================================
# INDICADORES COMERCIALES
# ==========================================

def cargar_indicadores_comerciales():

    return leer_parquet(
        "comercial/comercial_indicadores.parquet"
    )


# ==========================================
# IDENTIFICADORES POR PERIODO
# ==========================================

def cargar_identificadores_periodo(periodo):

    return leer_parquet(
        f"comercial/identificadores/"
        f"tran_period={periodo}/identificadores.parquet"
    )
    
# ==========================================
# CARGAR IDENTIFICADORES DE VARIOS PERIODOS
# ==========================================

def cargar_identificadores_periodos(periodos):

    archivos = []

    for periodo in periodos:

        df = cargar_identificadores_periodo(periodo)

        archivos.append(df)

    if not archivos:
        return pd.DataFrame()

    return pd.concat(
        archivos,
        ignore_index=True
    )
    
# ==========================================
# MEDIOS DE PAGO
# ==========================================

def cargar_medios_pago():

    return leer_parquet(
        "comercial/comercial_medios_pago.parquet"
    )
    
# ==========================================
# PROMOCIONES, DESCUENTOS Y MARCAS
# ==========================================


@st.cache_data(ttl=3600)
def cargar_promociones_marcas():

    return leer_parquet(
        "comercial/comercial_promociones_marcas.parquet"
    )

# ==========================================
# CACHÉ LOCAL DE ARCHIVOS COMERCIALES
# ==========================================

def obtener_parquet_comercial_local(nombre_archivo):
    ruta_gcs = f"comercial/{nombre_archivo}"
    ruta_local = CARPETA_CACHE / nombre_archivo

    ruta_version = CARPETA_CACHE / f"{nombre_archivo}.version"
    ruta_verificacion = CARPETA_CACHE / f"{nombre_archivo}.verificado"

    ahora = time.time()

    # Utilizar caché si la verificación sigue vigente
    if ruta_local.exists() and ruta_verificacion.exists():
        ultima_verificacion = float(
            ruta_verificacion.read_text()
        )

        if ahora - ultima_verificacion < INTERVALO_VERIFICACION:
            return str(ruta_local)

    # Consultar versión en Google Cloud Storage
    client = obtener_cliente_storage()
    bucket = client.bucket(BUCKET)
    blob = bucket.blob(ruta_gcs)
    blob.reload()

    generacion_gcs = str(blob.generation)

    version_local = (
        ruta_version.read_text().strip()
        if ruta_version.exists()
        else None
    )

    # Descargar únicamente si cambió la versión
    if not ruta_local.exists() or version_local != generacion_gcs:
        print(f"Actualizando archivo comercial: {nombre_archivo}")

        blob.download_to_filename(str(ruta_local))
        ruta_version.write_text(generacion_gcs)

    ruta_verificacion.write_text(str(ahora))

    return str(ruta_local)

# ==========================================
# OBTENER PERIODOS COMERCIALES DISPONIBLES
# ==========================================
def obtener_periodos_comerciales_disponibles():
    client = obtener_cliente_storage()
    bucket = client.bucket(BUCKET)

    prefijo = "comercial/comercial_indicadores/tran_period="

    periodos = set()

    for blob in bucket.list_blobs(prefix=prefijo):
        partes = blob.name.split("tran_period=")

        if len(partes) > 1:
            periodo_texto = partes[1].split("/")[0]

            if periodo_texto.isdigit():
                periodos.add(int(periodo_texto))

    return sorted(periodos)

# ==========================================
# RUTAS DE PARQUET COMERCIALES MENSUALES
# ==========================================
FUENTES_MENSUALES = {
    "indicadores": "comercial_indicadores",
    "medios_pago": "comercial_medios_pago",
    "promociones_marcas": "comercial_promociones_marcas",
    "identificacion_compras": "comercial_identificacion_compras"
}


def obtener_ruta_comercial_mensual(fuente, periodo):
    if fuente not in FUENTES_MENSUALES:
        raise ValueError(f"Fuente no reconocida: {fuente}")

    nombre = FUENTES_MENSUALES[fuente]

    ruta_gcs = (
        f"comercial/{nombre}/"
        f"tran_period={periodo}/{nombre}.parquet"
    )

    ruta_local = (
        CARPETA_CACHE /
        f"{nombre}_{periodo}.parquet"
    )

    return ruta_local, ruta_gcs

# ==========================================
# DESCARGAR PARQUET COMERCIAL MENSUAL
# ==========================================
def obtener_parquet_comercial_mensual(fuente, periodo):
    ruta_local, ruta_gcs = obtener_ruta_comercial_mensual(
        fuente,
        periodo
    )

    ruta_version = Path(str(ruta_local) + ".version")
    ruta_verificacion = Path(str(ruta_local) + ".verificado")

    ahora = time.time()

    # Utilizar caché vigente
    if ruta_local.exists() and ruta_verificacion.exists():
        ultima_verificacion = float(
            ruta_verificacion.read_text()
        )

        if ahora - ultima_verificacion < INTERVALO_VERIFICACION:
            return str(ruta_local)

    client = obtener_cliente_storage()
    bucket = client.bucket(BUCKET)
    blob = bucket.blob(ruta_gcs)
    blob.reload()

    generacion_gcs = str(blob.generation)

    version_local = (
        ruta_version.read_text().strip()
        if ruta_version.exists()
        else None
    )

    # Descargar únicamente si cambió
    if not ruta_local.exists() or version_local != generacion_gcs:
        print(f"Descargando {fuente}, periodo {periodo}...")
        blob.download_to_filename(str(ruta_local))
        ruta_version.write_text(generacion_gcs)

    ruta_verificacion.write_text(str(ahora))

    return str(ruta_local)

# ==========================================
# OBTENER PARQUET DE VARIOS PERIODOS
# ==========================================
def obtener_parquets_comerciales_mensuales(fuente, periodos):
    rutas = []

    for periodo in periodos:
        ruta = obtener_parquet_comercial_mensual(
            fuente,
            int(periodo)
        )
        rutas.append(ruta)

    return rutas

# ==========================================
# CONSULTA LOCAL DE PARQUET MENSUALES
# ==========================================
def consultar_parquets_mensuales_locales(
    rutas,
    consulta_sql,
    parametros=None
):
    if not rutas:
        raise ValueError("No se proporcionaron archivos Parquet.")

    conexion = duckdb.connect()

    try:
        query = consulta_sql.replace(
            "{ruta_parquet}",
            "read_parquet(?)"
        )

        parametros_finales = [rutas]

        if parametros:
            parametros_finales.extend(parametros)

        return conexion.execute(
            query,
            parametros_finales
        ).df()

    finally:
        conexion.close()

# ==========================================
# CONSULTAR PARQUET COMERCIALES MENSUALES
# ==========================================
def consultar_parquets_comerciales_mensuales(
    fuente,
    periodos,
    consulta_sql,
    parametros=None
):
    rutas = obtener_parquets_comerciales_mensuales(
        fuente,
        periodos
    )

    if not rutas:
        raise ValueError(
            "No se seleccionaron periodos para consultar."
        )

    conexion = duckdb.connect()

    try:
        query = consulta_sql.replace(
            "{ruta_parquet}",
            "read_parquet(?)"
        )

        parametros_finales = [rutas]

        if parametros:
            parametros_finales.extend(parametros)

        resultado = conexion.execute(
            query,
            parametros_finales
        ).df()

        return resultado

    finally:
        conexion.close()

# ==========================================
# CONSULTAS COMERCIALES CON DUCKDB
# ==========================================


def consultar_parquet_comercial(nombre_archivo, consulta_sql, parametros=None):

    ruta_local = obtener_parquet_comercial_local(nombre_archivo)

    conexion = duckdb.connect()

    try:

        query = consulta_sql.replace(
            "{ruta_parquet}",
            "read_parquet(?)"
        )

        parametros_finales = [ruta_local]

        if parametros:
            parametros_finales.extend(parametros)

        resultado = conexion.execute(
            query,
            parametros_finales
        ).df()

        return resultado

    finally:
        conexion.close()

# ==========================================
# CACHÉ LOCAL PARA DUCKDB
# ==========================================

CARPETA_CACHE = Path(__file__).resolve().parent / "cache_parquet"
INTERVALO_VERIFICACION = 3600
CARPETA_CACHE.mkdir(exist_ok=True)


def obtener_parquet_local(periodo):
    
    ruta_gcs = (
        f"comercial/identificadores/"
        f"tran_period={periodo}/identificadores.parquet"
    )

    ruta_local = (
        CARPETA_CACHE /
        f"identificadores_{periodo}.parquet"
    )

    ruta_version = (
        CARPETA_CACHE /
        f"identificadores_{periodo}.version"
    )

    ruta_verificacion = (
        CARPETA_CACHE /
        f"identificadores_{periodo}.verificado"
    )

    ahora = time.time()

    # ======================================
    # UTILIZAR CACHÉ SI SIGUE VIGENTE
    # ======================================

    if ruta_local.exists() and ruta_verificacion.exists():

        ultima_verificacion = float(
            ruta_verificacion.read_text()
        )

        if ahora - ultima_verificacion < INTERVALO_VERIFICACION:
            return str(ruta_local)

    # ======================================
    # VERIFICAR VERSIÓN EN STORAGE
    # ======================================

    client = obtener_cliente_storage()
    bucket = client.bucket(BUCKET)
    blob = bucket.blob(ruta_gcs)

    blob.reload()

    generacion_gcs = str(blob.generation)

    version_local = (
        ruta_version.read_text().strip()
        if ruta_version.exists()
        else None
    )

    # ======================================
    # DESCARGAR SI CAMBIÓ
    # ======================================

    if (
        not ruta_local.exists()
        or version_local != generacion_gcs
    ):

        print(f"Descargando periodo {periodo}...")

        blob.download_to_filename(str(ruta_local))

        ruta_version.write_text(generacion_gcs)

    # Registrar última verificación
    ruta_verificacion.write_text(str(ahora))

    return str(ruta_local)

# ==========================================
# OBTENER PARQUET DE VARIOS PERIODOS
# ==========================================

def obtener_parquets_periodos(periodos):

    rutas = []

    for periodo in periodos:

        ruta = obtener_parquet_local(int(periodo))

        rutas.append(ruta)

    return rutas

# ==========================================
# CARGA DE DATOS DE DEVOLUCIONES
# ==========================================

def cargar_devoluciones():

    return leer_parquet(
        "devoluciones/devoluciones.parquet"
    )

# ==========================================
# CARGA DE DATOS DE INVENTARIO
# ==========================================

def cargar_inventario():

    return leer_parquet(
        "inventario/inventario.parquet"
    )

# ==========================================
# CARGA DE DATOS DE TRÁFICO EN TIENDAS
# ==========================================

def cargar_trafico():

    return leer_parquet(
        "trafico/trafico.parquet"
    )


# ==========================================
# CARGA DE DATOS DE SURTIDO
# ==========================================

def cargar_surtido():

    return leer_parquet(
        "surtido/surtido.parquet"
    )

# ==========================================
# CACHÉ LOCAL DE NPS PARA DUCKDB
# ==========================================

def obtener_parquet_nps_local():

    ruta_gcs = "nps/nps.parquet"

    ruta_local = CARPETA_CACHE / "nps.parquet"

    ruta_version = CARPETA_CACHE / "nps.version"

    ruta_verificacion = CARPETA_CACHE / "nps.verificado"

    ahora = time.time()

    # ======================================
    # UTILIZAR CACHÉ SI SIGUE VIGENTE
    # ======================================

    if ruta_local.exists() and ruta_verificacion.exists():

        ultima_verificacion = float(
            ruta_verificacion.read_text()
        )

        if ahora - ultima_verificacion < INTERVALO_VERIFICACION:
            return str(ruta_local)

    # ======================================
    # VERIFICAR VERSIÓN EN STORAGE
    # ======================================

    client = obtener_cliente_storage()

    bucket = client.bucket(BUCKET)

    blob = bucket.blob(ruta_gcs)

    blob.reload()

    generacion_gcs = str(blob.generation)

    version_local = (
        ruta_version.read_text().strip()
        if ruta_version.exists()
        else None
    )

    # ======================================
    # DESCARGAR SI CAMBIÓ
    # ======================================

    if (
        not ruta_local.exists()
        or version_local != generacion_gcs
    ):

        print("Descargando archivo NPS actualizado...")

        blob.download_to_filename(
            str(ruta_local)
        )

        ruta_version.write_text(
            generacion_gcs
        )

    # ======================================
    # REGISTRAR ÚLTIMA VERIFICACIÓN
    # ======================================

    ruta_verificacion.write_text(
        str(ahora)
    )

    return str(ruta_local)

# ==========================================
# NPS - PARQUET AGREGADO CON CACHÉ LOCAL
# ==========================================

def obtener_parquet_nps_indicadores_local():

    ruta_gcs = "nps/nps_indicadores.parquet"

    ruta_local = CARPETA_CACHE / "nps_indicadores.parquet"

    ruta_version = CARPETA_CACHE / "nps_indicadores.version"

    ruta_verificacion = (
        CARPETA_CACHE / "nps_indicadores.verificado"
    )

    ahora = time.time()

    # ======================================
    # REUTILIZAR CACHÉ VIGENTE
    # ======================================

    if ruta_local.exists() and ruta_verificacion.exists():

        ultima_verificacion = float(
            ruta_verificacion.read_text()
        )

        if ahora - ultima_verificacion < INTERVALO_VERIFICACION:
            return str(ruta_local)

    # ======================================
    # VERIFICAR VERSIÓN EN GCS
    # ======================================

    client = obtener_cliente_storage()

    bucket = client.bucket(BUCKET)

    blob = bucket.blob(ruta_gcs)

    blob.reload()

    generacion_gcs = str(blob.generation)

    version_local = (
        ruta_version.read_text().strip()
        if ruta_version.exists()
        else None
    )

    # ======================================
    # DESCARGAR SI CAMBIÓ
    # ======================================

    if (
        not ruta_local.exists()
        or version_local != generacion_gcs
    ):

        print("Descargando indicadores NPS...")

        blob.download_to_filename(str(ruta_local))

        ruta_version.write_text(generacion_gcs)

    ruta_verificacion.write_text(str(ahora))

    return str(ruta_local)


# ==========================================
# CONSULTAS NPS AGREGADAS CON DUCKDB
# ==========================================

def consultar_nps_indicadores(
    consulta_sql,
    parametros=None
):

    ruta_local = obtener_parquet_nps_indicadores_local()

    conexion = duckdb.connect()

    try:

        query = consulta_sql.replace(
            "{ruta_parquet}",
            "read_parquet(?)"
        )

        parametros_finales = [ruta_local]

        if parametros:
            parametros_finales.extend(parametros)

        resultado = conexion.execute(
            query,
            parametros_finales
        ).df()

        return resultado

    finally:

        conexion.close()
# ==========================================
# FINANZAS - PARQUET MENSUALES Y CACHÉ LOCAL
# ==========================================
def obtener_periodos_finanzas_disponibles():
    cliente = obtener_cliente_storage()
    prefijo = "finanzas/finanzas_pnl/tran_period="
    periodos = set()
    for blob in cliente.bucket(BUCKET).list_blobs(prefix=prefijo):
        partes = blob.name.split("tran_period=")
        if len(partes) > 1:
            valor = partes[1].split("/")[0]
            if valor.isdigit():
                periodos.add(int(valor))
    return sorted(periodos)

def obtener_parquet_finanzas_local(periodo):
    periodo = int(periodo)
    ruta_gcs = (
        f"finanzas/finanzas_pnl/tran_period={periodo}/finanzas_pnl.parquet"
    )
    ruta_local = CARPETA_CACHE / f"finanzas_pnl_{periodo}.parquet"
    ruta_version = Path(str(ruta_local) + ".version")
    ruta_verificacion = Path(str(ruta_local) + ".verificado")
    ahora = time.time()
    if ruta_local.exists() and ruta_verificacion.exists():
        try:
            if ahora - float(ruta_verificacion.read_text()) < INTERVALO_VERIFICACION:
                return str(ruta_local)
        except ValueError:
            pass
    blob = obtener_cliente_storage().bucket(BUCKET).blob(ruta_gcs)
    blob.reload()
    generacion = str(blob.generation)
    version = ruta_version.read_text().strip() if ruta_version.exists() else None
    if not ruta_local.exists() or version != generacion:
        temporal = Path(str(ruta_local) + ".descarga")
        blob.download_to_filename(str(temporal))
        temporal.replace(ruta_local)
        ruta_version.write_text(generacion)
    ruta_verificacion.write_text(str(ahora))
    return str(ruta_local)

def consultar_finanzas_mensuales(periodos, consulta_sql, parametros=None):
    rutas = [obtener_parquet_finanzas_local(p) for p in periodos]
    if not rutas:
        raise ValueError("No hay periodos financieros para consultar")
    conexion = duckdb.connect()
    try:
        consulta = consulta_sql.replace("{ruta_parquet}", "read_parquet(?)")
        return conexion.execute(consulta, [rutas] + list(parametros or [])).df()
    finally:
        conexion.close()
