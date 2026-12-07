"""Genera la entrada de OptiMUS (params.json y labels.json) a partir de la
instancia base del script de prueba, y resuelve la misma instancia con el
modelo propio para tener el valor de referencia.

Uso (desde la carpeta modelo):
    .venv/Scripts/python.exe optimus/generar_entrada.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import ejemplo_minimo_actualizado_descarga as modelo  # noqa: E402

DRIVER_COST = 1.0  # costo del chofer por hora de ruta en la instancia de comparación


def instancia():
    inst = modelo.base_instance()
    inst["driver_cost"] = DRIVER_COST
    return inst


def construir_parametros(inst):
    vehiculos = list(inst["vehicles"])
    envios = list(inst["shipments"])
    servicios = list(inst["services"])
    productos = inst["products"]
    tipos = sorted({c["type"] for v in inst["vehicles"].values() for c in v["compartments"]},
                   reverse=True)  # seco = 0, frio = 1
    usados = set()
    for v in inst["vehicles"].values():
        usados.add(v["start"])
    for o, d, _ in inst["shipments"].values():
        usados.update((o, d))
    for s in inst["services"].values():
        usados.update((s["a"], s["b"]))
    lugares = [l for l in inst["coords"] if l in usados]
    idx = {l: i for i, l in enumerate(lugares)}
    n_comp = max(len(v["compartments"]) for v in inst["vehicles"].values())
    incompatibles = modelo.incompatible_pairs(inst)

    def comp(k, campo, defecto):
        cs = inst["vehicles"][k]["compartments"]
        return [cs[c][campo] if c < len(cs) else defecto for c in range(n_comp)]

    dist = [[round(modelo.dist(inst, a, b), 6) for b in lugares] for a in lugares]
    p = {}

    def add(nombre, shape, tipo, definicion, valor):
        p[nombre] = {"shape": shape, "type": tipo, "definition": definicion, "value": valor}

    add("Horizon", "[]", "float", "Length of the planning period in hours", modelo.PLANNING_HORIZON)
    add("NumLocations", "[]", "int", "Number of locations", len(lugares))
    add("Distance", "[NumLocations, NumLocations]", "float", "Road distance in km between locations", dist)
    add("TravelTime", "[NumLocations, NumLocations]", "float", "Driving time in hours between locations",
        [[round(d / modelo.SPEED, 6) for d in fila] for fila in dist])
    add("NumProducts", "[]", "int", "Number of products", len(productos))
    add("UnitWeight", "[NumProducts]", "float", "Weight of one unit of each product",
        [inst["unit_weight"][q] for q in productos])
    add("UnitVolume", "[NumProducts]", "float", "Volume of one unit of each product",
        [inst["unit_volume"][q] for q in productos])
    add("StorageCost", "[NumProducts]", "float", "Storage cost per unit and night of each product",
        [inst["store"][q] for q in productos])
    add("NumCompTypes", "[]", "int", "Number of compartment types", len(tipos))
    add("ProductAllowedInType", "[NumProducts, NumCompTypes]", "binary",
        "1 if the product may be loaded in a compartment of that type",
        [[int(t in inst["allowed_compartment_types"][q]) for t in tipos] for q in productos])
    add("ProductsCompatible", "[NumProducts, NumProducts]", "binary",
        "1 if the two products may share a compartment",
        [[int(frozenset((a, b)) not in incompatibles) for b in productos] for a in productos])
    add("NumShipments", "[]", "int", "Number of shipments", len(envios))
    add("ShipmentOrigin", "[NumShipments]", "int", "Location index of the origin customer of each shipment",
        [idx[inst["shipments"][m][0]] for m in envios])
    add("ShipmentDestination", "[NumShipments]", "int",
        "Location index of the destination customer of each shipment",
        [idx[inst["shipments"][m][1]] for m in envios])
    add("Demand", "[NumShipments, NumProducts]", "float", "Units of each product in each shipment",
        [[inst["shipments"][m][2].get(q, 0) for q in productos] for m in envios])
    add("NumServices", "[]", "int", "Number of scheduled services", len(servicios))
    add("ServiceOriginPort", "[NumServices]", "int", "Location index of the origin port of each service",
        [idx[inst["services"][s]["a"]] for s in servicios])
    add("ServiceDestPort", "[NumServices]", "int", "Location index of the destination port of each service",
        [idx[inst["services"][s]["b"]] for s in servicios])
    add("LoadOpen", "[NumServices]", "float", "Opening time of the loading window of each service",
        [inst["services"][s]["e"] for s in servicios])
    add("LoadClose", "[NumServices]", "float", "Closing time of the loading window of each service",
        [inst["services"][s]["l"] for s in servicios])
    add("ServiceArrival", "[NumServices]", "float", "Arrival time of each service at its destination port",
        [inst["services"][s]["r"] for s in servicios])
    add("ServiceFare", "[NumServices, NumProducts]", "float", "Fare per unit of each product on each service",
        [[inst["services"][s]["cost"][q] for q in productos] for s in servicios])
    add("HandlingTime", "[]", "float", "Port handling time after a service arrives", inst["handling"])
    add("NumVehicles", "[]", "int", "Number of trucks", len(vehiculos))
    add("VehicleStart", "[NumVehicles]", "int", "Location index where each truck starts",
        [idx[inst["vehicles"][k]["start"]] for k in vehiculos])
    add("VehicleAvailable", "[NumVehicles]", "float", "Earliest departure time of each truck",
        [inst["vehicles"][k]["t"] for k in vehiculos])
    add("FixedCost", "[NumVehicles]", "float", "Fixed cost of using each truck",
        [inst["vehicles"][k]["F"] for k in vehiculos])
    add("CostPerKm", "[NumVehicles]", "float", "Cost per km of each truck",
        [inst["vehicles"][k]["km"] for k in vehiculos])
    add("CostPerHour", "[NumVehicles]", "float", "Driver cost per hour of route duration of each truck",
        [inst["vehicles"][k].get("hour_cost", inst["driver_cost"]) for k in vehiculos])
    add("VehicleMaxWeight", "[NumVehicles]", "float", "Maximum total weight on each truck",
        [inst["vehicles"][k].get("weight_capacity",
                                 sum(c["weight_capacity"] for c in inst["vehicles"][k]["compartments"]))
         for k in vehiculos])
    add("NumCompartments", "[]", "int", "Number of compartments per truck", n_comp)
    add("CompWeightCap", "[NumVehicles, NumCompartments]", "float", "Maximum weight of each compartment",
        [comp(k, "weight_capacity", 0) for k in vehiculos])
    add("CompVolumeCap", "[NumVehicles, NumCompartments]", "float", "Maximum volume of each compartment",
        [comp(k, "volume_capacity", 0) for k in vehiculos])
    add("CompType", "[NumVehicles, NumCompartments]", "int", "Type index of each compartment",
        [[tipos.index(t) for t in comp(k, "type", tipos[0])] for k in vehiculos])
    add("MaxVehiclesPerCustomer", "[]", "int", "Maximum number of different trucks visiting a customer",
        inst["B"])
    add("SplitPenalty", "[]", "float", "Penalty per additional truck visiting a customer", inst["phi"])
    add("CustomerPickupTime", "[]", "float", "Service time of a pick-up at a customer", inst["s_client"])
    add("PortServiceTime", "[]", "float", "Service time of a stop at a port", inst["s_port"])
    add("UnloadRate", "[]", "float", "Unloading hours per unit delivered at the destination customer",
        inst.get("unload_rate", 0.0))
    return p, lugares


def main():
    inst = instancia()
    params, lugares = construir_parametros(inst)
    with open(os.path.join(HERE, "params.json"), "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2)
    with open(os.path.join(HERE, "labels.json"), "w", encoding="utf-8") as f:
        json.dump({"types": ["Mixed-Integer Programming"],
                   "domains": ["Transportation and Logistics"]}, f, indent=2)
    print("ubicaciones (índice -> nombre):", dict(enumerate(lugares)))
    res = modelo.solve(inst)
    modelo.show(res)
    referencia = {k: round(res[k], 4) for k in
                  ("obj", "fixed", "fuel", "driver", "serv", "stor", "div")}
    referencia["status"] = res["status"]
    referencia["routes"] = {k: [(s[0], s[1]) for s in seq] for k, seq in res["routes"].items()}
    with open(os.path.join(HERE, "referencia_modelo_propio.json"), "w", encoding="utf-8") as f:
        json.dump(referencia, f, indent=2, ensure_ascii=False)
    print("referencia:", referencia)


if __name__ == "__main__":
    main()
