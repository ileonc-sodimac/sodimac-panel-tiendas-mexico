# ==========================================
# MENÚ DE ACTUALIZACIÓN DE DATOS
# ==========================================

from datos import (
    generar_hoja_comercial,
    generar_identificadores_periodo,
    generar_medios_pago,
    generar_promociones_marcas,
    generar_identificacion_y_compras,
    obtener_periodos_disponibles,
    respaldar_parquet,
    restaurar_parquet
)

TABLAS = {
    "1": "transaccional"
}


def seleccionar_tablas():
    print("\n=== TABLAS DISPONIBLES ===")
    for numero, tabla in TABLAS.items():
        print(f"{numero}. {tabla}")

    print("0. Todas las tablas")

    seleccion = input(
        "\nSelecciona tablas (ejemplo: 1,2) o 0 para todas: "
    ).strip()

    if seleccion == "0":
        return list(TABLAS.values())

    opciones = [x.strip() for x in seleccion.split(",")]

    if not opciones or any(x not in TABLAS for x in opciones):
        raise ValueError("Selección de tablas no válida.")

    return list(dict.fromkeys(TABLAS[x] for x in opciones))


def seleccionar_periodos():
    print("\n=== PERIODOS A ACTUALIZAR ===")
    print("1. Todo el histórico")
    print("2. Un mes")
    print("3. Varios meses")

    opcion = input("\nSelecciona una opción: ").strip()

    if opcion == "1":
        return None

    if opcion not in ("2", "3"):
        raise ValueError("Opción de periodos no válida.")

    texto = input(
        "Escribe el periodo YYYYMM"
        + (" o varios separados por comas: " if opcion == "3" else ": ")
    ).strip()

    valores = [x.strip() for x in texto.split(",")]

    if opcion == "2" and len(valores) != 1:
        raise ValueError("Debes seleccionar un solo mes.")

    periodos = []

    for valor in valores:
        if len(valor) != 6 or not valor.isdigit():
            raise ValueError(f"Periodo no válido: {valor}")

        anio = int(valor[:4])
        mes = int(valor[4:])

        if anio < 2000 or mes < 1 or mes > 12:
            raise ValueError(f"Periodo no válido: {valor}")

        periodos.append(int(valor))

    return list(dict.fromkeys(periodos))

# ==========================================
# VALIDAR ARCHIVOS ANTES DE PUBLICAR
# ==========================================
def validar_archivos_preparados(archivos_publicar, carpeta_ejecucion):
    from datos import CARPETA_DATOS

    if not archivos_publicar:
        raise ValueError(
            "No hay archivos preparados para publicar."
        )

    for nombre_archivo, ruta_gcs in archivos_publicar:
        ruta_local = carpeta_ejecucion / nombre_archivo
        
        if not ruta_local.exists():
            raise FileNotFoundError(
                f"Falta el archivo preparado: {ruta_local}"
            )

        if ruta_local.stat().st_size == 0:
            raise ValueError(
                f"El archivo está vacío: {ruta_local}"
            )

    # Validar contenido y periodo de cada Parquet
    import duckdb

    for nombre_archivo, ruta_gcs in archivos_publicar:
        ruta_local = carpeta_ejecucion / nombre_archivo
        
        if "tran_period=" in ruta_gcs:
            periodo_esperado = int(
                ruta_gcs.split("tran_period=")[1].split("/")[0]
            )

            conexion = duckdb.connect()
            try:
                resultado = conexion.execute(
                    """
                    SELECT
                        COUNT(*) AS registros,
                        COUNT(DISTINCT tran_period) AS periodos,
                        MIN(tran_period) AS periodo_min,
                        MAX(tran_period) AS periodo_max
                    FROM read_parquet(?)
                    """,
                    [str(ruta_local)]
                ).fetchone()
            finally:
                conexion.close()

            registros, cantidad_periodos, minimo, maximo = resultado

            if (
                registros == 0
                or cantidad_periodos != 1
                or minimo != periodo_esperado
                or maximo != periodo_esperado
            ):
                raise ValueError(
                    f"Parquet inválido: {nombre_archivo}. "
                    f"Periodo esperado: {periodo_esperado}."
                )

    print(
        f"\nValidación completada: "
        f"{len(archivos_publicar)} archivos preparados."
    )

# ==========================================
# RECUPERAR PUBLICACIÓN INTERRUMPIDA
# ==========================================
def recuperar_publicacion_interrumpida(carpeta_ejecucion):
    import json

    ruta_registro = carpeta_ejecucion / "registro_publicacion.json"

    if not ruta_registro.exists():
        raise FileNotFoundError(
            "No existe un registro de publicación para recuperar."
        )

    registro = json.loads(
        ruta_registro.read_text(encoding="utf-8")
    )

    if registro.get("estado") == "completado":
        print("La publicación ya está completada.")
        return

    archivos_afectados = [
        archivo
        for archivo in registro.get("archivos", [])
        if archivo.get("estado_archivo") in ("publicando", "publicado")
    ]

    print(f"Archivos que se intentarán recuperar: {len(archivos_afectados)}")

    errores = []

    for archivo in reversed(archivos_afectados):
        try:
            restaurar_parquet(
                archivo.get("respaldo"),
                archivo["ruta_gcs"]
            )
        except Exception as error:
            errores.append(
                f"{archivo['ruta_gcs']}: {error}"
            )

    if errores:
        registro["estado"] = "recuperacion_incompleta"
        registro["errores_recuperacion"] = errores
    else:
        registro["estado"] = "recuperado"

    ruta_registro.write_text(
        json.dumps(registro, indent=4),
        encoding="utf-8"
    )

    if errores:
        raise RuntimeError(
            "Algunos archivos no pudieron recuperarse."
        )

    print("Publicación anterior recuperada correctamente.")

# ==========================================
# DETECTAR PUBLICACIONES INCOMPLETAS
# ==========================================
def revisar_publicacion_incompleta(carpeta_ejecucion):
    import json

    ruta_registro = carpeta_ejecucion / "registro_publicacion.json"

    if not ruta_registro.exists():
        print("No existe un registro de publicación anterior.")
        return False

    registro = json.loads(
        ruta_registro.read_text(encoding="utf-8")
    )

    if registro.get("estado") == "completado":
        print("La publicación anterior terminó correctamente.")
        return False

    print("\nATENCIÓN: existe una publicación incompleta.")
    print(f"Estado: {registro.get('estado')}")

    archivos_afectados = [
        archivo
        for archivo in registro.get("archivos", [])
        if archivo.get("estado_archivo") in ("publicando", "publicado")
    ]

    print(f"Archivos potencialmente afectados: {len(archivos_afectados)}")

    return True

def publicar_archivos_preparados(archivos_publicar, carpeta_ejecucion):
    """
    Publica los Parquet previamente preparados.
    """
    from pathlib import Path
    from datos import CARPETA_DATOS, subir_a_storage

    for nombre_archivo, ruta_gcs in archivos_publicar:
        ruta_local = carpeta_ejecucion / nombre_archivo
        
        if not ruta_local.exists():
            raise FileNotFoundError(
                f"No existe el archivo preparado: {ruta_local}"
            )

    # Registrar los archivos que se intentarán publicar
    import json

    ruta_registro = carpeta_ejecucion / "registro_publicacion.json"

    registro = {
        "estado": "preparado",
        "archivos": [
            {
                "nombre": nombre_archivo,
                "ruta_gcs": ruta_gcs
            }
            for nombre_archivo, ruta_gcs in archivos_publicar
        ]
    }

    ruta_registro.write_text(
        json.dumps(registro, indent=4),
        encoding="utf-8"
    )

    # Respaldar todos los archivos antes de publicar
    respaldos = {}

    print("\n=== RESPALDANDO ARCHIVOS ===")

    for nombre_archivo, ruta_gcs in archivos_publicar:
        ruta_respaldo = respaldar_parquet(ruta_gcs)
        respaldos[ruta_gcs] = ruta_respaldo

        for archivo in registro["archivos"]:
            if archivo["ruta_gcs"] == ruta_gcs:
                archivo["respaldo"] = ruta_respaldo
                break

        ruta_registro.write_text(
            json.dumps(registro, indent=4),
            encoding="utf-8"
        )

    print("\n=== PUBLICANDO ARCHIVOS ===")

    archivos_intentados = []

    try:
        for nombre_archivo, ruta_gcs in archivos_publicar:
            ruta_local = carpeta_ejecucion / nombre_archivo
        
            archivos_intentados.append(ruta_gcs)

            # Registrar el archivo antes de intentar subirlo
            for archivo in registro["archivos"]:
                if archivo["ruta_gcs"] == ruta_gcs:
                    archivo["estado_archivo"] = "publicando"
                    break

            ruta_registro.write_text(
                json.dumps(registro, indent=4),
                encoding="utf-8"
            )

            subir_a_storage(
                ruta_local=ruta_local,
                ruta_gcs=ruta_gcs,
                publicar=True
            )

            # Registrar publicación exitosa
            for archivo in registro["archivos"]:
                if archivo["ruta_gcs"] == ruta_gcs:
                    archivo["publicado"] = True
                    archivo["estado_archivo"] = "publicado"
                    break

            ruta_registro.write_text(
                json.dumps(registro, indent=4),
                encoding="utf-8"
            )

    except Exception as error:
        print(f"\nError durante la publicación: {error}")

        registro["estado"] = "error"
        registro["mensaje_error"] = str(error)

        ruta_registro.write_text(
            json.dumps(registro, indent=4),
            encoding="utf-8"
        )

        print("Restaurando las versiones anteriores...")

        errores_restauracion = []

        for ruta_gcs in reversed(archivos_intentados):
            try:
                restaurar_parquet(
                    respaldos[ruta_gcs],
                    ruta_gcs
                )
            except Exception as error_restauracion:
                errores_restauracion.append(
                    f"{ruta_gcs}: {error_restauracion}"
                )

        if errores_restauracion:
            print("\nATENCIÓN: algunos archivos no pudieron restaurarse:")
            for mensaje in errores_restauracion:
                print(mensaje)

        raise RuntimeError(
            "La actualización falló. Se intentó restaurar el histórico."
        ) from error

    # Registrar finalización exitosa
    registro["estado"] = "completado"

    ruta_registro.write_text(
        json.dumps(registro, indent=4),
        encoding="utf-8"
    )

    print("\nTodos los archivos fueron publicados.")

def actualizar_tabla_transaccional(periodos):
    """
    Prepara todas las fuentes antes de publicarlas.
    """

    # Obtener todos los periodos cuando se solicita el histórico
    if periodos is None:
        periodos = obtener_periodos_disponibles()

    print(f"Periodos que se procesarán: {len(periodos)}")

    # Identificar cada ejecución de actualización
    from datetime import datetime

    identificador_ejecucion = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    print(f"Identificador de ejecución: {identificador_ejecucion}")

    # Crear carpeta temporal para esta ejecución
    from pathlib import Path
    from datos import CARPETA_DATOS

    carpeta_ejecucion = (
        CARPETA_DATOS /
        "ejecuciones" /
        identificador_ejecucion
    )

    carpeta_ejecucion.mkdir(
        parents=True,
        exist_ok=True
    )

    print(f"Carpeta de ejecución: {carpeta_ejecucion}")

    print("\n=== PREPARANDO FUENTES COMERCIALES ===")

    generar_hoja_comercial(
        periodos,
        publicar=False,
        carpeta_destino=carpeta_ejecucion
    )

    generar_medios_pago(
        periodos,
        publicar=False,
        carpeta_destino=carpeta_ejecucion
    )

    generar_promociones_marcas(
        periodos,
        publicar=False,
        carpeta_destino=carpeta_ejecucion
    )

    generar_identificacion_y_compras(
        periodos,
        publicar=False,
        carpeta_destino=carpeta_ejecucion
    )

    if periodos is None:
        periodos_identificadores = obtener_periodos_disponibles()
    else:
        periodos_identificadores = periodos

    for periodo in periodos_identificadores:
        generar_identificadores_periodo(
            periodo,
            publicar=False,
            carpeta_destino=carpeta_ejecucion
        )

    archivos_publicar = []

    from datos import FUENTES_COMERCIALES, obtener_ruta_parquet_mensual

    for periodo in periodos_identificadores:
        for fuente in FUENTES_COMERCIALES:
            ruta_local, ruta_gcs = obtener_ruta_parquet_mensual(
                fuente,
                periodo
            )

            archivos_publicar.append(
                (
                    ruta_local.name,
                    ruta_gcs
                )
            )

    for periodo in periodos_identificadores:
        archivos_publicar.append(
            (
                f"identificadores_{periodo}.parquet",
                (
                    f"comercial/identificadores/"
                    f"tran_period={periodo}/identificadores.parquet"
                )
            )
        )

    # FINANZAS: misma tabla transaccional, Parquet independientes.
    # Se preparan junto con las fuentes comerciales, sin publicar aún.
    from datos import generar_finanzas_pnl
    archivos_finanzas = generar_finanzas_pnl(
        periodos=periodos_identificadores,
        publicar=False,
        carpeta_destino=carpeta_ejecucion
    )
    archivos_publicar.extend(archivos_finanzas)

    # Validar todos los archivos antes de permitir su publicación
    validar_archivos_preparados(
        archivos_publicar,
        carpeta_ejecucion
    )

    print("\nTodas las fuentes se prepararon y validaron correctamente.")

    return archivos_publicar, carpeta_ejecucion

def main():
    print("\n=== ACTUALIZACIÓN DE DATOS DEL DASHBOARD ===")

    try:
        tablas = seleccionar_tablas()
        periodos = seleccionar_periodos()
    except ValueError as error:
        print(f"\nError: {error}")
        return

    print("\n=== RESUMEN DE LA SELECCIÓN ===")
    print("Tablas:", ", ".join(tablas))
    print(
        "Periodos:",
        "Todo el histórico" if periodos is None
        else ", ".join(str(p) for p in periodos)
    )

    print("\n=== CONFIRMAR OPERACIÓN ===")
    print("Se generarán y validarán archivos locales. No se publicarán automáticamente.")

    confirmacion = input(
        "Escribe ACTUALIZAR para continuar: "
    ).strip()

    if confirmacion != "ACTUALIZAR":
        print("\nOperación cancelada. No se modificaron datos.")
        return

    for tabla in tablas:
        if tabla == "transaccional":
            print(
                f"[PRUEBA] Tabla: {tabla}. "
                f"Periodos: {periodos}"
            )

            if periodos is None:
                periodos_prueba = obtener_periodos_disponibles()
            else:
                periodos_prueba = periodos

            from datos import FUENTES_COMERCIALES, obtener_ruta_parquet_mensual

            for periodo in periodos_prueba:
                for fuente in FUENTES_COMERCIALES:
                    ruta_local, ruta_gcs = obtener_ruta_parquet_mensual(
                        fuente,
                        periodo
                    )
                    print(f"[PRUEBA] {ruta_gcs}")

                print(
                    f"[PRUEBA] comercial/identificadores/"
                    f"tran_period={periodo}/identificadores.parquet"
                )
                print(
                    f"[PRUEBA] finanzas/finanzas_pnl/"
                    f"tran_period={periodo}/finanzas_pnl.parquet"
                )

    # Preparar y validar archivos antes de solicitar publicación
    archivos_preparados = []
    carpeta_ejecucion = None

    for tabla in tablas:
        if tabla == "transaccional":
            archivos_tabla, carpeta_tabla = actualizar_tabla_transaccional(
                periodos
            )

            archivos_preparados.extend(archivos_tabla)
            carpeta_ejecucion = carpeta_tabla

    print(
        f"\nArchivos preparados y validados: "
        f"{len(archivos_preparados)}"
    )

    # Segunda confirmación de publicación
    print("\n=== SEGUNDA CONFIRMACIÓN ===")
    print("Los archivos deberán estar preparados y validados.")

    confirmacion_publicacion = input(
        "Escribe PUBLICAR para autorizar la publicación: "
    ).strip()

    if confirmacion_publicacion != "PUBLICAR":
        print("\nPublicación cancelada.")
        return

    print("\n=== INICIANDO PUBLICACIÓN ===")

    publicar_archivos_preparados(
        archivos_preparados,
        carpeta_ejecucion
    )

    print("\nActualización completada correctamente.")
        

if __name__ == "__main__":
    main()