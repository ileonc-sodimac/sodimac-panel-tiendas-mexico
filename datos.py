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
# CONEXIÓN A BIGQUERY
# ==========================================

def conectar_bigquery():
    return bigquery.Client(project=PROYECTO)

# ==========================================
# ALMACENAMIENTO EN GOOGLE CLOUD STORAGE
# ==========================================

def subir_a_storage(ruta_local, ruta_gcs):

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

def generar_hoja_comercial():
    """
    Genera los indicadores comerciales agregados
    por periodo, tienda, departamento, familia,
    subfamilia, canal y segmento.
    """

    print("Iniciando generación de Hoja Comercial...")

    client = conectar_bigquery()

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

    ruta = CARPETA_DATOS / "comercial_indicadores.parquet"

    # Guardar temporalmente el resultado en Parquet
    df.to_parquet(ruta, index=False)

    print(f"Archivo generado: {ruta}")
    print(f"Registros descargados: {len(df):,}")

    # Subir el archivo a Google Cloud Storage
    subir_a_storage(
        ruta_local=ruta,
        ruta_gcs="comercial/comercial_indicadores.parquet"
    )

    print("Hoja Comercial generada y almacenada correctamente.")

# ==========================================
# IDENTIFICADORES POR PERIODO
# ==========================================

def generar_identificadores_periodo(periodo):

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

    ruta = CARPETA_DATOS / f"identificadores_{periodo}.parquet"

    df.to_parquet(ruta, index=False)

    print(f"Registros generados: {len(df):,}")
    print(f"Archivo local: {ruta}")

    subir_a_storage(
        ruta_local=ruta,
        ruta_gcs=(
            f"comercial/identificadores/"
            f"tran_period={periodo}/identificadores.parquet"
        )
    )

    print(f"Periodo {periodo} generado correctamente.")


# ==========================================
# MEDIOS DE PAGO
# ==========================================

def generar_medios_pago():

    print("Generando datos de medios de pago...")

    client = conectar_bigquery()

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

    ruta = CARPETA_DATOS / "comercial_medios_pago.parquet"

    df.to_parquet(ruta, index=False)

    print(f"Registros generados: {len(df):,}")

    subir_a_storage(
        ruta_local=ruta,
        ruta_gcs="comercial/comercial_medios_pago.parquet"
    )

    print("Medios de pago generados correctamente.")

# ==========================================
# PROMOCIONES, DESCUENTOS Y MARCAS
# ==========================================


def generar_promociones_marcas():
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

    ruta = CARPETA_DATOS / "comercial_promociones_marcas.parquet"

    df.to_parquet(ruta, index=False)

    print(f"Registros generados: {len(df):,}")
    print(f"Archivo local: {ruta}")

    subir_a_storage(
        ruta_local=ruta,
        ruta_gcs="comercial/comercial_promociones_marcas.parquet"
    )

    print("Promociones, descuentos y marcas generados correctamente.")

# ==========================================
# IDENTIFICACIÓN DE CLIENTES Y NÚMERO DE COMPRA
# ==========================================

def generar_identificacion_y_compras():

    print("Generando identificación de clientes y número de compra...")

    client = conectar_bigquery()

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

    ruta = CARPETA_DATOS / "comercial_identificacion_compras.parquet"

    df.to_parquet(ruta, index=False)

    print(f"Registros generados: {len(df):,}")

    subir_a_storage(
        ruta_local=ruta,
        ruta_gcs="comercial/comercial_identificacion_compras.parquet"
    )

    print("Archivo generado correctamente.")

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