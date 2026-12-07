"""Exporta a JSON las instancias de prueba del modelo exacto (carpeta modelo).

Uso, desde la raíz del repositorio:

    python -m heuristica.exportar_casos            # escribe instancias/*.json
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "modelo"))

import modelo_v5 as modelo  # noqa: E402

from .instancia import VELOCIDAD, Instancia, guardar_json  # noqa: E402

DESTINO = RAIZ / "instancias"


def exportar(destino: Path = DESTINO) -> list:
    rutas = []
    for nombre, datos in modelo.cases().items():
        datos["speed"] = VELOCIDAD
        ruta = destino / f"{nombre}.json"
        guardar_json(datos, ruta)
        rutas.append(ruta)
    return rutas


if __name__ == "__main__":
    for ruta in exportar():
        print(Instancia.desde_json(ruta).resumen())
