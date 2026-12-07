"""Etapa 1: representación de la solución y su formato JSON."""
from pathlib import Path

from heuristica.instancia import Instancia
from heuristica.solucion import Parada, Pieza, Solucion, Viaje

CARPETA = Path(__file__).resolve().parent.parent / "instancias"


def solucion_caso1(inst):
    """La solución óptima del caso 1: C1 directo; C2 y C3 por s1."""
    sol = Solucion.vacia(inst)
    sol.reparto["e1"][()] = {"seco": 4.0}
    sol.reparto["e2"][("s1",)] = {"seco": 6.0}
    sol.reparto["e3"][("s1",)] = {"frio": 3.0}
    sol.viajes["G1"].append(Viaje([
        Parada("C1", [Pieza("e1:D", {"seco": 4.0})]),
        Parada("P_H", [Pieza("e2:s1:1", {"seco": 6.0}), Pieza("e3:s1:1", {"frio": 3.0})]),
    ], salida=38.0))
    sol.viajes["S1"].append(Viaje([
        Parada("C2", [Pieza("e2:s1:2", {"seco": 6.0})]),
        Parada("C3", [Pieza("e3:s1:2", {"frio": 3.0})]),
    ], salida=58.0))
    return sol


def test_carga_km_y_capacidad():
    inst = Instancia.desde_json(CARPETA / "caso1_base.json")
    sol = solucion_caso1(inst)
    g1 = sol.viajes["G1"][0]
    assert g1.carga() == {"seco": 10.0, "frio": 3.0}
    km = inst.dist("G", "C1") + inst.dist("C1", "P_H") + inst.dist("P_H", "G")
    assert abs(g1.km(inst, "G") - km) < 1e-9
    assert g1.cabe(inst, "G1") and g1.cabe(inst, "G1", {"seco": 10.0})
    assert not g1.cabe(inst, "G1", {"seco": 10.5})

    g1.paradas[0].piezas[0].cantidad["seco"] = 5.0
    assert g1.carga()["seco"] == 10.0  # caché sin invalidar
    g1.invalidar()
    assert g1.carga()["seco"] == 11.0


def test_consultas():
    inst = Instancia.desde_json(CARPETA / "caso1_base.json")
    sol = solucion_caso1(inst)
    assert sorted(sol.vehiculos_usados()) == ["G1", "S1"]
    assert sol.piezas_por_tramo()["e2:s1:2"] == {"seco": 6.0}
    assert sol.vehiculos_por_cliente(inst) == {"C1": {"G1"}, "C2": {"S1"}, "C3": {"S1"}}


def test_json_ida_y_vuelta(tmp_path):
    inst = Instancia.desde_json(CARPETA / "caso1_base.json")
    sol = solucion_caso1(inst)
    ruta = tmp_path / "sol.json"
    sol.guardar(ruta)
    otra = Solucion.cargar(ruta)
    assert otra.to_dict() == sol.to_dict()
    assert otra.reparto["e1"] == {(): {"seco": 4.0}}
    assert otra.viajes["S1"][0].salida == 58.0


def test_copia_independiente():
    inst = Instancia.desde_json(CARPETA / "caso1_base.json")
    sol = solucion_caso1(inst)
    c = sol.copia()
    c.viajes["G1"][0].paradas.pop()
    assert len(sol.viajes["G1"][0].paradas) == 2
