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
        consolidated_profile2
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
# EJECUCIÓN MANUAL
# ==========================================

def main():
    
    generar_hoja_comercial()

    for anio in [2025, 2026]:
        for mes in range(1, 13):

            periodo = anio * 100 + mes

            generar_identificadores_periodo(periodo)


if __name__ == "__main__":
    main()