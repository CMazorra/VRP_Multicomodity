"""Etapa 1: las instancias en JSON reproducen los datos del modelo exacto.

Criterio de la etapa: los casos de prueba del modelo exacto se guardan en JSON,
se cargan y producen los mismos planes, tramos y costos κ que el script.
"""
import copy
import json
import math
from pathlib import Path

import pytest

import modelo_v5 as modelo
from heuristica.instancia import DIRECTO, PRIMERO, ULTIMO, Instancia

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "instancias"
CASOS = modelo.cases()
TOL = 1e-9

TIPO = {"direct": DIRECTO, "first": PRIMERO, "last": ULTIMO}


def normalizar(obj):
    """Tuplas como listas, para comparar con lo leído del JSON."""
    return json.loads(json.dumps(obj))


@pytest.fixture(params=sorted(CASOS), ids=str)
def caso(request):
    nombre = request.param
    ruta = CARPETA / f"{nombre}.json"
    assert ruta.exists(), f"falta {ruta}: ejecutar python -m heuristica.exportar_casos"
    return nombre, CASOS[nombre], Instancia.desde_json(ruta)


def test_hay_un_json_por_caso():
    assert set(CASOS) <= {p.stem for p in CARPETA.glob("*.json")}
    assert len(CASOS) == 15  # 9 casos, algunos con variantes


def test_json_igual_al_diccionario_del_script(caso):
    nombre, datos, inst = caso
    leido = copy.deepcopy(inst.datos)
    assert leido.pop("speed") == modelo.SPEED
    assert leido == normalizar(datos)


def test_planes_y_kappa(caso):
    _, datos, inst = caso
    planes_modelo = modelo.build_plans(datos)
    assert set(planes_modelo) == set(inst.planes)
    for m, lista in planes_modelo.items():
        assert [p.cadena for p in inst.planes[m]] == [tuple(c) for c in lista]
        for pl in inst.planes[m]:
            for p, q in datos["shipments"][m][2].items():
                if q > 0:
                    assert abs(pl.kappa[p] - modelo.plan_unit_cost(datos, pl.cadena, p)) < TOL


def test_tramos(caso):
    _, datos, inst = caso
    legs = modelo.build_legs(datos, modelo.build_plans(datos))
    assert set(inst.tramos) == {l["id"] for l in legs}
    for l in legs:
        t = inst.tramos[l["id"]]
        assert (t.demanda, t.plan, t.tipo, t.base, t.destino, t.servicio) == \
            (l["m"], tuple(l["plan"]), TIPO[l["kind"]], l["base"], l["loc"], l["s"])


def test_distancias_y_tiempos(caso):
    _, datos, inst = caso
    for a in datos["coords"]:
        for b in datos["coords"]:
            assert abs(inst.dist(a, b) - modelo.dist(datos, a, b)) < TOL
            assert abs(inst.tiempo(a, b) - modelo.travel(datos, a, b)) < TOL


def test_parametros_de_vehiculos(caso):
    _, datos, inst = caso
    for k, v in datos["vehicles"].items():
        vk = inst.vehiculos[k]
        assert vk.base == v["base"] and vk.fijo == v["F"] and vk.km == v["km"]
        assert vk.hora == v.get("hour", datos["driver_cost"])
        assert vk.disponible == v.get("alpha", 0.0)
        assert vk.limite == v.get("latest", datos["horizon"])
        assert all(vk.cap(p) == v["cap"].get(p, 0) for p in datos["products"])


def test_caso8_almacenaje_intermedio():
    """Disponible en P_M el día 1, s2 abre el día 4: tres noches (κ = 1 + 1 + 0,5·3)."""
    inst = Instancia.desde_json(CARPETA / "caso8_encadenados.json")
    # (s2,) también es un plan: el camión del depósito lleva la carga directo a P_M
    assert [p.cadena for p in inst.planes["e2"]] == [(), ("s1", "s2"), ("s2",)]
    assert inst.plan("e2", ("s1", "s2")).kappa == {"seco": 3.5}
    assert inst.plan("e2", ("s2",)).kappa == {"seco": 1.0}


def test_caso1_datos_del_plan():
    inst = Instancia.desde_json(CARPETA / "caso1_base.json")
    pl = inst.plan("e2", ["s1"])
    assert pl.cierre == 40 and pl.liberacion == 58
    assert [t.id for t in pl.tramos] == ["e2:s1:1", "e2:s1:2"]
    assert inst.puertos_flota == {"P_S"}
    assert inst.flota == {"G": ["G1"], "P_S": ["S1"]}
    assert inst.servicios["s1"].dia_apertura == 1 and inst.servicios["s1"].dia_liberacion == 2
    assert list(inst.dias) == list(range(7))


def test_matriz_de_distancias_explicita():
    """Con distances (y sin coords) se usan las distancias dadas; el tiempo es distancia / speed."""
    d = json.loads((CARPETA / "caso1_base.json").read_text(encoding="utf-8"))
    coords = d.pop("coords")
    d["distances"] = {a: {b: 2 * math.dist(pa, pb) for b, pb in coords.items()}
                      for a, pa in coords.items()}
    d["speed"] = 50.0
    inst = Instancia.desde_dict(d)
    assert abs(inst.dist("G", "P_S") - 2 * 880) < TOL
    assert abs(inst.tiempo("G", "P_S") - 2 * 880 / 50) < TOL


@pytest.mark.parametrize("cambio, mensaje", [
    (lambda d: d["shipments"]["e1"].__setitem__(0, "P_H"), "no sale de un depósito"),
    (lambda d: d["services"]["s1"].__setitem__("l", 30), "apertura <= cierre < llegada"),
    (lambda d: d["vehicles"]["G1"].__setitem__("base", "C1"), "no es depósito ni puerto"),
    (lambda d: d["shipments"]["e1"][2].__setitem__("hielo", 3), "clases desconocidas"),
])
def test_instancias_no_validas(cambio, mensaje):
    d = normalizar(modelo.base_instance())
    cambio(d)
    with pytest.raises(ValueError, match=mensaje):
        Instancia.desde_dict(d)


def test_highs_resuelve_el_json_igual_que_el_script():
    """El JSON sirve también como entrada del modelo exacto (útil en la etapa 2)."""
    pytest.importorskip("highspy")
    for nombre in ("caso1_base", "caso8_encadenados", "caso9_chofer"):
        datos = json.loads((CARPETA / f"{nombre}.json").read_text(encoding="utf-8"))
        r_json = modelo.solve(datos)
        r_py = modelo.solve(CASOS[nombre])
        assert r_json["status"] == r_py["status"] == "Optimal"
        assert abs(r_json["obj"] - r_py["obj"]) < 1e-6
