"""Resuelve una instancia con el modelo exacto (HiGHS) y la exporta al formato de solución.

Uso:
    python -m heuristica.exacto instancia.json [-o solucion.json] [--tiempo 120]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modelo"))

import modelo_v5 as modelo  # noqa: E402

from .instancia import Instancia  # noqa: E402
from .solucion import Parada, Pieza, Solucion, Viaje  # noqa: E402

CERO = 1e-7  # por debajo, una cantidad de HiGHS se considera cero


def _positivas(cant: dict) -> dict:
    return {p: q for p, q in cant.items() if q > CERO}


def resolver(inst: Instancia, tiempo: float = 120) -> tuple:
    """Devuelve (solución o None, resultado de modelo.solve)."""
    res = modelo.solve(inst.datos, time_limit=tiempo)
    if "detail" not in res:
        return None, res
    return solucion_desde_highs(inst, res), res


def solucion_desde_highs(inst: Instancia, res: dict) -> Solucion:
    sol = Solucion.vacia(inst)
    for (m, cadena), cant in res["split"].items():
        cant = _positivas(cant)
        if cant:
            sol.reparto[m][tuple(cadena)] = cant
    for (k, t) in sorted(res["detail"]):
        viaje = res["detail"][k, t]
        paradas = []
        for st in viaje["stops"]:
            piezas = [Pieza(tramo, _positivas(c)) for tramo, c in st["legs"].items() if _positivas(c)]
            paradas.append(Parada(st["loc"], piezas, llegada=st["arrival"]))
        sol.viajes[k].append(Viaje(paradas, salida=viaje["start"]))
    return sol


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("instancia")
    ap.add_argument("-o", "--salida", help="archivo JSON de la solución")
    ap.add_argument("--tiempo", type=float, default=120, help="tiempo límite en segundos")
    args = ap.parse_args(argv)
    inst = Instancia.desde_json(args.instancia)
    sol, res = resolver(inst, args.tiempo)
    print(f"{inst.nombre}: {res['status']} en {res['time']:.1f} s", end="")
    if sol is None:
        print()
        return 1
    print(f", objetivo {res['obj']:.6f}")
    if args.salida:
        sol.guardar(args.salida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
