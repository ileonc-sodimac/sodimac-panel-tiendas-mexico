import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.io as pio
import duckdb
from lectura_datos import (
    cargar_medios_pago,
    obtener_parquets_periodos,
    consultar_parquet_comercial
)

st.set_page_config(
    page_title="Panel de Tiendas | Sodimac México",
    page_icon="📊",
    layout="wide"
)

# ==========================================
# TIPOGRAFÍA POPPINS PARA GRÁFICAS PLOTLY
# ==========================================

pio.templates["poppins"] = pio.templates["plotly"]

pio.templates["poppins"].layout.font.family = "Poppins, sans-serif"

pio.templates.default = "poppins"

# ==========================================
# TIPOGRAFÍA GLOBAL POPPINS Y COLOR CORPORATIVO
# ==========================================

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Poppins:wght@300;400;500;600;700&display=swap');

    html, body, [class*="css"], [data-testid="stApp"] {
        font-family: 'Poppins', sans-serif;
        color: #355371;
    }

    h1, h2, h3, h4, h5, h6,
    p, label, button, input, textarea {
        font-family: 'Poppins', sans-serif !important;
        color: #355371 !important;
    }
    </style>
    """,
    unsafe_allow_html=True
)

# ==========================================
# CONSULTA DE IDENTIFICACIÓN Y NÚMERO DE COMPRA
# ==========================================

def consultar_identificacion_compras_duckdb(
    consulta_sql,
    parametros=None
):
    return consultar_parquets_comerciales_mensuales(
        fuente="identificacion_compras",
        periodos=periodos_cargar,
        consulta_sql=consulta_sql,
        parametros=parametros
    )

# ==========================================
# CONSULTA DE INDICADORES COMERCIALES CON DUCKDB
# ==========================================

def consultar_indicadores_comerciales_duckdb(
    consulta_sql,
    parametros=None
):
    periodos = obtener_periodos_consulta_comercial()

    return consultar_indicadores_comerciales_mensuales(
        periodos,
        consulta_sql,
        parametros
    )

# ==========================================
# PERIODOS PARA CONSULTAS COMERCIALES
# ==========================================
def obtener_periodos_consulta_comercial():
    periodos = obtener_periodos_mensuales()

    if not periodos:
        raise ValueError(
            "No existen Parquet comerciales mensuales disponibles."
        )

    return periodos

# ==========================================
# CONSULTA MENSUAL DE INDICADORES COMERCIALES
# ==========================================
def consultar_indicadores_comerciales_mensuales(
    periodos,
    consulta_sql,
    parametros=None
):
    from lectura_datos import consultar_parquets_comerciales_mensuales

    return consultar_parquets_comerciales_mensuales(
        fuente="indicadores",
        periodos=periodos,
        consulta_sql=consulta_sql,
        parametros=parametros
    )

# ==========================================
# OPCIONES DE FILTROS COMERCIALES CON DUCKDB
# ==========================================

@st.cache_data(ttl=3600)
def obtener_opciones_filtros_duckdb():

    consulta = """
        SELECT DISTINCT
            tran_period,
            tienda_name,
            depart_name,
            fam_name,
            subfam_name,
            tran_channel,
            consolidated_profile2,
            prod_brand_type

        FROM {ruta_parquet}
    """

    return consultar_indicadores_comerciales_duckdb(
        consulta
    )

# ==========================================
# OPCIONES DE FILTROS DESDE PARQUET MENSUALES
# ==========================================
@st.cache_data(ttl=3600)
def obtener_opciones_filtros_mensuales(periodos):
    consulta = """
        SELECT DISTINCT
            tran_period,
            tienda_name,
            depart_name,
            fam_name,
            subfam_name,
            tran_channel,
            consolidated_profile2,
            prod_brand_type
        FROM {ruta_parquet}
    """

    return consultar_indicadores_comerciales_mensuales(
        periodos,
        consulta
    )

# ==========================================
# CONSULTA DE PRUEBA DE INDICADORES
# ==========================================

@st.cache_data(ttl=3600)
def probar_indicadores_duckdb():

    consulta = """
        SELECT
            SUM(ventas_netas) AS ventas_netas,
            SUM(contribucion_comercial) AS contribucion_comercial,
            SUM(unidades_vendidas) AS unidades_vendidas
        FROM {ruta_parquet}
        WHERE tran_period = ?
    """

    return consultar_indicadores_comerciales_duckdb(
        consulta,
        [202601]
    )

# ==========================================
# PERIODOS DISPONIBLES EN PARQUET MENSUALES
# ==========================================
from lectura_datos import obtener_periodos_comerciales_disponibles

@st.cache_data(ttl=3600)
def obtener_periodos_mensuales():
    return obtener_periodos_comerciales_disponibles()

# ==========================================
# CARGA DE OPCIONES COMERCIALES CON DUCKDB
# ==========================================

df_comercial = obtener_opciones_filtros_mensuales(
    obtener_periodos_consulta_comercial()
)

# ==========================================
# FILTROS DINÁMICOS PARA DUCKDB
# ==========================================

def consultar_identificadores_duckdb(rutas_parquet, filtros):

    condiciones = []
    parametros = []

    for campo, valores in filtros.items():

        if campo == "tran_period":
            continue

        if valores:

            marcadores = ", ".join(["?"] * len(valores))

            condiciones.append(
                f"{campo} IN ({marcadores})"
            )

            parametros.extend(valores)

    where_sql = (
        "WHERE " + " AND ".join(condiciones)
        if condiciones
        else ""
    )

    query = f"""
        SELECT
            COUNT(DISTINCT tran_id) AS transacciones,
            COUNT(DISTINCT cust_rut_id) AS clientes
        FROM read_parquet(?)
        {where_sql}
    """

    conexion = duckdb.connect()

    resultado = conexion.execute(
        query,
        [rutas_parquet] + parametros
    ).fetchone()

    conexion.close()

    return {
        "transacciones": int(resultado[0]),
        "clientes": int(resultado[1])
    }

# ==========================================
# AGRUPAMIENTO POR SEGMENTO CON DUCKDB
# ==========================================

def consultar_segmentos_duckdb(rutas_parquet, filtros):

    condiciones = []
    parametros = []

    for campo, valores in filtros.items():

        if campo == "tran_period":
            continue

        if valores:

            marcadores = ", ".join(["?"] * len(valores))

            condiciones.append(
                f"{campo} IN ({marcadores})"
            )

            parametros.extend(valores)

    where_sql = (
        "WHERE " + " AND ".join(condiciones)
        if condiciones
        else ""
    )

    query = f"""
        SELECT
            consolidated_profile2,
            COUNT(DISTINCT tran_id) AS transacciones,
            COUNT(DISTINCT cust_rut_id) AS clientes
        FROM read_parquet(?)
        {where_sql}
        GROUP BY consolidated_profile2
    """

    conexion = duckdb.connect()

    resultado = conexion.execute(
        query,
        [rutas_parquet] + parametros
    ).df()

    conexion.close()

    return resultado

# ==========================================
# AGRUPAMIENTO POR TIENDA CON DUCKDB
# ==========================================

def consultar_tiendas_duckdb(rutas_parquet, filtros):

    condiciones = []
    parametros = []

    for campo, valores in filtros.items():

        if campo == "tran_period":
            continue

        if valores:

            marcadores = ", ".join(["?"] * len(valores))

            condiciones.append(
                f"{campo} IN ({marcadores})"
            )

            parametros.extend(valores)

    where_sql = (
        "WHERE " + " AND ".join(condiciones)
        if condiciones
        else ""
    )

    query = f"""
        SELECT
            tienda_name,
            COUNT(DISTINCT tran_id) AS transacciones,
            COUNT(DISTINCT cust_rut_id) AS clientes
        FROM read_parquet(?)
        {where_sql}
        GROUP BY tienda_name
    """

    conexion = duckdb.connect()

    resultado = conexion.execute(
        query,
        [rutas_parquet] + parametros
    ).df()

    conexion.close()

    return resultado

# ==========================================
# FUNCIÓN DE VARIACIÓN AÑO ANTERIOR
# ==========================================

def calcular_variacion_aa(actual, anterior):

    if anterior == 0:
        return None

    return ((actual / anterior) - 1) * 100

# ==========================================
# CARGA DE MEDIOS DE PAGO
# ==========================================

@st.cache_data(ttl=3600)
def obtener_medios_pago():
    return cargar_medios_pago()

# ==========================================
# CARGA DE PROMOCIONES, DESCUENTOS Y MARCAS
# ==========================================

# ==========================================
# ENCABEZADO GENERAL CON LOGOTIPO
# ==========================================

col_titulo, col_logo = st.columns([5, 1], vertical_alignment="center")

with col_titulo:
    st.title("📊 Panel de Tiendas | Sodimac México")

with col_logo:
    st.image("assets/logo_dashboard.png", width=180)

st.write("Dashboard interactivo de indicadores comerciales, financieros y operacionales.")

# ==========================================
# FILTROS COMERCIALES
# ==========================================

tab1, tab2, tab3, tab4 = st.tabs([
    "📈 Ventas",
    "💰 Finanzas",
    "🔄 Devoluciones",
    "📦 Inventarios"
])

with tab1:
    st.markdown(
        "<h2 style='text-align:center;'>Ventas</h2>",
        unsafe_allow_html=True
    )
    st.markdown(
        "<h3 style='text-align:center;'>Filtros comerciales</h3>",
        unsafe_allow_html=True
    )

FILTROS = {
    "Periodo": "tran_period",
    "Tienda": "tienda_name",
    "Departamento": "depart_name",
    "Familia": "fam_name",
    "Subfamilia": "subfam_name",
    "Canal": "tran_channel",
    "Segmento": "consolidated_profile2",
    "Tipo de marca": "prod_brand_type"
}

selecciones = {}

with tab1:
    columnas_fila1 = st.columns(4)
    columnas_fila2 = st.columns(4)

for indice, (nombre, campo) in enumerate(FILTROS.items()):

    # Aplicar las selecciones anteriores para
    # mostrar únicamente opciones relacionadas
    df_opciones = df_comercial.copy()

    for campo_anterior, valores in selecciones.items():
        if valores:
            df_opciones = df_opciones[
                df_opciones[campo_anterior].isin(valores)
            ]

    opciones = sorted(
        df_opciones[campo].dropna().unique().tolist()
    )

    if indice < 4:
        columna_actual = columnas_fila1[indice]
    else:
        columna_actual = columnas_fila2[indice - 4]

    with columna_actual:

        st.markdown(
            f"<div style='text-align:center; font-weight:600;'>"
            f"{nombre}</div>",
            unsafe_allow_html=True
        )

        seleccion = st.multiselect(
            label=nombre,
            options=opciones,
            default=[],
            key=f"filtro_{campo}",
            label_visibility="collapsed",
            format_func=(
                lambda valor: (
                    "Marca propia" if valor == True
                    else "Otras marcas" if valor == False
                    else "Sin clasificar"
                )
                if campo == "prod_brand_type"
                else str(valor)
            )
        )

    selecciones[campo] = seleccion


# ==========================================
# APLICAR FILTROS
# ==========================================

# ==========================================
# PERIODOS AÑO ANTERIOR
# ==========================================

periodos_disponibles = sorted(
    int(p) for p in df_comercial["tran_period"].dropna().unique()
)

periodos_seleccionados = selecciones.get("tran_period", [])

if periodos_seleccionados:
    periodos_cargar = [int(p) for p in periodos_seleccionados]
else:
    periodos_cargar = periodos_disponibles

periodos_aa = [
    periodo - 100
    for periodo in periodos_cargar
    if (periodo - 100) in periodos_disponibles
]

# ==========================================
# FILTROS COMERCIALES PARA DUCKDB
# ==========================================

condiciones_comerciales = []
parametros_comerciales = []

for campo, valores in selecciones.items():

    if valores:

        marcadores = ", ".join(["?"] * len(valores))

        condiciones_comerciales.append(
            f"{campo} IN ({marcadores})"
        )

        parametros_comerciales.extend(valores)


where_comerciales = (
    "WHERE " + " AND ".join(condiciones_comerciales)
    if condiciones_comerciales
    else ""
)

# ==========================================
# INDICADORES COMERCIALES FILTRADOS CON DUCKDB
# ==========================================

consulta_indicadores_filtrados = f"""
    SELECT
        SUM(ventas_netas) AS ventas_netas,
        SUM(contribucion_comercial) AS contribucion_comercial,
        SUM(unidades_vendidas) AS unidades_vendidas

    FROM {{ruta_parquet}}

    {where_comerciales}
"""

indicadores_filtrados_duckdb = consultar_indicadores_comerciales_duckdb(
    consulta_indicadores_filtrados,
    parametros_comerciales
)

# ==========================================
# EVOLUCIÓN MENSUAL DE VENTAS CON DUCKDB
# ==========================================

consulta_ventas_mensuales = f"""
    SELECT
        tran_period,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_comerciales}

    GROUP BY tran_period

    ORDER BY tran_period
"""

ventas_mensuales_duckdb = consultar_indicadores_comerciales_duckdb(
    consulta_ventas_mensuales,
    parametros_comerciales
)

# ==========================================
# INDICADORES POR SEGMENTO CON DUCKDB
# ==========================================

consulta_segmentos_comerciales = f"""
    SELECT
        consolidated_profile2,
        SUM(ventas_netas) AS ventas_netas,
        SUM(contribucion_comercial) AS contribucion_comercial,
        SUM(unidades_vendidas) AS unidades_vendidas

    FROM {{ruta_parquet}}

    {where_comerciales}

    GROUP BY consolidated_profile2
"""

segmentos_comerciales_duckdb = consultar_indicadores_comerciales_duckdb(
    consulta_segmentos_comerciales,
    parametros_comerciales
)

# ==========================================
# VENTAS NETAS POR SUBCANAL CON DUCKDB
# ==========================================

consulta_ventas_subcanal = f"""
    SELECT
        tran_sub_channel2_desc,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_comerciales}

    GROUP BY tran_sub_channel2_desc

    ORDER BY ventas_netas DESC
"""

ventas_subcanal_duckdb = consultar_indicadores_comerciales_duckdb(
    consulta_ventas_subcanal,
    parametros_comerciales
)

# ==========================================
# INDICADORES COMERCIALES POR TIENDA CON DUCKDB
# ==========================================

consulta_tiendas_comerciales = f"""
    SELECT
        tienda_name,
        SUM(ventas_netas) AS ventas_netas,
        SUM(contribucion_comercial) AS contribucion_comercial,
        SUM(unidades_vendidas) AS unidades_vendidas

    FROM {{ruta_parquet}}

    {where_comerciales}

    GROUP BY tienda_name
"""

tiendas_comerciales_duckdb = consultar_indicadores_comerciales_duckdb(
    consulta_tiendas_comerciales,
    parametros_comerciales
)

# ==========================================
# INDICADORES AÑO ANTERIOR CON DUCKDB
# ==========================================

condiciones_aa = []
parametros_aa = []

if periodos_aa:

    marcadores_periodos = ", ".join(
        ["?"] * len(periodos_aa)
    )

    condiciones_aa.append(
        f"tran_period IN ({marcadores_periodos})"
    )

    parametros_aa.extend(periodos_aa)

    # Aplicar los mismos filtros comerciales,
    # excepto el periodo actual
    for campo, valores in selecciones.items():

        if campo != "tran_period" and valores:

            marcadores = ", ".join(
                ["?"] * len(valores)
            )

            condiciones_aa.append(
                f"{campo} IN ({marcadores})"
            )

            parametros_aa.extend(valores)

    where_aa = "WHERE " + " AND ".join(condiciones_aa)

    consulta_indicadores_aa = f"""
        SELECT
            SUM(ventas_netas) AS ventas_netas,
            SUM(contribucion_comercial) AS contribucion_comercial,
            SUM(unidades_vendidas) AS unidades_vendidas

        FROM {{ruta_parquet}}

        {where_aa}
    """

    indicadores_aa_duckdb = consultar_indicadores_comerciales_duckdb(
        consulta_indicadores_aa,
        parametros_aa
    )

else:

    indicadores_aa_duckdb = pd.DataFrame([{
        "ventas_netas": 0,
        "contribucion_comercial": 0,
        "unidades_vendidas": 0
    }])

# ==========================================
# ASIGNAR INDICADORES AÑO ANTERIOR
# ==========================================

ventas_netas_aa = float(
    indicadores_aa_duckdb["ventas_netas"].fillna(0).iloc[0]
)

contribucion_aa = float(
    indicadores_aa_duckdb["contribucion_comercial"].fillna(0).iloc[0]
)

unidades_aa = float(
    indicadores_aa_duckdb["unidades_vendidas"].fillna(0).iloc[0]
)

# ==========================================
# IDENTIFICADORES FILTRADOS
# ==========================================

periodos_disponibles = sorted(
    df_comercial["tran_period"].dropna().unique().tolist()
)

periodos_seleccionados = selecciones.get(
    "tran_period", []
)

if periodos_seleccionados:
    periodos_cargar = periodos_seleccionados
else:
    periodos_cargar = periodos_disponibles

# ==========================================
# PRUEBA DE DUCKDB CON CACHÉ LOCAL
# ==========================================

rutas_parquet = obtener_parquets_periodos(
    periodos_cargar
)

# ==========================================
# CONTEOS DISTINTOS CON DUCKDB
# ==========================================

# Calcular directamente desde los archivos Parquet
# aplicando los filtros seleccionados
resultado_nuevo = consultar_identificadores_duckdb(
    rutas_parquet,
    selecciones
)

# Asignar los resultados a los indicadores
transacciones = resultado_nuevo["transacciones"]
clientes = resultado_nuevo["clientes"]

# ==========================================
# TRANSACCIONES Y CLIENTES AÑO ANTERIOR
# ==========================================

if periodos_aa:
    
    rutas_parquet_aa = obtener_parquets_periodos(
        periodos_aa
    )

    resultado_aa = consultar_identificadores_duckdb(
        rutas_parquet_aa,
        selecciones
    )

    transacciones_aa = resultado_aa["transacciones"]
    clientes_aa = resultado_aa["clientes"]

else:

    transacciones_aa = 0
    clientes_aa = 0


ticket_promedio_aa = (
    ventas_netas_aa / transacciones_aa
    if transacciones_aa > 0
    else 0
)

# ==========================================
# MEDIOS DE PAGO FILTRADOS CON DUCKDB
# ==========================================

condiciones_pago = []
parametros_pago = []

for campo, valores in selecciones.items():

    if valores:

        marcadores = ", ".join(["?"] * len(valores))

        condiciones_pago.append(
            f"{campo} IN ({marcadores})"
        )

        parametros_pago.extend(valores)


where_pago = (
    "WHERE " + " AND ".join(condiciones_pago)
    if condiciones_pago
    else ""
)


consulta_pago = f"""
    SELECT
        banco,
        producto,
        meses,
        SUM(importe) AS importe

    FROM {{ruta_parquet}}

    {where_pago}

    GROUP BY
        banco,
        producto,
        meses
"""


from lectura_datos import consultar_parquets_comerciales_mensuales

df_medios_pago = consultar_parquets_comerciales_mensuales(
    fuente="medios_pago",
    periodos=periodos_cargar,
    consulta_sql=consulta_pago,
    parametros=parametros_pago
)

# ==========================================
# CONSULTA DE PROMOCIONES Y MARCAS CON DUCKDB
# ==========================================

def consultar_promociones_marcas_duckdb(
    consulta_sql,
    parametros=None
):
    return consultar_parquets_comerciales_mensuales(
        fuente="promociones_marcas",
        periodos=periodos_cargar,
        consulta_sql=consulta_sql,
        parametros=parametros
    )

# ==========================================
# FILTROS DE PROMOCIONES Y MARCAS
# ==========================================

condiciones_promociones = []
parametros_promociones = []

for campo, valores in selecciones.items():

    if valores:

        marcadores = ", ".join(["?"] * len(valores))

        condiciones_promociones.append(
            f"{campo} IN ({marcadores})"
        )

        parametros_promociones.extend(valores)


where_promociones = (
    "WHERE " + " AND ".join(condiciones_promociones)
    if condiciones_promociones
    else ""
)

# ==========================================
# VENTAS POR PROMOCIÓN CON DUCKDB
# ==========================================

consulta_ventas_promocion = f"""
    SELECT
        nombre_promocion,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_promociones}

    GROUP BY nombre_promocion
"""

ventas_promocion_duckdb = consultar_promociones_marcas_duckdb(
    consulta_ventas_promocion,
    parametros_promociones
)

# ==========================================
# VENTAS POR MOTIVO DE DESCUENTO CON DUCKDB
# ==========================================

consulta_ventas_descuento = f"""
    SELECT
        descripcion_motivo_descuento,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_promociones}

    GROUP BY descripcion_motivo_descuento
"""

ventas_descuento_duckdb = consultar_promociones_marcas_duckdb(
    consulta_ventas_descuento,
    parametros_promociones
)

# ==========================================
# PARTICIPACIÓN DE MARCAS PROPIAS CON DUCKDB
# ==========================================

consulta_tipo_marca = f"""
    SELECT
        prod_brand_type,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_promociones}

    GROUP BY prod_brand_type
"""

ventas_tipo_marca_duckdb = consultar_promociones_marcas_duckdb(
    consulta_tipo_marca,
    parametros_promociones
)

# ==========================================
# RANKING DE MARCAS CON DUCKDB
# ==========================================

consulta_ranking_marcas = f"""
    SELECT
        prod_brand_desc,
        prod_brand_type,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_promociones}

    GROUP BY
        prod_brand_desc,
        prod_brand_type
"""

ranking_marcas_duckdb = consultar_promociones_marcas_duckdb(
    consulta_ranking_marcas,
    parametros_promociones
)

# ==========================================
# IDENTIFICACIÓN DE CLIENTES CON DUCKDB
# ==========================================

consulta_identificacion_clientes = f"""
    SELECT
        identificacion_clientes,
        COUNT(*) AS combinaciones_distintas

    FROM (
        SELECT DISTINCT
            tran_id,
            cust_rut_id,
            identificacion_clientes

        FROM {{ruta_parquet}}

        {where_comerciales}
    )

    GROUP BY identificacion_clientes
"""

identificacion_clientes_duckdb = consultar_identificacion_compras_duckdb(
    consulta_identificacion_clientes,
    parametros_comerciales
)

# ==========================================
# VENTAS POR NÚMERO DE COMPRA CON DUCKDB
# ==========================================

consulta_numero_compra = f"""
    SELECT
        numero_compra_categoria,
        SUM(ventas_netas) AS ventas_netas

    FROM {{ruta_parquet}}

    {where_comerciales}

    GROUP BY numero_compra_categoria
"""

numero_compra_duckdb = consultar_identificacion_compras_duckdb(
    consulta_numero_compra,
    parametros_comerciales
)

with tab1:

    # ======================================
    # CALCULAR INDICADORES FILTRADOS
    # ======================================

    ventas_netas = float(
        indicadores_filtrados_duckdb["ventas_netas"].fillna(0).iloc[0]
    )

    contribucion = float(
        indicadores_filtrados_duckdb["contribucion_comercial"].fillna(0).iloc[0]
    )

    unidades = float(
        indicadores_filtrados_duckdb["unidades_vendidas"].fillna(0).iloc[0]
    )

    # ======================================
    # CALCULAR TICKET PROMEDIO
    # ======================================

    ticket_promedio = (
        ventas_netas / transacciones
        if transacciones > 0
        else 0
    )

    # ======================================
    # FUNCIÓN PARA MOSTRAR MÉTRICAS AA
    # ======================================

    def mostrar_metrica_aa(nombre, actual, anterior, moneda=False):
    
        variacion = calcular_variacion_aa(actual, anterior)

        if moneda:
            valor_actual = f"${actual:,.0f}"
            valor_anterior = f"${anterior:,.0f}"
        else:
            valor_actual = f"{actual:,.0f}"
            valor_anterior = f"{anterior:,.0f}"

        if variacion is None:
            color = "#808080"
            simbolo = "●"
            texto = f"AA: {valor_anterior} | Sin comparación"

        elif variacion > 0:
            color = "#16A34A"
            simbolo = "▲"
            texto = f"AA: {valor_anterior} | {simbolo} {variacion:+.1f}%"

        elif variacion < 0:
            color = "#DC2626"
            simbolo = "▼"
            texto = f"AA: {valor_anterior} | {simbolo} {variacion:+.1f}%"

        else:
            color = "#EAB308"
            simbolo = "●"
            texto = f"AA: {valor_anterior} | {simbolo} 0.0%"

        html = (
            f'<div style="background-color:var(--secondary-background-color);'
            f'border:1px solid #E5E7EB;'
            f'border-radius:12px;'
            f'padding:18px;'
            f'margin-bottom:12px;">'

            f'<div style="font-size:16px;'
            f'color:var(--text-color);'
            f'text-align:center;'
            f'margin-bottom:8px;">'
            f'{nombre}</div>'

            f'<div style="font-size:32px;'
            f'font-weight:700;'
            f'color:var(--text-color);'
            f'text-align:center;'
            f'margin-bottom:8px;">'
            f'{valor_actual}</div>'

            f'<div style="font-size:14px;'
            f'color:{color};'
            f'font-weight:600;'
            f'text-align:center;">'
            f'{texto}</div>'

            f'</div>'
        )

        st.markdown(
            html,
            unsafe_allow_html=True
        )

    # ======================================
    # MOSTRAR INDICADORES
    # ======================================

    col1, col2, col4 = st.columns(3)

    with col1:
        mostrar_metrica_aa(
            "Ventas netas",
            ventas_netas,
            ventas_netas_aa,
            moneda=True
        )

    with col2:
        mostrar_metrica_aa(
            "Contribución comercial",
            contribucion,
            contribucion_aa,
            moneda=True
        )

    with col4:
        mostrar_metrica_aa(
            "Transacciones",
            transacciones,
            transacciones_aa
        )

    col5, col6, col7 = st.columns(3)

    with col5:
        mostrar_metrica_aa(
            "Clientes",
            clientes,
            clientes_aa
        )

    with col6:
        mostrar_metrica_aa(
            "Ticket promedio",
            ticket_promedio,
            ticket_promedio_aa,
            moneda=True
        )

    with col7:
        mostrar_metrica_aa(
            "Unidades vendidas",
            unidades,
            unidades_aa
        )

    st.caption(
        "Nota: Las comparaciones contra el año anterior únicamente "
        "están disponibles para periodos a partir de enero de 2026 "
        "(202601). Los periodos anteriores se consideran con valor "
        "AA igual a cero."
    )

    # ======================================
    # EVOLUCIÓN MENSUAL DE VENTAS NETAS
    # ======================================

    st.markdown(
        "<h3 style='text-align:center;'>Evolución mensual de ventas netas</h3>",
        unsafe_allow_html=True
    )

    ventas_mensuales = ventas_mensuales_duckdb.copy()

    ventas_mensuales["periodo"] = (
        ventas_mensuales["tran_period"]
        .astype(str)
    )

    fig_ventas = px.bar(
        ventas_mensuales,
        x="periodo",
        y="ventas_netas",
        text="ventas_netas",
        labels={
            "periodo": "Mes",
            "ventas_netas": "Ventas netas (MXN)"
        }
    )

    fig_ventas.update_traces(
        marker_color="#0072CE",
        texttemplate="$%{text:,.0f}",
        textposition="outside"
    )

    fig_ventas.update_layout(
        xaxis_type="category",
        showlegend=False,
        height=420
    )

    st.plotly_chart(
        fig_ventas,
        use_container_width=True
    )


    # ======================================
    # TABLA DE VENTAS POR SEGMENTO
    # ======================================

    col_tabla, col_subcanal = st.columns(2)

    with col_tabla:
        st.markdown(
            "<h3 style='text-align:center;'>Ventas por segmento</h3>",
            unsafe_allow_html=True
        )
                
    # Agrupar las métricas comerciales por segmento
    tabla_segmentos = segmentos_comerciales_duckdb.copy()

    # Calcular transacciones y clientes distintos por segmento

    identificadores_segmento = consultar_segmentos_duckdb(
        rutas_parquet,
        selecciones
    )

    # Integrar ambas fuentes procesadas
    tabla_segmentos = tabla_segmentos.merge(
        identificadores_segmento,
        on="consolidated_profile2",
        how="left"
    )

    tabla_segmentos["transacciones"] = (
        tabla_segmentos["transacciones"].fillna(0)
    )

    tabla_segmentos["clientes"] = (
        tabla_segmentos["clientes"].fillna(0)
    )

    # Calcular ticket promedio por segmento
    tabla_segmentos["ticket_promedio"] = (
        tabla_segmentos["ventas_netas"]
        .div(
            tabla_segmentos["transacciones"].replace(0, float("nan"))
        )
        .fillna(0)
    )

    # Ordenar segmentos por ventas netas
    tabla_segmentos = tabla_segmentos.sort_values(
        "ventas_netas",
        ascending=False
    )

    # ======================================
    # FILA TOTAL
    # ======================================

    fila_total = pd.DataFrame([{
        "consolidated_profile2": "TOTAL",
        "ventas_netas": ventas_netas,
        "contribucion_comercial": contribucion,
        "transacciones": transacciones,
        "clientes": clientes,
        "ticket_promedio": ticket_promedio,
        "unidades_vendidas": unidades
    }])

    tabla_segmentos = pd.concat(
        [tabla_segmentos, fila_total],
        ignore_index=True
    )

    # ======================================
    # MOSTRAR TABLA
    # ======================================

    with col_tabla:
        st.dataframe(
            tabla_segmentos,
            use_container_width=True,
            hide_index=True,
            column_config={
                "consolidated_profile2": st.column_config.TextColumn(
                    "Segmento"
                ),
                "ventas_netas": st.column_config.NumberColumn(
                    "Ventas netas",
                    format="$%,.0f"
                ),
                "contribucion_comercial": st.column_config.NumberColumn(
                    "Contribución",
                    format="$%,.0f"
                ),
                "transacciones": st.column_config.NumberColumn(
                    "Transacciones",
                    format="%,d"
                ),
                "clientes": st.column_config.NumberColumn(
                    "Clientes",
                    format="%,d"
                ),
                "ticket_promedio": st.column_config.NumberColumn(
                    "Ticket promedio",
                    format="$%,.0f"
                ),
                "unidades_vendidas": st.column_config.NumberColumn(
                    "Unidades",
                    format="%,.0f"
                )
            }
        )

    with col_tabla:
        st.caption(
            "Nota: La fila TOTAL calcula las transacciones y los clientes "
            "distintos sobre todos los segmentos seleccionados. "
            "Por ello, estos valores pueden ser menores que la suma de "
            "las filas individuales, ya que una misma transacción o cliente "
            "puede aparecer en más de un segmento. "
            "El ticket promedio se calcula dividiendo las ventas netas "
            "entre las transacciones distintas."
        )
    
    # ======================================
    # VENTAS NETAS POR SUBCANAL
    # ======================================

    with col_subcanal:
        st.markdown(
            "<h3 style='text-align:center;'>Ventas netas por subcanal</h3>",
            unsafe_allow_html=True
        )
                
    ventas_subcanal = ventas_subcanal_duckdb.copy()

    ventas_subcanal["tran_sub_channel2_desc"] = (
        ventas_subcanal["tran_sub_channel2_desc"]
        .fillna("Sin dato registrado")
    )

    fig_subcanal = px.bar(
        ventas_subcanal,
        x="tran_sub_channel2_desc",
        y="ventas_netas",
        text="ventas_netas",
        labels={
            "tran_sub_channel2_desc": "Subcanal",
            "ventas_netas": "Ventas netas (MXN)"
        }
    )

    fig_subcanal.update_traces(
        marker_color="#0072CE",
        texttemplate="$%{text:,.0f}",
        textposition="outside"
    )

    fig_subcanal.update_layout(
        xaxis_type="category",
        showlegend=False,
        height=300,
        margin=dict(
            l=85,
            r=20,
            t=0,
            b=40
        ),
        yaxis=dict(
            automargin=True,
            title_standoff=20
        )
    )

    with col_subcanal:
        st.plotly_chart(
            fig_subcanal,
            use_container_width=True
        )


    # ======================================
    # MEDIOS DE PAGO - BANCO ASOCIADO
    # ======================================

    col_banco, col_producto, col_meses = st.columns(3)
    
    with col_banco:
        st.markdown(
            "<h3 style='text-align:center;'>Banco asociado</h3>",
            unsafe_allow_html=True
        )
        
    ventas_banco = (
        df_medios_pago
        .groupby("banco", as_index=False)["importe"]
        .sum()
        .sort_values("importe", ascending=False)
    )

    fig_banco = px.bar(
        ventas_banco,
        x="banco",
        y="importe",
        text="importe",
        labels={
            "banco": "Banco asociado",
            "importe": "Importe proporcional (MXN)"
        }
    )

    fig_banco.update_traces(
        marker_color="#0072CE",
        texttemplate="$%{text:,.0f}",
        textposition="outside"
    )

    # ======================================
    # NAVEGACIÓN HORIZONTAL - BANCOS
    # ======================================

    nombres_bancos = ventas_banco["banco"].astype(str).tolist()

    nombres_cortos = [
        nombre[:10] + "..." if len(nombre) > 10 else nombre
        for nombre in nombres_bancos
    ]

    # Mostrar inicialmente las primeras 10 categorías
    categorias_visibles = min(10, len(nombres_bancos))

    fig_banco.update_layout(
        showlegend=False,
        height=500,
        margin=dict(l=55, r=15, t=30, b=100),
        xaxis=dict(
            type="category",
            categoryorder="array",
            categoryarray=nombres_bancos,
            range=[-0.5, categorias_visibles - 0.5],
            tickmode="array",
            tickvals=nombres_bancos,
            ticktext=nombres_cortos,
            tickangle=-90,
            tickfont=dict(size=10),
            rangeslider=dict(visible=True),
            title=None
        ),
        yaxis=dict(
            title=None,
            automargin=True
        )
    )
    
    fig_banco.update_yaxes(
        domain=[0.30, 0.96]
    )

    with col_banco:
        st.plotly_chart(
            fig_banco,
            use_container_width=True
        )


    # ======================================
    # MEDIOS DE PAGO - PRODUCTO DE PAGO
    # ======================================

    with col_producto:
        st.markdown(
            "<h3 style='text-align:center;'>Producto de pago</h3>",
            unsafe_allow_html=True
        )
        
    ventas_producto = (
        df_medios_pago
        .groupby("producto", as_index=False)["importe"]
        .sum()
        .sort_values("importe", ascending=False)
    )

    fig_producto = px.bar(
        ventas_producto,
        x="producto",
        y="importe",
        text="importe",
        labels={
            "producto": "Producto de pago",
            "importe": "Importe proporcional (MXN)"
        }
    )

    fig_producto.update_traces(
        marker_color="#0072CE",
        texttemplate="$%{text:,.0f}",
        textposition="outside"
    )

    # ======================================
    # NAVEGACIÓN HORIZONTAL - PRODUCTO DE PAGO
    # ======================================

    nombres_productos = ventas_producto["producto"].astype(str).tolist()

    nombres_productos_cortos = [
        nombre[:10] + "..." if len(nombre) > 10 else nombre
        for nombre in nombres_productos
    ]

    categorias_visibles_producto = min(10, len(nombres_productos))

    fig_producto.update_layout(
        showlegend=False,
        height=500,
        margin=dict(l=55, r=15, t=30, b=100),
        xaxis=dict(
            type="category",
            categoryorder="array",
            categoryarray=nombres_productos,
            range=[-0.5, categorias_visibles_producto - 0.5],
            tickmode="array",
            tickvals=nombres_productos,
            ticktext=nombres_productos_cortos,
            tickangle=-90,
            tickfont=dict(size=10),
            rangeslider=dict(visible=True),
            title=None
        ),
        yaxis=dict(
            title=None,
            automargin=True
        )
    )

    fig_producto.update_yaxes(
        domain=[0.30, 0.98]
    )

    with col_producto:
        st.plotly_chart(
            fig_producto,
            use_container_width=True
        )
    
    
    # ======================================
    # MEDIOS DE PAGO - MESES SIN INTERESES
    # ======================================

    with col_meses:
        st.markdown(
            "<h3 style='text-align:center;'>Meses sin intereses</h3>",
            unsafe_allow_html=True
        )

    ventas_meses = (
        df_medios_pago
        .groupby("meses", as_index=False)["importe"]
        .sum()
    )

    # Ordenar los plazos numéricamente
    ventas_meses["orden"] = pd.to_numeric(
        ventas_meses["meses"],
        errors="coerce"
    )

    ventas_meses = ventas_meses.sort_values(
        ["orden", "meses"],
        na_position="last"
    )

    fig_meses = px.bar(
        ventas_meses,
        x="meses",
        y="importe",
        text="importe",
        labels={
            "meses": "Meses",
            "importe": "Importe proporcional (MXN)"
        }
    )

    fig_meses.update_traces(
        marker_color="#0072CE",
        texttemplate="$%{text:,.0f}",
        textposition="outside"
    )

    fig_meses.update_layout(
        showlegend=False,
        height=500,
        margin=dict(l=55, r=15, t=15, b=100),
        xaxis=dict(
            type="category",
            tickfont=dict(size=10),
            title=None
        ),
        yaxis=dict(
            title=None,
            automargin=True
        )
    )

    fig_meses.update_yaxes(
        domain=[0.37, 0.98]
    )

    with col_meses:
        st.plotly_chart(
            fig_meses,
            use_container_width=True
        )

    @st.fragment
    def mostrar_analisis_promociones_descuentos():

        # ======================================
        # ANÁLISIS DE PROMOCIONES Y DESCUENTOS
        # ======================================

        st.markdown(
            "<h3 style='text-align:center;'>Análisis de promociones y descuentos</h3>",
            unsafe_allow_html=True
        )

        col_tipo, col_estado, col_busqueda, col_top = st.columns([2, 2, 3, 1])

        with col_tipo:
            tipo_analisis = st.selectbox(
                "Tipo de análisis",
                ["Promociones", "Motivos de descuento"],
                key="tipo_analisis_promociones"
            )

        with col_estado:

            opciones_estado = (
                ["Todas", "Con promoción", "Sin promoción"]
                if tipo_analisis == "Promociones"
                else ["Todas", "Con descuento", "Sin descuento"]
            )

            estado_analisis = st.selectbox(
                "Clasificación",
                opciones_estado,
                key="estado_promociones_descuentos"
            )

        with col_top:
            cantidad_resultados = st.selectbox(
                "Mostrar",
                [10, 25, 50, 100],
                key="top_promociones"
            )

        # Seleccionar la dimensión del análisis
        if tipo_analisis == "Promociones":
            campo_analisis = "nombre_promocion"
        else:
            campo_analisis = "descripcion_motivo_descuento"

        # ======================================
        # UTILIZAR RESULTADOS AGREGADOS DE DUCKDB
        # ======================================

        if tipo_analisis == "Promociones":

            tabla_analisis = ventas_promocion_duckdb.copy()

        else:

            tabla_analisis = ventas_descuento_duckdb.copy()

        # ======================================
        # BUSCADOR CON SUGERENCIAS INTEGRADAS
        # ======================================

        opciones_busqueda = sorted(
            tabla_analisis[campo_analisis]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

        with col_busqueda:
            sugerencia_seleccionada = st.selectbox(
                "Buscar promoción o motivo",
                options=opciones_busqueda,
                index=None,
                placeholder="Escribe para buscar y seleccionar...",
                key=f"busqueda_{campo_analisis}"
            )

        # Total de ventas antes de aplicar búsqueda y Top N
        total_ventas_analisis = tabla_analisis["ventas_netas"].sum()

        # Calcular participación sobre el total filtrado
        tabla_analisis["participacion"] = (
            tabla_analisis["ventas_netas"] / total_ventas_analisis * 100
            if total_ventas_analisis != 0
            else 0
        )

        # ======================================
        # FILTRAR PROMOCIONES O DESCUENTOS
        # ======================================

        categoria_sin = (
            "Sin promoción"
            if tipo_analisis == "Promociones"
            else "Sin descuento"
        )

        if estado_analisis.startswith("Con "):

            tabla_analisis = tabla_analisis[
                tabla_analisis[campo_analisis] != categoria_sin
            ]

        elif estado_analisis.startswith("Sin "):

            tabla_analisis = tabla_analisis[
                tabla_analisis[campo_analisis] == categoria_sin
            ]

        # Aplicar únicamente la opción seleccionada
        if sugerencia_seleccionada is not None:
            tabla_analisis = tabla_analisis[
                tabla_analisis[campo_analisis]
                == sugerencia_seleccionada
            ]

        # Ordenar por ventas netas
        tabla_analisis = tabla_analisis.sort_values(
            "ventas_netas",
            ascending=False
        )

        # Limitar resultados
        tabla_analisis = tabla_analisis.head(
            cantidad_resultados
        ).copy()

        # Agregar posición
        tabla_analisis.insert(
            0,
            "posicion",
            range(1, len(tabla_analisis) + 1)
        )

        # Mostrar tabla
        st.dataframe(
            tabla_analisis,
            use_container_width=True,
            hide_index=True,
            column_config={
                "posicion": st.column_config.NumberColumn(
                    "Posición",
                    format="%,d"
                ),
                campo_analisis: st.column_config.TextColumn(
                    "Promoción" if tipo_analisis == "Promociones"
                    else "Motivo de descuento"
                ),
                "ventas_netas": st.column_config.NumberColumn(
                    "Ventas netas",
                    format="$%,.0f"
                ),
                "participacion": st.column_config.NumberColumn(
                    "Participación (%)",
                    format="%.2f%%"
                )
            }
        )

    mostrar_analisis_promociones_descuentos()

    # ======================================
    # PARTICIPACIÓN DE MARCAS PROPIAS
    # ======================================

    col_marcas_propias, col_ranking_marcas = st.columns(2)

    with col_marcas_propias:

        st.markdown(
            "<h3 style='text-align:center;'>Participación de marcas propias</h3>",
            unsafe_allow_html=True
        )

        ventas_tipo_marca = ventas_tipo_marca_duckdb.copy()

        ventas_tipo_marca["tipo_marca"] = (
            ventas_tipo_marca["prod_brand_type"]
            .map({
                True: "Marca propia",
                False: "Otras marcas"
            })
            .fillna("Sin clasificar")
        )

        fig_marcas_propias = px.pie(
            ventas_tipo_marca,
            names="tipo_marca",
            values="ventas_netas",
            hole=0.35,
            color="tipo_marca",
            color_discrete_map={
                "Marca propia": "#0072CE",
                "Otras marcas": "#ED2340",
                "Sin clasificar": "#A0A0A0"
            }
        )

        fig_marcas_propias.update_traces(
            textinfo="label+percent",
            hovertemplate=(
                "<b>%{label}</b><br>"
                "Ventas netas: $%{value:,.0f}<br>"
                "Participación: %{percent}<extra></extra>"
            )
        )

        fig_marcas_propias.update_layout(
            height=450,
            margin=dict(l=20, r=20, t=20, b=20)
        )

        st.plotly_chart(
            fig_marcas_propias,
            use_container_width=True
        )

    @st.fragment
    def mostrar_ranking_marcas():

        # ======================================
        # RANKING DE VENTAS NETAS POR MARCA
        # ======================================

        with col_ranking_marcas:

            st.markdown(
                "<h3 style='text-align:center;'>Ranking de ventas netas por marca</h3>",
                unsafe_allow_html=True
            )

            filtro_ranking_marcas = st.selectbox(
                "Tipo de marca",
                ["Todas las marcas", "Marca propia", "Otras marcas"],
                key="filtro_ranking_marcas"
            )

            df_ranking_marcas = ranking_marcas_duckdb.copy()
            
            if filtro_ranking_marcas == "Marca propia":
                df_ranking_marcas = df_ranking_marcas[
                    df_ranking_marcas["prod_brand_type"] == True
                ]

            elif filtro_ranking_marcas == "Otras marcas":
                df_ranking_marcas = df_ranking_marcas[
                    df_ranking_marcas["prod_brand_type"] == False
                ]

            ranking_marcas = (
                df_ranking_marcas
                .groupby("prod_brand_desc", as_index=False)["ventas_netas"]
                .sum()
                .sort_values("ventas_netas", ascending=False)
            )

            total_ventas_marcas = ranking_marcas["ventas_netas"].sum()

            ranking_marcas["participacion"] = (
                ranking_marcas["ventas_netas"] / total_ventas_marcas * 100
                if total_ventas_marcas != 0
                else 0
            )

            ranking_marcas.insert(
                0,
                "posicion",
                range(1, len(ranking_marcas) + 1)
            )

            st.dataframe(
                ranking_marcas,
                use_container_width=True,
                hide_index=True,
                height=380,
                column_config={
                    "posicion": st.column_config.NumberColumn(
                        "Posición",
                        format="%d"
                    ),
                    "prod_brand_desc": st.column_config.TextColumn(
                        "Marca"
                    ),
                    "ventas_netas": st.column_config.NumberColumn(
                        "Ventas netas",
                        format="$%,.0f"
                    ),
                    "participacion": st.column_config.NumberColumn(
                        "Participación (%)",
                        format="%.2f%%"
                    )
                }
            )

    mostrar_ranking_marcas()

    # ======================================
    # RANKING DINÁMICO DE TIENDAS
    # ======================================

    st.markdown(
        "<h3 style='text-align:center;'>Ranking de tiendas</h3>",
        unsafe_allow_html=True
    )

    col_indicador, col_orden = st.columns([3, 1])

    with col_indicador:
        indicador_ranking = st.selectbox(
            "Indicador",
            [
                "Ventas netas",
                "Contribución comercial",
                "Transacciones",
                "Clientes",
                "Ticket promedio",
                "Unidades vendidas"
            ],
            key="indicador_ranking"
        )

    with col_orden:
        orden_ranking = st.selectbox(
            "Orden",
            ["Mayor a menor", "Menor a mayor"],
            key="orden_ranking"
        )

    # ======================================
    # CALCULAR RANKING DE TIENDAS
    # ======================================

    ranking_tiendas = tiendas_comerciales_duckdb.copy()

    # Transacciones y clientes distintos por tienda

    ranking_identificadores = consultar_tiendas_duckdb(
        rutas_parquet,
        selecciones
    )

    ranking_tiendas = ranking_tiendas.merge(
        ranking_identificadores,
        on="tienda_name",
        how="left"
    )

    ranking_tiendas[["transacciones", "clientes"]] = (
        ranking_tiendas[["transacciones", "clientes"]].fillna(0)
    )

    ranking_tiendas["ticket_promedio"] = (
        ranking_tiendas["ventas_netas"]
        .div(ranking_tiendas["transacciones"].replace(0, float("nan")))
        .fillna(0)
    )

    # ======================================
    # SELECCIONAR INDICADOR
    # ======================================

    indicadores_ranking = {
        "Ventas netas": "ventas_netas",
        "Contribución comercial": "contribucion_comercial",
        "Transacciones": "transacciones",
        "Clientes": "clientes",
        "Ticket promedio": "ticket_promedio",
        "Unidades vendidas": "unidades_vendidas"
    }

    campo_ranking = indicadores_ranking[indicador_ranking]

    ascendente = orden_ranking == "Menor a mayor"

    ranking_tiendas = ranking_tiendas.sort_values(
        campo_ranking,
        ascending=ascendente
    )

    # ======================================
    # GRÁFICO DE BARRAS HORIZONTALES
    # ======================================

    fig_ranking = px.bar(
        ranking_tiendas,
        x=campo_ranking,
        y="tienda_name",
        orientation="h",
        text=campo_ranking,
        labels={
            "tienda_name": "Tienda",
            campo_ranking: indicador_ranking
        }
    )

    fig_ranking.update_traces(
        marker_color="#0072CE",
        texttemplate="%{text:,.0f}",
        textposition="outside"
    )

    fig_ranking.update_layout(
        height=max(450, len(ranking_tiendas) * 35),
        showlegend=False,
        yaxis=dict(
            categoryorder="array",
            categoryarray=ranking_tiendas["tienda_name"].tolist()[::-1]
        ),
        margin=dict(l=180, r=100, t=30, b=40)
    )

    st.plotly_chart(
        fig_ranking,
        use_container_width=True
    )

    # ======================================
    # DISTRIBUCIÓN DE CLIENTES Y COMPRAS
    # ======================================

    col_identificacion, col_numero_compra = st.columns(2)

    # ======================================
    # IDENTIFICACIÓN DE CLIENTES
    # ======================================

    with col_identificacion:
        st.markdown(
            "<h3 style='text-align:center;'>Identificación de clientes</h3>",
            unsafe_allow_html=True
        )

    df_identificacion = identificacion_clientes_duckdb.copy()

    fig_identificacion = px.pie(
        df_identificacion,
        names="identificacion_clientes",
        values="combinaciones_distintas",
        hole=0.35,
        color="identificacion_clientes",
        color_discrete_map={
            "Identificado": "#0072CE",
            "No identificado": "#ED2340"
        }
    )

    fig_identificacion.update_traces(
        textinfo="label+percent",
        hovertemplate=(
            "<b>%{label}</b><br>"
            "Combinaciones distintas: %{value:,.0f}<br>"
            "Participación: %{percent}<extra></extra>"
        )
    )

    fig_identificacion.update_layout(
        height=450,
        margin=dict(l=20, r=20, t=20, b=20)
    )

    with col_identificacion:
        st.plotly_chart(
            fig_identificacion,
            use_container_width=True
        )

    # ======================================
    # VENTAS POR NÚMERO DE COMPRA
    # ======================================

    with col_numero_compra:
        st.markdown(
            "<h3 style='text-align:center;'>Ventas por número de compra</h3>",
            unsafe_allow_html=True
        )

    df_numero_compra = numero_compra_duckdb.copy()

    orden_categorias = [
        "Primera compra",
        "Segunda compra",
        "Tercera compra",
        "Cuarta compra",
        "Quinta compra",
        "Más de 5 compras",
        "Desconocido"
    ]

    fig_numero_compra = px.bar(
        df_numero_compra,
        x="numero_compra_categoria",
        y="ventas_netas",
        text="ventas_netas",
        category_orders={
            "numero_compra_categoria": orden_categorias
        },
        labels={
            "numero_compra_categoria": "Número de compra",
            "ventas_netas": "Ventas netas (MXN)"
        }
    )

    fig_numero_compra.update_traces(
        marker_color="#0072CE",
        texttemplate="$%{text:,.0f}",
        textposition="outside"
    )

    fig_numero_compra.update_layout(
        showlegend=False,
        height=450,
        xaxis_type="category",
        margin=dict(l=60, r=20, t=30, b=80)
    )

    with col_numero_compra:
        st.plotly_chart(
            fig_numero_compra,
            use_container_width=True
        )

with tab2:
    st.header("Finanzas")
    st.write("Próximamente: indicadores financieros.")

with tab3:
    st.header("Devoluciones")
    st.write("Próximamente: indicadores de devoluciones.")

with tab4:
    st.header("Inventarios")
    st.write("Próximamente: indicadores de inventarios.")