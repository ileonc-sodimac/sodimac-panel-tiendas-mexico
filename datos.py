from google.cloud import bigquery
from google.cloud import storage
import pandas as pd
from pathlib import Path


# ==========================================
# CONFIGURACIÓN GENERAL
# ==========================================

PROYECTO = "sod-mx-bi-sandbox"
DATASET = "panel_tiendas"
TABLA_TRANSACCIONAL = f"{PROYECTO}.{DATASET}.transaccional"
BUCKET = "sod-mx-panel-tiendas-data"

CARPETA_DATOS = Path(__file__).resolve().parent / "data"
CARPETA_DATOS.mkdir(exist_ok=True)

# ==========================================
# CONFIGURACIÓN DE PARQUET MENSUALES
# ==========================================

FUENTES_COMERCIALES = {
    "indicadores": "comercial_indicadores",
    "medios_pago": "comercial_medios_pago",
    "promociones_marcas": "comercial_promociones_marcas",
    "identificacion_compras": "comercial_identificacion_compras"
}


def obtener_ruta_parquet_mensual(fuente, periodo):
    if fuente not in FUENTES_COMERCIALES:
        raise ValueError(f"Fuente no reconocida: {fuente}")

    nombre = FUENTES_COMERCIALES[fuente]

    ruta_gcs = (
        f"comercial/{nombre}/"
        f"tran_period={periodo}/{nombre}.parquet"
    )

    ruta_local = (
        CARPETA_DATOS /
        f"{nombre}_{periodo}.parquet"
    )

    return ruta_local, ruta_gcs

# ==========================================
# GENERAR ARCHIVOS PARQUET POR MES
# ==========================================
def guardar_parquets_mensuales(df, fuente, publicar=False, carpeta_destino=None):
    if df.empty:
        raise ValueError(
            f"La fuente {fuente} no contiene registros."
        )

    archivos_generados = []

    for periodo, df_periodo in df.groupby("tran_period"):
        periodo = int(periodo)

        anio = periodo // 100
        mes = periodo % 100

        if anio < 2000 or mes < 1 or mes > 12:
            raise ValueError(
                f"Periodo inválido en la fuente {fuente}: {periodo}"
            )

        ruta_local, ruta_gcs = obtener_ruta_parquet_mensual(
            fuente,
            periodo
        )

        if carpeta_destino is not None:
            ruta_local = Path(carpeta_destino) / ruta_local.name

        df_periodo.to_parquet(
            ruta_local,
            index=False
        )

        if publicar:
            subir_a_storage(
                ruta_local=ruta_local,
                ruta_gcs=ruta_gcs,
                publicar=True
            )

        archivos_generados.append(
            (str(ruta_local), ruta_gcs)
        )

    return archivos_generados

# ==========================================
# CONEXIÓN A BIGQUERY
# ==========================================

def conectar_bigquery():
    return bigquery.Client(project=PROYECTO)

# ==========================================
# PERIODOS DISPONIBLES EN BIGQUERY
# ==========================================
def obtener_periodos_disponibles():
    client = conectar_bigquery()

    query = f"""
    SELECT DISTINCT tran_period
    FROM `{TABLA_TRANSACCIONAL}`
    WHERE tran_period IS NOT NULL
    ORDER BY tran_period
    """

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    return [int(p) for p in df["tran_period"].tolist()]

# ==========================================
# RESTAURAR ARCHIVOS DESDE RESPALDOS
# ==========================================
def restaurar_parquet(ruta_respaldo, ruta_original):
    client_storage = storage.Client(project=PROYECTO)
    bucket = client_storage.bucket(BUCKET)

    # Si el archivo era nuevo, eliminarlo durante la recuperación
    if ruta_respaldo is None:
        blob_nuevo = bucket.blob(ruta_original)

        if blob_nuevo.exists():
            blob_nuevo.delete()
            print(f"Archivo nuevo eliminado: gs://{BUCKET}/{ruta_original}")

        return

    blob_respaldo = bucket.blob(ruta_respaldo)

    if not blob_respaldo.exists():
        raise FileNotFoundError(
            f"No existe el respaldo: {ruta_respaldo}"
        )

    bucket.copy_blob(
        blob_respaldo,
        bucket,
        new_name=ruta_original
    )

    print(f"Archivo restaurado: gs://{BUCKET}/{ruta_original}")

# ==========================================
# RESPALDO DE ARCHIVOS EN GOOGLE CLOUD STORAGE
# ==========================================
def respaldar_parquet(ruta_gcs):
    client_storage = storage.Client(project=PROYECTO)
    bucket = client_storage.bucket(BUCKET)

    blob_origen = bucket.blob(ruta_gcs)

    if not blob_origen.exists():
        print(f"Archivo nuevo, no requiere respaldo: {ruta_gcs}")
        return None

    from datetime import datetime, timezone

    marca_tiempo = datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S"
    )

    ruta_respaldo = f"respaldos/{marca_tiempo}/{ruta_gcs}"

    bucket.copy_blob(
        blob_origen,
        bucket,
        new_name=ruta_respaldo
    )

    print(f"Respaldo creado: gs://{BUCKET}/{ruta_respaldo}")

    return ruta_respaldo

# ==========================================
# ALMACENAMIENTO EN GOOGLE CLOUD STORAGE
# ==========================================

def subir_a_storage(ruta_local, ruta_gcs, publicar=True):
    
    if not publicar:
        print(f"Archivo preparado sin publicar: {ruta_local}")
        return

    client_storage = storage.Client(project=PROYECTO)

    bucket = client_storage.bucket(BUCKET)

    blob = bucket.blob(ruta_gcs)

    blob.upload_from_filename(
        str(ruta_local),
        content_type="application/octet-stream"
    )

    print(f"Archivo subido a gs://{BUCKET}/{ruta_gcs}")

# ==========================================
# CONSULTAS DE HOJA COMERCIAL
# ==========================================

def generar_hoja_comercial(periodos=None, publicar=True, carpeta_destino=None):
    """
    Genera los indicadores comerciales agregados
    por periodo, tienda, departamento, familia,
    subfamilia, canal y segmento.
    """

    print("Iniciando generación de Hoja Comercial...")

    client = conectar_bigquery()

    filtro_periodos = ""
    if periodos is not None:
        periodos_sql = ", ".join(str(int(p)) for p in periodos)
        filtro_periodos = f"WHERE tran_period IN ({periodos_sql})"

    query = f"""
    SELECT
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        tran_sub_channel2_desc,
        consolidated_profile2,
        prod_brand_type,
        prod_brand_desc,

        SUM(COALESCE(tran_line_net_amt, 0)) AS ventas_netas,

        SUM(COALESCE(st_extended_contribution_amt, 0))
            AS contribucion_comercial,

        SUM(COALESCE(margen_comercial, 0))
            AS margen_comercial,

        SUM(COALESCE(tran_line_prod_qty, 0))
            AS unidades_vendidas

    FROM `{TABLA_TRANSACCIONAL}`

    {filtro_periodos}

    GROUP BY
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        tran_sub_channel2_desc,
        consolidated_profile2,
        prod_brand_type,
        prod_brand_desc        
    """

    print("Ejecutando consulta en BigQuery...")

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # Verificar que todos los periodos solicitados tengan datos
    if periodos is not None:
        periodos_encontrados = set(
            df["tran_period"].dropna().astype(int).unique()
        )

        periodos_faltantes = set(periodos) - periodos_encontrados

        if periodos_faltantes:
            raise ValueError(
                f"Periodos sin datos: {sorted(periodos_faltantes)}. "
                "No se actualizará el Parquet."
            )

    # Validar que existan datos antes de guardar
    if df.empty:
        raise ValueError(
            "La consulta no devolvió registros. No se actualizará el Parquet."
        )

    # Generar archivos Parquet separados por mes
    archivos_generados = guardar_parquets_mensuales(
        df=df,
        fuente="indicadores",
        publicar=publicar,
        carpeta_destino=carpeta_destino
    )

    print(f"Archivos mensuales generados: {len(archivos_generados)}")
    print(f"Registros procesados: {len(df):,}")

# ==========================================
# IDENTIFICADORES POR PERIODO
# ==========================================

def generar_identificadores_periodo(periodo, publicar=True, carpeta_destino=None):

    print(f"Generando identificadores del periodo {periodo}...")

    client = conectar_bigquery()

    query = f"""
    SELECT DISTINCT
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,

        NULLIF(TRIM(tran_id), '') AS tran_id,
        NULLIF(TRIM(cust_rut_id), '') AS cust_rut_id

    FROM `{TABLA_TRANSACCIONAL}`

    WHERE tran_period = @periodo
    """

    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter(
                "periodo", "INT64", periodo
            )
        ]
    )

    df = client.query(
        query,
        job_config=job_config
    ).to_dataframe(create_bqstorage_client=False)

    # Validar que BigQuery devolvió datos del periodo solicitado
    if df.empty:
        raise ValueError(
            f"Identificadores: el periodo {periodo} no tiene registros. "
            "No se actualizará el Parquet."
        )

    if not df["tran_period"].eq(periodo).all():
        raise ValueError(
            f"Identificadores: se encontraron registros fuera del periodo {periodo}."
        )

    ruta = CARPETA_DATOS / f"identificadores_{periodo}.parquet"

    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(ruta, index=False)

    print(f"Registros generados: {len(df):,}")
    print(f"Archivo local: {ruta}")

    subir_a_storage(
        ruta_local=ruta,
        ruta_gcs=(
            f"comercial/identificadores/"
            f"tran_period={periodo}/identificadores.parquet"
        ),
        publicar=publicar
    )

    print(f"Periodo {periodo} generado correctamente.")


# ==========================================
# MEDIOS DE PAGO
# ==========================================

def generar_medios_pago(periodos=None, publicar=True, carpeta_destino=None):
    
    print("Generando datos de medios de pago...")

    client = conectar_bigquery()

    filtro_periodos = ""
    if periodos is not None:
        periodos_sql = ", ".join(str(int(p)) for p in periodos)
        filtro_periodos = f"WHERE tran_period IN ({periodos_sql})"

    # Construir dinámicamente los 15 grupos
    grupos = []

    for numero in range(1, 16):

        grupos.append(f"""
        STRUCT(
            banco_eglo_{numero} AS banco,
            producto_{numero} AS producto,
            payment_installment_cnt_{numero} AS meses,
            payment_amt_proporcional_{numero} AS importe
        )
        """)

    grupos_sql = ",\n".join(grupos)

    query = f"""
    WITH base AS (
        SELECT
            tran_period,
            tienda_name,
            depart_name,
            fam_name,
            subfam_name,
            tran_channel,
            consolidated_profile2,
            prod_brand_type,

            tarjeta.banco,
            tarjeta.producto,
            tarjeta.meses,
            tarjeta.importe

        FROM `{TABLA_TRANSACCIONAL}`,
        UNNEST([
            {grupos_sql}
        ]) AS tarjeta

        {filtro_periodos}
    )

    SELECT
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,

        COALESCE(NULLIF(TRIM(banco), ''), 'Sin dato registrado')
            AS banco,

        COALESCE(NULLIF(TRIM(producto), ''), 'Sin dato registrado')
            AS producto,

        COALESCE(
            CAST(meses AS STRING),
            'Sin dato registrado'
        ) AS meses,

        SUM(COALESCE(importe, 0)) AS importe

    FROM base

    WHERE importe IS NOT NULL

    GROUP BY
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,
        banco,
        producto,
        meses
    """

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # Validar los periodos solicitados antes de actualizar
    if periodos is not None:
        periodos_encontrados = set(
            df["tran_period"].dropna().astype(int).unique()
        )

        periodos_faltantes = set(periodos) - periodos_encontrados

        if periodos_faltantes:
            raise ValueError(
                f"Medios de pago: periodos sin datos: "
                f"{sorted(periodos_faltantes)}. "
                "No se actualizará el Parquet."
            )

    ruta = CARPETA_DATOS / "comercial_medios_pago.parquet"

    archivos_generados = guardar_parquets_mensuales(
        df=df,
        fuente="medios_pago",
        publicar=publicar,
        carpeta_destino=carpeta_destino
    )

    print(f"Archivos mensuales generados: {len(archivos_generados)}")
    print(f"Registros procesados: {len(df):,}")

# ==========================================
# PROMOCIONES, DESCUENTOS Y MARCAS
# ==========================================


def generar_promociones_marcas(periodos=None, publicar=True, carpeta_destino=None):
    """
    Origen:
        sod-mx-bi-sandbox.panel_tiendas.transaccional

    Destino GCS:
        comercial/comercial_promociones_marcas.parquet

    Uso:
        - Ventas por promoción
        - Ventas por motivo de descuento
        - Participación de marcas propias
        - Ranking de ventas netas por marca

    Incluye las dimensiones de los filtros comerciales.
    """

    print("Generando datos de promociones, descuentos y marcas...")

    client = conectar_bigquery()

    filtro_periodos = ""
    if periodos is not None:
        periodos_sql = ", ".join(str(int(p)) for p in periodos)
        filtro_periodos = f"WHERE tran_period IN ({periodos_sql})"

    query = f"""
    SELECT
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,

        COALESCE(
            NULLIF(TRIM(nombre_promocion), ''),
            'Sin promoción'
        ) AS nombre_promocion,

        COALESCE(
            NULLIF(TRIM(descripcion_motivo_descuento), ''),
            'Sin descuento'
        ) AS descripcion_motivo_descuento,

        COALESCE(
            NULLIF(TRIM(prod_brand_desc), ''),
            'Sin marca registrada'
        ) AS prod_brand_desc,

        SUM(COALESCE(tran_line_net_amt, 0)) AS ventas_netas

    FROM `{TABLA_TRANSACCIONAL}`

    {filtro_periodos}

    GROUP BY
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,
        nombre_promocion,
        descripcion_motivo_descuento,
        prod_brand_desc
    """

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # Validar los periodos solicitados antes de actualizar
    if periodos is not None:
        periodos_encontrados = set(
            df["tran_period"].dropna().astype(int).unique()
        )

        periodos_faltantes = set(periodos) - periodos_encontrados

        if periodos_faltantes:
            raise ValueError(
                f"Promociones y marcas: periodos sin datos: "
                f"{sorted(periodos_faltantes)}. "
                "No se actualizará el Parquet."
            )

    # Generar Parquet independientes por mes
    archivos_generados = guardar_parquets_mensuales(
        df=df,
        fuente="promociones_marcas",
        publicar=publicar,
        carpeta_destino=carpeta_destino
    )

    print(f"Archivos mensuales generados: {len(archivos_generados)}")
    print(f"Registros procesados: {len(df):,}")

# ==========================================
# IDENTIFICACIÓN DE CLIENTES Y NÚMERO DE COMPRA
# ==========================================

def generar_identificacion_y_compras(periodos=None, publicar=True, carpeta_destino=None):
    
    print("Generando identificación de clientes y número de compra...")

    client = conectar_bigquery()

    filtro_periodos = ""
    if periodos is not None:
        periodos_sql = ", ".join(str(int(p)) for p in periodos)
        filtro_periodos = f"AND tran_period IN ({periodos_sql})"

    query = f"""
    SELECT
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,

        NULLIF(TRIM(tran_id), '') AS tran_id,

        NULLIF(TRIM(cust_rut_id), '') AS cust_rut_id,

        CASE
            WHEN cust_rut_id IS NULL
                OR TRIM(cust_rut_id) IN ('', '99')
            THEN 'No identificado'
            ELSE 'Identificado'
        END AS identificacion_clientes,

        COALESCE(
            NULLIF(TRIM(numero_compra_categoria), ''),
            'Desconocido'
        ) AS numero_compra_categoria,

        SUM(COALESCE(tran_line_net_amt, 0)) AS ventas_netas

    FROM `{TABLA_TRANSACCIONAL}`

    WHERE NULLIF(TRIM(tran_id), '') IS NOT NULL

    {filtro_periodos}

    GROUP BY
        tran_period,
        tienda_name,
        depart_name,
        fam_name,
        subfam_name,
        tran_channel,
        consolidated_profile2,
        prod_brand_type,
        tran_id,
        cust_rut_id,
        identificacion_clientes,
        numero_compra_categoria
    """

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # Validar los periodos solicitados antes de actualizar
    if periodos is not None:
        periodos_encontrados = set(
            df["tran_period"].dropna().astype(int).unique()
        )

        periodos_faltantes = set(periodos) - periodos_encontrados

        if periodos_faltantes:
            raise ValueError(
                f"Identificación y compras: periodos sin datos: "
                f"{sorted(periodos_faltantes)}. "
                "No se actualizará el Parquet."
            )

    # Generar Parquet independientes por mes
    archivos_generados = guardar_parquets_mensuales(
        df=df,
        fuente="identificacion_compras",
        publicar=publicar,
        carpeta_destino=carpeta_destino
    )

    print(f"Archivos mensuales generados: {len(archivos_generados)}")
    print(f"Registros procesados: {len(df):,}")

# ==========================================
# EJECUCIÓN MANUAL POR FUENTE
# ==========================================


def main():

    print("\n=== ACTUALIZACIÓN DE DATOS ===")
    print("1. Indicadores comerciales")
    print("2. Identificadores de un periodo")
    print("3. Identificadores de todos los periodos")
    print("4. Medios de pago")
    print("5. Promociones, descuentos y marcas")
    print("6. Actualizar todas las fuentes comerciales")
    print("7. Identificación de clientes y número de compra")
    print("0. Salir")

    opcion = input("\nSelecciona una opción: ").strip()

    if opcion == "1":
        generar_hoja_comercial()

    elif opcion == "2":
        periodo = int(input("Periodo YYYYMM: "))
        generar_identificadores_periodo(periodo)

    elif opcion == "3":
        for anio in [2025, 2026]:
            for mes in range(1, 13):
                generar_identificadores_periodo(anio * 100 + mes)

    elif opcion == "4":
        generar_medios_pago()

    elif opcion == "5":
        generar_promociones_marcas()

    elif opcion == "6":
        generar_hoja_comercial()
        generar_medios_pago()
        generar_promociones_marcas()

        for anio in [2025, 2026]:
            for mes in range(1, 13):
                generar_identificadores_periodo(anio * 100 + mes)

    elif opcion == "7":
        generar_identificacion_y_compras()

    elif opcion == "0":
        print("Saliendo sin actualizar datos.")

    else:
        print("Opción no válida.")


if __name__ == "__main__":
    main()

# ==========================================
# DEVOLUCIONES - EXTRACCIÓN Y ALMACENAMIENTO
# ==========================================

def generar_devoluciones(publicar=False, carpeta_destino=None):

    print("Iniciando actualización de Devoluciones...")

    client = conectar_bigquery()

    query = f"""
        SELECT
            fecha_devolucion,
            nombre_tienda,
            motivo_devolucion,
            departamento,
            familia,
            tipo_marca,
            origen_producto,
            piezas,
            venta
        FROM `{PROYECTO}.{DATASET}.devoluciones`
    """

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    df["piezas"] = pd.to_numeric(
        df["piezas"],
        errors="raise"
    )

    df["venta"] = pd.to_numeric(
        df["venta"],
        errors="raise"
    )

    print(f"Registros descargados: {len(df):,}")
    print(f"Total piezas: {df['piezas'].sum():,.0f}")
    print(f"Total venta: ${df['venta'].sum():,.2f}")

    ruta = CARPETA_DATOS / "devoluciones.parquet"
    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(
        ruta,
        index=False,
        compression="snappy"
    )

    if publicar:
        subir_a_storage(
            ruta_local=ruta,
            ruta_gcs="devoluciones/devoluciones.parquet",
            publicar=True
        )

    print("Devoluciones actualizadas correctamente.")
    return ruta

# ==========================================
# INVENTARIO - EXTRACCIÓN Y ALMACENAMIENTO
# ==========================================

def generar_inventario(publicar=False, carpeta_destino=None):

    print("Iniciando actualización de Inventarios...")

    client = conectar_bigquery()

    query = f"""
        SELECT
            FECHA_SNAPSHOT,
            nombre_tienda,
            hier_family_name,
            hier_subfamily_name,
            inventory_type_desc,
            ON_HAND_COST_AMT,
            ON_HAND_QTY,
            TO_IN_TRANSIT_QTY,
            TO_IN_TRANSIT_COST_AMT,
            TOTAL,
            TOTAL_UNIDADES

        FROM `{PROYECTO}.{DATASET}.inventario`
    """

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )


    # ======================================
    # NORMALIZAR FECHA SNAPSHOT
    # ======================================

    df["FECHA_SNAPSHOT"] = (
        pd.to_datetime(
            df["FECHA_SNAPSHOT"],
            errors="raise"
        )
        .dt.strftime("%Y-%m-%d")
    )

    # ======================================
    # VALIDAR CAMPOS NUMÉRICOS
    # ======================================

    campos_numericos = [
        "ON_HAND_COST_AMT",
        "ON_HAND_QTY",
        "TO_IN_TRANSIT_QTY",
        "TO_IN_TRANSIT_COST_AMT",
        "TOTAL",
        "TOTAL_UNIDADES"
    ]

    for campo in campos_numericos:

        df[campo] = pd.to_numeric(
            df[campo],
            errors="raise"
        )

    # ======================================
    # VALIDAR RESULTADOS
    # ======================================

    print(f"Registros descargados: {len(df):,}")

    print(
        f"Inventario físico: "
        f"${df['ON_HAND_COST_AMT'].sum():,.2f}"
    )

    print(
        f"Inventario en tránsito: "
        f"${df['TO_IN_TRANSIT_COST_AMT'].sum():,.2f}"
    )

    print(
        f"Unidades físicas: "
        f"{df['ON_HAND_QTY'].sum():,.0f}"
    )

    print(
        f"Unidades en tránsito: "
        f"{df['TO_IN_TRANSIT_QTY'].sum():,.0f}"
    )

    # ======================================
    # GENERAR PARQUET
    # ======================================

    ruta = CARPETA_DATOS / "inventario.parquet"
    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(
        ruta,
        index=False,
        compression="snappy"
    )

    print(f"Archivo generado: {ruta}")

    # ======================================
    # SUBIR A GOOGLE CLOUD STORAGE
    # ======================================

    if publicar:
        subir_a_storage(
            ruta_local=ruta,
            ruta_gcs="inventario/inventario.parquet",
            publicar=True
        )

    print("Inventarios actualizados correctamente.")
    return ruta

# ==========================================
# TRÁFICO EN TIENDAS - EXTRACCIÓN Y ALMACENAMIENTO
# ==========================================

def generar_trafico(publicar=False, carpeta_destino=None):

    print("Iniciando actualización de Tráfico en tiendas...")

    client = conectar_bigquery()

    # ======================================
    # CONSULTA BIGQUERY
    # ======================================

    query = f"""
        SELECT
            Anio,
            Mes,
            Nombre_Tienda,
            Entradas,
            Factor

        FROM `{PROYECTO}.{DATASET}.trafico`
    """

    print("Ejecutando consulta en BigQuery...")

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # ======================================
    # VALIDAR CAMPOS NUMÉRICOS
    # ======================================

    df["Anio"] = pd.to_numeric(
        df["Anio"],
        errors="raise"
    )

    df["Entradas"] = pd.to_numeric(
        df["Entradas"],
        errors="raise"
    )

    df["Factor"] = pd.to_numeric(
        df["Factor"],
        errors="raise"
    )

    # ======================================
    # VALIDAR RESULTADOS
    # ======================================

    print(f"Registros descargados: {len(df):,}")

    print(
        f"Total entradas: "
        f"{df['Entradas'].sum():,.0f}"
    )

    print(
        f"Total factor: "
        f"{df['Factor'].sum():,.2f}"
    )

    print(
        f"Años disponibles: "
        f"{sorted(df['Anio'].dropna().unique().tolist())}"
    )

    # ======================================
    # GENERAR ARCHIVO PARQUET
    # ======================================

    ruta = CARPETA_DATOS / "trafico.parquet"
    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(
        ruta,
        index=False,
        compression="snappy"
    )

    print(f"Archivo generado: {ruta}")

    # ======================================
    # SUBIR A GOOGLE CLOUD STORAGE
    # ======================================

    if publicar:
        subir_a_storage(
            ruta_local=ruta,
            ruta_gcs="trafico/trafico.parquet",
            publicar=True
        )

    print("Tráfico en tiendas actualizado correctamente.")
    return ruta

   # ==========================================
# SURTIDO - EXTRACCIÓN Y ALMACENAMIENTO
# ==========================================

def generar_surtido(publicar=False, carpeta_destino=None):

    print("Iniciando actualización de Surtido...")

    client = conectar_bigquery()

    # ======================================
    # CONSULTA BIGQUERY
    # ======================================

    query = f"""
        SELECT
            CAST(FECHA_SNAPSHOT AS STRING) AS FECHA_SNAPSHOT,
            TIENDA,
            TIENDA_CON_NUMERO,
            DEPARTAMENTO,
            FAMILIA,
            SUB_FAMILIA,
            surtido_nuevo,
            total_skus

        FROM `{PROYECTO}.{DATASET}.surtido`
    """

    print("Ejecutando consulta en BigQuery...")

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # ======================================
    # VALIDAR CAMPOS NUMÉRICOS
    # ======================================

    df["total_skus"] = pd.to_numeric(
        df["total_skus"],
        errors="raise"
    )

    # ======================================
    # VALIDAR RESULTADOS
    # ======================================

    print(f"Registros descargados: {len(df):,}")

    print(
        f"Total SKU: "
        f"{df['total_skus'].sum():,.0f}"
    )

    print(
        "Snapshots disponibles:"
    )

    for fecha in sorted(
        df["FECHA_SNAPSHOT"].dropna().unique().tolist()
    ):
        print(f"  - {fecha}")

    # ======================================
    # GENERAR ARCHIVO PARQUET
    # ======================================

    ruta = CARPETA_DATOS / "surtido.parquet"
    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(
        ruta,
        index=False,
        compression="snappy"
    )

    print(f"Archivo generado: {ruta}")

    # ======================================
    # SUBIR A GOOGLE CLOUD STORAGE
    # ======================================

    if publicar:
        subir_a_storage(
            ruta_local=ruta,
            ruta_gcs="surtido/surtido.parquet",
            publicar=True
        )

    print("Surtido actualizado correctamente.")
    return ruta

# ==========================================
# NPS - EXTRACCIÓN Y ALMACENAMIENTO
# ==========================================

def generar_nps(publicar=False, carpeta_destino=None):
    """
    Origen:
        sod-mx-bi-sandbox.panel_tiendas.nps

    Destino GCS:
        nps/nps.parquet

    Conserva el detalle original para
    calcular promedios dinámicos con DuckDB.
    """

    print("Iniciando actualización de NPS...")

    client = conectar_bigquery()

    # ======================================
    # CONSULTA BIGQUERY
    # ======================================

    query = f"""
        SELECT
            country,
            Marca,
            fecha_respuesta,
            nps,
            sentiment,
            categoria,
            Tipo_Encuesta,
            Canal_venta,
            Punto_contacto,
            tienda,
            e_sdm_unit,
            a_surveyid

        FROM `{PROYECTO}.{DATASET}.nps`
    """

    print("Ejecutando consulta en BigQuery...")

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # ======================================
    # VALIDAR CAMPO NUMÉRICO
    # ======================================

    df["nps"] = pd.to_numeric(
        df["nps"],
        errors="raise"
    )

    # ======================================
    # VALIDAR RESULTADOS
    # ======================================

    print(f"Registros descargados: {len(df):,}")

    print(
        f"NPS promedio general: "
        f"{df['nps'].mean():,.2f}"
    )

    print(
        f"Encuestas con NPS válido: "
        f"{df['nps'].notna().sum():,}"
    )

    # ======================================
    # GENERAR ARCHIVO PARQUET
    # ======================================

    ruta = CARPETA_DATOS / "nps.parquet"
    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(
        ruta,
        index=False,
        compression="snappy"
    )

    print(f"Archivo generado: {ruta}")

    # ======================================
    # SUBIR A GOOGLE CLOUD STORAGE
    # ======================================

    if publicar:
        subir_a_storage(
            ruta_local=ruta,
            ruta_gcs="nps/nps.parquet",
            publicar=True
        )

    print("NPS actualizado correctamente.")
    return ruta

# ==========================================
# NPS - GENERACIÓN DE INDICADORES AGREGADOS
# ==========================================

def generar_indicadores_nps(publicar=False, carpeta_destino=None):
    """
    Origen:
        sod-mx-bi-sandbox.panel_tiendas.nps

    Destino GCS:
        nps/nps_indicadores.parquet

    Uso:
        - NPS promedio por tienda
        - NPS promedio por familia
        - NPS promedio por punto de contacto
        - Distribución de sentimiento

    Conserva las dimensiones necesarias
    para aplicar filtros combinados.
    """

    print("Iniciando generación de indicadores NPS...")

    client = conectar_bigquery()

    # ======================================
    # CONSULTA AGREGADA EN BIGQUERY
    # ======================================

    query = f"""
        SELECT
            fecha_respuesta,
            categoria,
            tienda,
            Punto_contacto,
            sentiment,

            SUM(nps) AS suma_nps,

            COUNT(nps) AS respuestas_nps,

            COUNT(*) AS total_encuestas

        FROM `{PROYECTO}.{DATASET}.nps`

        GROUP BY
            fecha_respuesta,
            categoria,
            tienda,
            Punto_contacto,
            sentiment
    """

    print("Ejecutando agrupación NPS en BigQuery...")

    df = client.query(query).to_dataframe(
        create_bqstorage_client=False
    )

    # ======================================
    # VALIDAR CAMPOS NUMÉRICOS
    # ======================================

    campos_numericos = [
        "suma_nps",
        "respuestas_nps",
        "total_encuestas"
    ]

    for campo in campos_numericos:

        df[campo] = pd.to_numeric(
            df[campo],
            errors="raise"
        )

    # ======================================
    # VALIDAR RESULTADOS
    # ======================================

    total_registros = df["total_encuestas"].sum()

    total_respuestas = df["respuestas_nps"].sum()

    suma_nps = df["suma_nps"].sum()

    nps_promedio = (
        suma_nps / total_respuestas
        if total_respuestas > 0
        else 0
    )

    print(f"Registros agregados: {len(df):,}")

    print(f"Encuestas originales: {total_registros:,.0f}")

    print(f"Respuestas NPS válidas: {total_respuestas:,.0f}")

    print(f"NPS promedio general: {nps_promedio:,.2f}")

    # ======================================
    # GENERAR PARQUET
    # ======================================

    ruta = CARPETA_DATOS / "nps_indicadores.parquet"
    if carpeta_destino is not None:
        ruta = Path(carpeta_destino) / ruta.name

    df.to_parquet(
        ruta,
        index=False,
        compression="snappy"
    )

    print(f"Archivo generado: {ruta}")

    # ======================================
    # SUBIR A GOOGLE CLOUD STORAGE
    # ======================================

    if publicar:
        subir_a_storage(
            ruta_local=ruta,
            ruta_gcs="nps/nps_indicadores.parquet",
            publicar=True
        )

    print("Indicadores NPS actualizados correctamente.")
    return ruta



# ==========================================
# FINANZAS - P&L MENSUAL INDEPENDIENTE
# ==========================================
FINANZAS_METRICAS = {'ingreso_transaccional': 'tran_line_net_amt', 'fee_cmr': 'total_fee_cmr', 'subarriendos': 'subarriendo_total', 'ingresos_explotacion': 'ingresos_de_explotacion', 'costo_transaccional': 'prod_cost_amt', 'rebates': 'rebates', 'merma': 'merma', 'obsoletos': 'obsoletos', 'comision_msi': 'total_comision_msi', 'notas_credito': 'notas_credito', 'pronto_pago': 'pronto_pago', 'rebate_variable': '5801003000_desc_comerciales_volumen_variable', 'provision_inventarios': '5001100032_provision_de_diferencias_de_inventarios', 'costos_explotacion': 'costos_de_explotacion', 'margen_comercial': 'margen_comercial', 'margen_bruto': 'margen_bruto', 'remuneraciones': 'remuneraciones', 'depreciacion': 'depreciacion', 'publicidad': 'publicidad', 'ocupacion': 'ocupacion', 'operaciones': 'operaciones', 'logistica': 'logistica', 'tecnologia': 'tecnologia', 'otros_gav': 'otros_gav', 'gav_total': 'gav', 'resultado_operacional': 'resultado_operacional', 'ebitda': 'ebitda', 'ebitdar': 'ebitdar'}
FINANZAS_DIMENSIONES = (
    "tran_period", "tienda_name", "depart_name", "fam_name",
    "subfam_name", "tran_channel"
)

def generar_finanzas_pnl(periodos=None, publicar=False, carpeta_destino=None):
    """Prepara archivos mensuales. Por defecto NO publica en GCS."""
    from google.cloud import bigquery
    if periodos is None:
        periodos = obtener_periodos_disponibles()
    periodos = sorted(set(int(p) for p in periodos))
    if not periodos:
        raise ValueError("No hay periodos financieros seleccionados.")
    for periodo in periodos:
        if periodo < 200001 or periodo % 100 not in range(1, 13):
            raise ValueError(f"Periodo financiero inválido: {periodo}")
    columnas = list(FINANZAS_DIMENSIONES)
    sumas = [
        f"SUM(COALESCE(`{campo}`, 0)) AS {alias}"
        for alias, campo in FINANZAS_METRICAS.items()
    ]
    # m2 es una dimensión física de tienda, no un importe transaccional.
    seleccion = ",\n".join(columnas + sumas + ["MAX(m2) AS m2_referencia"])
    agrupacion = ", ".join(columnas)
    query = f"""
        SELECT {seleccion}
        FROM `{TABLA_TRANSACCIONAL}`
        WHERE tran_period IN UNNEST(@periodos)
        GROUP BY {agrupacion}
    """
    job_config = bigquery.QueryJobConfig(query_parameters=[
        bigquery.ArrayQueryParameter("periodos", "INT64", periodos)
    ])
    df = conectar_bigquery().query(query, job_config=job_config).to_dataframe(
        create_bqstorage_client=False
    )
    if df.empty:
        raise ValueError("BigQuery no devolvió datos financieros.")
    encontrados = set(df["tran_period"].dropna().astype(int).unique())
    if encontrados != set(periodos):
        raise ValueError(f"Periodos financieros faltantes: {sorted(set(periodos)-encontrados)}")
    destino = Path(carpeta_destino) if carpeta_destino is not None else CARPETA_DATOS
    destino.mkdir(parents=True, exist_ok=True)
    archivos = []
    for periodo, grupo in df.groupby("tran_period"):
        periodo = int(periodo)
        ruta = destino / f"finanzas_pnl_{periodo}.parquet"
        grupo.to_parquet(ruta, index=False, compression="snappy")
        ruta_gcs = f"finanzas/finanzas_pnl/tran_period={periodo}/finanzas_pnl.parquet"
        if publicar:
            subir_a_storage(ruta, ruta_gcs, publicar=True)
        archivos.append((ruta.name, ruta_gcs))
        print(f"Finanzas {periodo}: {len(grupo):,} filas preparadas")
    return archivos
