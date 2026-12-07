"""Etapa 2: verificador de soluciones.

Criterios de la etapa:
1. Las soluciones de HiGHS de los casos de prueba, exportadas al formato de
   solución, se aceptan con el mismo costo (tolerancia 1e-6).
2. Las soluciones estropeadas a propósito se detectan.
"""
import json
from copy import deepcopy
from pathlib import Path

import pytest

pytest.importorskip("highspy")

from heuristica.exacto import resolver  # noqa: E402
from heuristica.instancia import Instancia  # noqa: E402
from heuristica.solucion import Parada, Pieza, Solucion  # noqa: E402
from heuristica.verificador import (  # noqa: E402
    dia_llegada_origen, dia_salida_destino, verificar)

CARPETA = Path(__file__).resolve().parent.parent / "instancias"
INFACTIBLES = {"caso3_sin_frio", "caso4b_un_viaje", "caso5b_B1_un_viaje"}
FACTIBLES = sorted(p.stem for p in CARPETA.glob("caso*.json") if p.stem not in INFACTIBLES)
TOL = 1e-6

_cache = {}


def highs(nombre):
    """(instancia, solución exportada, resultado de HiGHS); se resuelve una vez por sesión."""
    if nombre not in _cache:
        inst = Instancia.desde_json(CARPETA / f"{nombre}.json")
        sol, res = resolver(inst)
        _cache[nombre] = (inst, sol, res)
    inst, sol, res = _cache[nombre]
    return inst, sol.copia(), res


# ------------------------------------------------- 1. soluciones de HiGHS
@pytest.mark.parametrize("nombre", FACTIBLES)
def test_acepta_la_solucion_de_highs_con_su_costo(nombre):
    inst, sol, res = highs(nombre)
    r = verificar(inst, sol)
    assert r.valida, r.resumen()
    c = r.costo
    assert abs(c.total - res["obj"]) < TOL
    for nuestro, suyo in ((c.fijo, "fixed"), (c.km, "km"), (c.chofer, "driver"),
                          (c.servicios, "serv"), (c.almacenaje_origen, "stor_origin"),
                          (c.almacenaje_destino, "stor_dest"), (c.division, "div")):
        assert abs(nuestro - res[suyo]) < TOL, suyo


@pytest.mark.parametrize("nombre", sorted(INFACTIBLES))
def test_casos_infactibles(nombre):
    inst = Instancia.desde_json(CARPETA / f"{nombre}.json")
    sol, res = resolver(inst)
    assert sol is None and res["status"] == "Infeasible"


def test_la_solucion_sobrevive_al_json(tmp_path):
    inst, sol, res = highs("caso1_base")
    sol.guardar(tmp_path / "s.json")
    r = verificar(inst, Solucion.cargar(tmp_path / "s.json"))
    assert r.valida and abs(r.costo.total - res["obj"]) < TOL


def test_valores_a_mano():
    """Costos de la tabla 2 de la formulación."""
    esperado = {"caso1_base": 267.78, "caso2a_cierre_0.3": 998.91, "caso4a_dos_viajes": 131.03,
                "caso4c_capacidad_10": 130.96, "caso5a_B2": 256.06, "caso5c_B1_dos_viajes": 136.06,
                "caso9_chofer": 119.63}
    for nombre, valor in esperado.items():
        inst, sol, _ = highs(nombre)
        assert round(verificar(inst, sol).costo.total, 2) == valor
    inst, sol, _ = highs("caso6a_limite_regreso")
    assert abs(verificar(inst, sol).costo.almacenaje_origen - 3.0) < TOL
    inst, sol, _ = highs("caso7_almacenaje_destino")
    assert abs(verificar(inst, sol).costo.almacenaje_destino - 4.5) < TOL
    inst, sol, _ = highs("caso8_encadenados")
    assert abs(verificar(inst, sol).costo.servicios - 21.0) < TOL


def test_convencion_de_medianoche():
    inst = Instancia.desde_json(CARPETA / "caso1_base.json")
    # origen: llegar justo a medianoche cuenta como el día siguiente
    assert dia_llegada_origen(inst, 47.9) == 1
    assert dia_llegada_origen(inst, 48.0) == 2
    assert dia_llegada_origen(inst, 48.0 - 1e-8) == 2
    # destino: salir justo a medianoche cuenta como el día anterior
    assert dia_salida_destino(inst, 48.0) == 1
    assert dia_salida_destino(inst, 48.0 + 1e-8) == 1
    assert dia_salida_destino(inst, 48.1) == 2
    assert dia_salida_destino(inst, 0.0) == 0
    assert dia_llegada_origen(inst, 168.0) == 6


def test_esperar_antes_del_puerto_evita_una_noche():
    """Fijar la llegada más tarde (esperar) cambia el día de llegada y el almacenaje."""
    inst, sol, _ = highs("caso6b_sin_limite")
    g1 = sol.viajes["G1"][0]
    puerto = next(st for st in g1.paradas if st.ubicacion == "P_H")
    puerto.llegada = 47.0             # día 1: s1 abre el día 2 -> una noche
    r1 = verificar(inst, sol)
    puerto.llegada = 48.0             # medianoche: día 2 -> ninguna
    r2 = verificar(inst, sol)
    assert r1.valida and r2.valida
    assert abs(r1.costo.almacenaje_origen - 3.0) < TOL and abs(r2.costo.almacenaje_origen) < TOL


# --------------------------------------------- 2. soluciones estropeadas
def sin_llegadas(viaje):
    for st in viaje.paradas:
        st.llegada = None


def sobrecarga(inst, sol):
    """caso 4a: juntar los dos viajes de capacidad 5 en uno (4 + 5 = 9)."""
    v1, v2 = sol.viajes["G1"]
    v1.paradas += v2.paradas
    sin_llegadas(v1)
    sol.viajes["G1"] = [v1]


def llega_tarde_al_cierre(inst, sol):
    """caso 1: salir del depósito tan tarde que no se termina de descargar antes de las 40."""
    v = sol.viajes["G1"][0]
    v.salida = 39.6
    sin_llegadas(v)


def sale_antes_de_la_liberacion(inst, sol):
    """caso 1: la flota del puerto sale a las 50; la carga está disponible a las 58."""
    v = sol.viajes["S1"][0]
    v.salida = 50.0
    sin_llegadas(v)


def demanda_incompleta(inst, sol):
    """caso 1: se entregan 3 de las 4 unidades de e1 (reparto y viaje coherentes entre sí)."""
    sol.reparto["e1"][()]["seco"] = 3.0
    for st in sol.viajes["G1"][0].paradas:
        for pz in st.piezas:
            if pz.tramo == "e1:D":
                pz.cantidad["seco"] = 3.0


def tramo_descuadrado(inst, sol):
    """caso 1: el último tramo de e2 lleva 5 y su plan reparte 6."""
    for st in sol.viajes["S1"][0].paradas:
        for pz in st.piezas:
            if pz.tramo == "e2:s1:2":
                pz.cantidad["seco"] = 5.0


def flota_equivocada(inst, sol):
    """caso 1: el camión del depósito entrega el último tramo de e2 en C2."""
    s1 = sol.viajes["S1"][0]
    st = next(st for st in s1.paradas if st.ubicacion == "C2")
    s1.paradas.remove(st)
    sin_llegadas(s1)
    g1 = sol.viajes["G1"][0]
    g1.paradas.append(Parada("C2", st.piezas))
    sin_llegadas(g1)


def ubicacion_repetida(inst, sol):
    """caso 1: el viaje del puerto pasa dos veces por C2."""
    s1 = sol.viajes["S1"][0]
    sin_llegadas(s1)
    st = next(st for st in s1.paradas if st.ubicacion == "C2")
    st.piezas[0].cantidad["seco"] = 3.0
    s1.paradas.append(Parada("C2", [Pieza("e2:s1:2", {"seco": 3.0})]))


def viajes_solapados(inst, sol):
    """caso 4a: el segundo viaje sale a la vez que el primero."""
    v1, v2 = sol.viajes["G1"]
    v2.salida = v1.salida
    sin_llegadas(v2)


def demasiados_viajes(inst, sol):
    """caso 4c (un viaje como máximo): repartir el viaje en dos."""
    v = sol.viajes["G1"][0]
    sin_llegadas(v)
    otro = deepcopy(v)
    v.paradas, otro.paradas = v.paradas[:1], v.paradas[1:]
    otro.salida = v.salida + 10
    sol.viajes["G1"].append(otro)


def fuera_del_horizonte(inst, sol):
    """caso 1: la flota del puerto sale a las 167,5; el viaje dura casi una hora."""
    v = sol.viajes["S1"][0]
    v.salida = 167.5
    sin_llegadas(v)


def llegada_imposible(inst, sol):
    """caso 1: llegar a C2 a la misma hora en que se sale del puerto."""
    v = sol.viajes["S1"][0]
    v.paradas[0].llegada = v.salida


def pasa_el_limite_de_regreso(inst, sol):
    """caso 6a: el camión debe volver antes de las 30."""
    v = sol.viajes["G1"][0]
    v.salida = 29.0
    sin_llegadas(v)


def antes_de_disponible(inst, sol):
    """caso 7: la flota del puerto solo está disponible desde las 80."""
    v = sol.viajes["S1"][0]
    v.salida = 58.0
    sin_llegadas(v)


def plan_inexistente(inst, sol):
    """caso 1: un plan con un servicio que no existe."""
    sol.reparto["e1"][("s9",)] = {"seco": 1.0}


def con_pendientes(inst, sol):
    sol.pendientes.append("e1")


def sin_salida(inst, sol):
    sol.viajes["G1"][0].salida = None


ESTROPEADAS = [
    ("caso4a_dos_viajes", sobrecarga, "capacidad"),
    ("caso1_base", llega_tarde_al_cierre, "cierre"),
    ("caso1_base", sale_antes_de_la_liberacion, "liberacion"),
    ("caso1_base", demanda_incompleta, "cobertura"),
    ("caso1_base", tramo_descuadrado, "tramo"),
    ("caso1_base", flota_equivocada, "flota"),
    ("caso1_base", ubicacion_repetida, "repetida"),
    ("caso4a_dos_viajes", viajes_solapados, "solape"),
    ("caso4c_capacidad_10", demasiados_viajes, "viajes"),
    ("caso1_base", fuera_del_horizonte, "horizonte"),
    ("caso1_base", llegada_imposible, "llegada"),
    ("caso6a_limite_regreso", pasa_el_limite_de_regreso, "limite"),
    ("caso7_almacenaje_destino", antes_de_disponible, "disponibilidad"),
    ("caso1_base", plan_inexistente, "plan"),
    ("caso1_base", con_pendientes, "pendientes"),
    ("caso1_base", sin_salida, "salida"),
]


@pytest.mark.parametrize("nombre, estropear, tipo", ESTROPEADAS,
                         ids=[f.__name__ for _, f, _ in ESTROPEADAS])
def test_detecta_soluciones_estropeadas(nombre, estropear, tipo):
    inst, sol, _ = highs(nombre)
    assert verificar(inst, sol).valida
    estropear(inst, sol)
    for v in sol.viajes.values():
        for viaje in v:
            viaje.invalidar()
    r = verificar(inst, sol)
    assert not r.valida
    assert tipo in r.tipos(), r.resumen()


def test_cota_B_superada():
    """caso 5a resuelto con B = 2 (dos vehículos para C1) y verificado con B = 1."""
    _, sol, _ = highs("caso5a_B2")
    datos = json.loads((CARPETA / "caso5a_B2.json").read_text(encoding="utf-8"))
    datos["B"] = 1
    r = verificar(Instancia.desde_dict(datos), sol)
    assert r.tipos() == {"cota_B"}
    assert abs(r.costo.division - 20.0) < TOL  # φ por el vehículo adicional


def test_cli(tmp_path, capsys):
    from heuristica.verificador import main
    _, sol, _ = highs("caso1_base")
    sol.guardar(tmp_path / "s.json")
    assert main([str(CARPETA / "caso1_base.json"), str(tmp_path / "s.json")]) == 0
    assert "VÁLIDA" in capsys.readouterr().out
    sol.viajes["S1"][0].salida = 50.0
    sol.guardar(tmp_path / "s.json")
    assert main([str(CARPETA / "caso1_base.json"), str(tmp_path / "s.json")]) == 1
