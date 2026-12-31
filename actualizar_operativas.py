# Actualizador independiente: NO modifica las fuentes comerciales.
from pathlib import Path
from datetime import datetime
import json
import duckdb
from datos import (
    CARPETA_DATOS, generar_devoluciones, generar_inventario,
    generar_trafico, generar_surtido, generar_nps,
    generar_indicadores_nps, respaldar_parquet,
    restaurar_parquet, subir_a_storage
)

FUENTES = {
    "1": ("Devoluciones", generar_devoluciones, "devoluciones/devoluciones.parquet"),
    "2": ("Inventarios", generar_inventario, "inventario/inventario.parquet"),
    "3": ("Tráfico en tiendas", generar_trafico, "trafico/trafico.parquet"),
    "4": ("Surtido", generar_surtido, "surtido/surtido.parquet"),
    "5": ("NPS detalle", generar_nps, "nps/nps.parquet"),
    "6": ("NPS indicadores", generar_indicadores_nps, "nps/nps_indicadores.parquet"),
}

COLUMNAS = {
    "1": {"fecha_devolucion", "nombre_tienda", "motivo_devolucion", "piezas", "venta"},
    "2": {"FECHA_SNAPSHOT", "nombre_tienda", "ON_HAND_COST_AMT", "ON_HAND_QTY", "TO_IN_TRANSIT_COST_AMT", "TO_IN_TRANSIT_QTY"},
    "3": {"Anio", "Mes", "Nombre_Tienda", "Entradas", "Factor"},
    "4": {"FECHA_SNAPSHOT", "TIENDA", "DEPARTAMENTO", "FAMILIA", "SUB_FAMILIA", "surtido_nuevo", "total_skus"},
    "5": {"fecha_respuesta", "nps", "sentiment", "categoria", "tienda", "Punto_contacto"},
    "6": {"fecha_respuesta", "suma_nps", "respuestas_nps", "total_encuestas"},
}

def validar(ruta, clave):
    ruta = Path(ruta)
    if not ruta.is_file() or ruta.stat().st_size == 0:
        raise ValueError(f"Archivo ausente o vacío: {ruta}")
    con = duckdb.connect()
    try:
        columnas = {fila[0] for fila in con.execute(
            "DESCRIBE SELECT * FROM read_parquet(?)", [str(ruta)]
        ).fetchall()}
        faltantes = COLUMNAS[clave] - columnas
        if faltantes:
            raise ValueError(f"Columnas faltantes en {ruta.name}: {sorted(faltantes)}")
        cantidad = con.execute("SELECT COUNT(*) FROM read_parquet(?)", [str(ruta)]).fetchone()[0]
        if cantidad == 0:
            raise ValueError(f"Sin registros: {ruta.name}")
        print(f"Validado {ruta.name}: {cantidad:,} registros")
    finally:
        con.close()

def main():
    print("\n=== ACTUALIZACIÓN DE FUENTES OPERATIVAS ===")
    for clave, (nombre, _, _) in FUENTES.items():
        print(f"{clave}. {nombre}")
    print("0. Todas")
    texto = input("Selecciona opciones separadas por comas: ").strip()
    claves = list(FUENTES) if texto == "0" else list(dict.fromkeys(x.strip() for x in texto.split(",")))
    if not claves or any(x not in FUENTES for x in claves):
        print("Selección no válida. No se realizaron cambios.")
        return
    if input("Escribe PREPARAR para consultar BigQuery y generar archivos locales: ").strip() != "PREPARAR":
        print("Cancelado.")
        return
    carpeta = CARPETA_DATOS / "ejecuciones_operativas" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    carpeta.mkdir(parents=True, exist_ok=False)
    preparados = []
    for clave in claves:
        nombre, funcion, destino = FUENTES[clave]
        print(f"\nPreparando: {nombre}")
        ruta = funcion(publicar=False, carpeta_destino=carpeta)
        validar(ruta, clave)
        preparados.append((str(ruta), destino))
    print("\nPreparación validada. No se ha modificado Cloud Storage.")
    for ruta, destino in preparados:
        print(f"{Path(ruta).name} -> {destino}")
    if input("Escribe PUBLICAR para respaldar y subir SOLO estas fuentes: ").strip() != "PUBLICAR":
        print(f"Publicación cancelada. Archivos preparados en {carpeta}")
        return
    registro = carpeta / "registro_operativo.json"
    estado = {"estado": "respaldando", "archivos": []}
    def guardar():
        registro.write_text(json.dumps(estado, indent=2), encoding="utf-8")
    guardar()
    # Respaldar TODOS los destinos antes de comenzar a publicar.
    for ruta, destino in preparados:
        respaldo = respaldar_parquet(destino)
        estado["archivos"].append({"ruta": ruta, "destino": destino, "respaldo": respaldo, "publicado": False})
        guardar()
    estado["estado"] = "publicando"
    guardar()
    intentados = []
    try:
        for item in estado["archivos"]:
            intentados.append(item)
            guardar()
            subir_a_storage(item["ruta"], item["destino"], publicar=True)
            item["publicado"] = True
            guardar()
    except Exception:
        estado["estado"] = "error_restaurando"
        guardar()
        errores = []
        for item in reversed(intentados):
            try:
                restaurar_parquet(item["respaldo"], item["destino"])
            except Exception as exc:
                errores.append(f"{item['destino']}: {exc}")
        estado["estado"] = "restauracion_incompleta" if errores else "restaurado"
        estado["errores"] = errores
        guardar()
        raise RuntimeError(f"Falló la publicación. Revisa {registro}. Errores de restauración: {errores}")
    estado["estado"] = "completado"
    guardar()
    print("Publicación operativa completada.")

if __name__ == "__main__":
    main()
