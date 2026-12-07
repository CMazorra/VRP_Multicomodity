"""Prueba del modelo simplificado (v5) con HiGHS.

Estructura acordada con la tutora el 22 de noviembre de 2026:
- Cada región tiene un depósito común; las demandas salen de él hacia
  clientes finales.
- La flota del depósito sale y vuelve al depósito: entrega directamente a
  clientes o lleva la carga al puerto de origen de un servicio.
- Cada puerto de destino tiene su propia flota, que sale del puerto cuando la
  carga está disponible, entrega a los clientes y vuelve al puerto.
- Los productos son las clases de compartimento (seco, frío, ...): cada
  vehículo tiene una capacidad por clase.
- Cada vehículo puede hacer varios viajes, cada uno saliendo y volviendo a su
  base. El costo fijo se paga una vez; el chofer cobra las horas de cada viaje.
- Almacenaje por noches en el puerto de origen, en los intermedios y en el de
  destino.
"""
import itertools
import math
import time
from copy import deepcopy

import highspy

DAY = 24.0
SPEED = 60.0  # km/h


# ---------------------------------------------------------------------------
# Instancia de referencia
# ---------------------------------------------------------------------------
def base_instance():
    return {
        "horizon": 168.0,
        "coords": {
            "G": (-20, 0),      # depósito de la región de origen
            "P_H": (0, 0),      # puerto de origen
            "P_S": (860, 0),    # puerto de destino, con flota propia
            "C1": (-10, 15),    # cliente cercano al depósito
            "C2": (870, 12),    # clientes al otro lado del servicio
            "C3": (850, -10),
        },
        "depots": ["G"],
        "ports": ["P_H", "P_S"],
        "products": ["seco", "frio"],
        "shipments": {
            "e1": ("G", "C1", {"seco": 4}),
            "e2": ("G", "C2", {"seco": 6}),
            "e3": ("G", "C3", {"frio": 3}),
        },
        # lunes 0:00 = hora 0; abre martes 12:00, cierra martes 16:00 y llega
        # al puerto de destino el miércoles 9:00
        "services": {
            "s1": {"a": "P_H", "b": "P_S", "e": 36, "l": 40, "r": 57,
                   "cost": {"seco": 2.0, "frio": 6.0}},
        },
        "vehicles": {
            "G1": {"base": "G", "cap": {"seco": 20, "frio": 10}, "F": 100.0, "km": 0.5},
            "S1": {"base": "P_S", "cap": {"seco": 20, "frio": 10}, "F": 80.0, "km": 0.5},
        },
        "max_trips": 2,
        "B": 2, "phi": 20.0,
        "store": {"seco": 0.5, "frio": 0.5},
        "handling": 1.0,      # eta: el operador deja la carga disponible tras la llegada
        "port_service": 0.5,  # tiempo del camión al descargar en el puerto de origen
        "unload_rate": 0.0,   # beta: horas por unidad descargada en un cliente
        "driver_cost": 0.0,   # costo del chofer por hora de viaje (si el vehículo no lo fija)
    }


def dist(inst, a, b):
    (x1, y1), (x2, y2) = inst["coords"][a], inst["coords"][b]
    return math.hypot(x1 - x2, y1 - y2)


def travel(inst, a, b):
    return dist(inst, a, b) / SPEED


# ---------------------------------------------------------------------------
# Planes y tramos
# ---------------------------------------------------------------------------
def build_plans(inst):
    """Planes de cada envío: directo o una cadena de servicios compatibles.

    La cadena termina en un puerto con flota propia, que hace el último tramo.
    """
    services = inst["services"]
    eta = inst["handling"]
    fleet_ports = {v["base"] for v in inst["vehicles"].values() if v["base"] in inst["ports"]}
    chains = []

    def extend(chain):
        chains.append(tuple(chain))
        last = services[chain[-1]]
        for s, sv in services.items():
            if s in chain:
                continue
            if sv["a"] == last["b"] and last["r"] + eta <= sv["l"]:
                extend(chain + [s])

    for s in services:
        extend([s])
    chains = [c for c in chains if services[c[-1]]["b"] in fleet_ports]
    allowed = inst.get("allowed")  # opcional: restringir los servicios por envío
    plans = {}
    for m in inst["shipments"]:
        plans[m] = [()] + [c for c in chains
                           if allowed is None or m not in allowed or set(c) <= set(allowed[m])]
    return plans


def plan_unit_cost(inst, chain, p):
    """Tarifas de los servicios más el almacenaje en los puertos intermedios."""
    services = inst["services"]
    eta = inst["handling"]
    cost = sum(services[s]["cost"][p] for s in chain)
    for s_prev, s_next in zip(chain, chain[1:]):
        free_day = math.floor((services[s_prev]["r"] + eta) / DAY)
        open_day = math.floor(services[s_next]["e"] / DAY)
        cost += inst["store"][p] * max(0, open_day - free_day)
    return cost


def build_legs(inst, plans):
    """Tramos terrestres: directo, primero (al puerto) y último (al cliente)."""
    legs = []
    services = inst["services"]
    for m, (origin, client, _) in inst["shipments"].items():
        for chain in plans[m]:
            if not chain:
                legs.append(dict(id=f"{m}:D", m=m, plan=chain, kind="direct",
                                 base=origin, loc=client, s=None))
            else:
                key = "-".join(chain)
                legs.append(dict(id=f"{m}:{key}:1", m=m, plan=chain, kind="first",
                                 base=origin, loc=services[chain[0]]["a"], s=chain[0]))
                legs.append(dict(id=f"{m}:{key}:2", m=m, plan=chain, kind="last",
                                 base=services[chain[-1]]["b"], loc=client, s=chain[-1]))
    return legs


# ---------------------------------------------------------------------------
# Modelo
# ---------------------------------------------------------------------------
def solve(inst, time_limit=120, verbose=False):
    t0 = time.time()
    H = inst["horizon"]
    P = inst["products"]
    K = list(inst["vehicles"])
    veh = inst["vehicles"]
    trips = range(inst["max_trips"])
    days = range(math.ceil(H / DAY))
    big = 2 * H + 100.0
    eta = inst["handling"]
    sig_port = inst["port_service"]
    beta = inst["unload_rate"]
    ports = set(inst["ports"])

    plans = build_plans(inst)
    legs = build_legs(inst, plans)
    lg = {l["id"]: l for l in legs}
    dem = {m: v[2] for m, v in inst["shipments"].items()}
    Pm = {m: [p for p in P if dem[m].get(p, 0) > 0] for m in dem}
    clients = sorted({v[1] for v in inst["shipments"].values()})

    leg_k = {k: [l for l in legs if l["base"] == veh[k]["base"]] for k in K}
    V = {k: sorted({l["loc"] for l in leg_k[k]}) for k in K}
    hour_cost = {k: veh[k].get("hour", inst["driver_cost"]) for k in K}

    h = highspy.Highs()
    h.setOptionValue("output_flag", verbose)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("mip_rel_gap", 0.0)
    for name, value in inst.get("highs_options", {}).items():
        h.setOptionValue(name, value)

    # --- variables ------------------------------------------------------
    q = {(m, pl, p): h.addVariable(lb=0, ub=dem[m][p])
         for m in dem for pl in plans[m] for p in Pm[m]}
    u = {(k, t, l["id"], p): h.addVariable(lb=0, ub=min(dem[l["m"]][p], veh[k]["cap"].get(p, 0)))
         for k in K for t in trips for l in leg_k[k] for p in Pm[l["m"]]}
    w = {(k, t, l["id"]): h.addBinary() for k in K for t in trips for l in leg_k[k]}
    eta_v = {(k, t): h.addBinary() for k in K for t in trips}
    y = {(k, t, i): h.addBinary() for k in K for t in trips for i in V[k]}
    nodes = {k: [veh[k]["base"]] + V[k] for k in K}
    x = {(k, t, i, j): h.addBinary()
         for k in K for t in trips for i in nodes[k] for j in nodes[k] if i != j}
    S = {(k, t): h.addVariable(lb=0, ub=H) for k in K for t in trips}
    R = {(k, t): h.addVariable(lb=0, ub=H) for k in K for t in trips}
    A = {(k, t, i): h.addVariable(lb=0, ub=H) for k in K for t in trips for i in V[k]}
    zC = {(c, k): h.addBinary() for c in clients for k in K if c in V[k]}
    # día de llegada al puerto de origen (por puerto, vehículo y viaje)
    first_k = {k: [l for l in leg_k[k] if l["kind"] == "first"] for k in K}
    last_k = {k: [l for l in leg_k[k] if l["kind"] == "last"] for k in K}
    origin_ports = {k: sorted({l["loc"] for l in first_k[k]}) for k in K}
    zO = {(k, t, i, g): h.addBinary() for k in K for t in trips for i in origin_ports[k] for g in days}
    # día de salida de un viaje de la flota del puerto de destino
    zS = {(k, t, g): h.addBinary() for k in K if last_k[k] for t in trips for g in days}
    psi_ub = max(sum(inst["store"][p] * d for p, d in dm.items()) for dm in dem.values())
    psi = {(k, t, l["id"], g): h.addVariable(lb=0, ub=psi_ub)
           for k in K for t in trips for l in first_k[k] + last_k[k] for g in days}

    def unload(k, t, i):
        """Tiempo de servicio del viaje (k, t) en la ubicación i."""
        if i in ports:
            return sig_port
        return beta * sum(u[k, t, l["id"], p] for l in leg_k[k] if l["loc"] == i
                          for p in Pm[l["m"]])

    # --- restricciones --------------------------------------------------
    for m in dem:
        for p in Pm[m]:
            h.addConstr(sum(q[m, pl, p] for pl in plans[m]) == dem[m][p])      # cobertura
    for l in legs:
        for p in Pm[l["m"]]:
            h.addConstr(sum(u[k, t, l["id"], p] for k in K if l in leg_k[k] for t in trips)
                        == q[l["m"], l["plan"], p])                              # reparto
    for k in K:
        vk = veh[k]
        base = vk["base"]
        for t in trips:
            for p in P:
                h.addConstr(sum(u[k, t, l["id"], p] for l in leg_k[k] if p in Pm[l["m"]])
                            <= vk["cap"].get(p, 0) * eta_v[k, t])                # capacidad
            for l in leg_k[k]:
                for p in Pm[l["m"]]:
                    h.addConstr(u[k, t, l["id"], p] <= dem[l["m"]][p] * w[k, t, l["id"]])
                h.addConstr(w[k, t, l["id"]] <= y[k, t, l["loc"]])
            # rutas cerradas desde la base
            h.addConstr(sum(x[k, t, base, j] for j in V[k]) == eta_v[k, t])
            for i in V[k]:
                h.addConstr(sum(x[k, t, j, i] for j in nodes[k] if j != i) == y[k, t, i])
                h.addConstr(sum(x[k, t, i, j] for j in nodes[k] if j != i) == y[k, t, i])
                h.addConstr(y[k, t, i] <= eta_v[k, t])
            if t + 1 in trips:
                h.addConstr(eta_v[k, t + 1] <= eta_v[k, t])
                h.addConstr(S[k, t + 1] >= R[k, t])                              # viajes sucesivos
            # tiempos
            h.addConstr(S[k, t] >= vk.get("alpha", 0.0))
            h.addConstr(R[k, t] <= vk.get("latest", H))
            h.addConstr(R[k, t] >= S[k, t])
            h.addConstr(R[k, t] - S[k, t] <= H * eta_v[k, t])
            for j in V[k]:
                h.addConstr(A[k, t, j] >= S[k, t] + travel(inst, base, j) - big * (1 - x[k, t, base, j]))
            for i in V[k]:
                for j in V[k]:
                    if i != j:
                        h.addConstr(A[k, t, j] >= A[k, t, i] + unload(k, t, i) + travel(inst, i, j)
                                    - big * (1 - x[k, t, i, j]))
                h.addConstr(R[k, t] >= A[k, t, i] + unload(k, t, i) + travel(inst, i, base)
                            - big * (1 - x[k, t, i, base]))
            # cierre de carga: la descarga en el puerto termina antes del cierre
            for l in first_k[k]:
                close = inst["services"][l["s"]]["l"]
                h.addConstr(A[k, t, l["loc"]] + sig_port <= close + big * (1 - w[k, t, l["id"]]))
            # liberación: el viaje del puerto de destino sale con la carga ya disponible
            for l in last_k[k]:
                release = inst["services"][l["s"]]["r"] + eta
                h.addConstr(S[k, t] >= release - big * (1 - w[k, t, l["id"]]))
            # día de llegada al puerto de origen
            for i in origin_ports[k]:
                h.addConstr(sum(zO[k, t, i, g] for g in days) == y[k, t, i])
                for g in days:
                    h.addConstr(A[k, t, i] >= DAY * g - big * (1 - zO[k, t, i, g]))
                    h.addConstr(A[k, t, i] <= DAY * (g + 1) + big * (1 - zO[k, t, i, g]))
            # día de salida del viaje desde el puerto de destino
            if last_k[k]:
                h.addConstr(sum(zS[k, t, g] for g in days) == eta_v[k, t])
                for g in days:
                    h.addConstr(S[k, t] >= DAY * g - big * (1 - zS[k, t, g]))
                    h.addConstr(S[k, t] <= DAY * (g + 1) + big * (1 - zS[k, t, g]))
            # almacenaje: reparto de la cantidad ponderada según el día elegido
            for l in first_k[k] + last_k[k]:
                h.addConstr(sum(psi[k, t, l["id"], g] for g in days)
                            == sum(inst["store"][p] * u[k, t, l["id"], p] for p in Pm[l["m"]]))
                for g in days:
                    day_bin = zO[k, t, l["loc"], g] if l["kind"] == "first" else zS[k, t, g]
                    h.addConstr(psi[k, t, l["id"], g] <= psi_ub * day_bin)
    # división por cliente
    for c in clients:
        ks = [k for k in K if c in V[k]]
        for k in ks:
            for t in trips:
                h.addConstr(zC[c, k] >= y[k, t, c])
        h.addConstr(sum(zC[c, k] for k in ks) <= inst["B"])

    # --- objetivo -------------------------------------------------------
    def storage_coef(l, g):
        sv = inst["services"][l["s"]]
        if l["kind"] == "first":
            return max(0, math.floor(sv["e"] / DAY) - g)
        return max(0, g - math.floor((sv["r"] + eta) / DAY))

    c_fixed = sum(veh[k]["F"] * eta_v[k, 0] for k in K)
    c_km = sum(veh[k]["km"] * dist(inst, i, j) * x[k, t, i, j]
               for k in K for t in trips for i in nodes[k] for j in nodes[k] if i != j)
    c_driver = sum(hour_cost[k] * (R[k, t] - S[k, t]) for k in K for t in trips)
    c_serv = sum(plan_unit_cost(inst, pl, p) * q[m, pl, p]
                 for m in dem for pl in plans[m] if pl for p in Pm[m])
    c_stor = sum(storage_coef(l, g) * psi[k, t, l["id"], g]
                 for k in K for t in trips for l in first_k[k] + last_k[k] for g in days)
    c_div = inst["phi"] * sum(sum(zC[c, k] for k in K if c in V[k]) - 1 for c in clients)
    h.minimize(c_fixed + c_km + c_driver + c_serv + c_stor + c_div)

    status = h.modelStatusToString(h.getModelStatus())
    res = {"status": status, "time": time.time() - t0,
           "n_vars": h.getNumCol(), "n_cons": h.getNumRow()}
    if status not in ("Optimal", "Time limit reached"):
        return res
    val = h.val

    def num(expr):
        return float(expr) if isinstance(expr, (int, float)) else val(expr)

    res["obj"] = h.getInfo().objective_function_value
    res["fixed"] = num(c_fixed)
    res["km"] = num(c_km)
    res["serv"] = num(c_serv)
    res["div"] = num(c_div)
    res["stor_origin"] = sum(storage_coef(l, g) * val(psi[k, t, l["id"], g])
                             for k in K for t in trips for l in first_k[k] for g in days)
    res["stor_dest"] = sum(storage_coef(l, g) * val(psi[k, t, l["id"], g])
                           for k in K for t in trips for l in last_k[k] for g in days)
    res["plans"] = {(m, pl): {p: round(val(q[m, pl, p]), 4) for p in Pm[m]}
                    for m in dem for pl in plans[m] if any(val(q[m, pl, p]) > 1e-6 for p in Pm[m])}
    routes, hours = {}, {}
    for k in K:
        base = veh[k]["base"]
        for t in trips:
            if val(eta_v[k, t]) < 0.5:
                continue
            seq, cur, end = [], base, val(S[k, t])
            while True:
                nxt = next(j for j in nodes[k] if j != cur and val(x[k, t, cur, j]) > 0.5)
                if nxt == base:
                    end += 0  # se recalcula abajo
                    break
                load = {p: round(sum(val(u[k, t, l["id"], p]) for l in leg_k[k]
                                     if l["loc"] == nxt and p in Pm[l["m"]]), 4) for p in P}
                seq.append((nxt, round(val(A[k, t, nxt]), 3), {p: v for p, v in load.items() if v > 1e-6}))
                cur = nxt
            # duración real del viaje, calculada con las paradas visitadas
            last_stop = seq[-1][0]
            back = val(A[k, t, last_stop]) + num(unload(k, t, last_stop)) + travel(inst, last_stop, base)
            routes[k, t] = {"start": round(val(S[k, t]), 3), "stops": seq, "back": round(back, 3)}
            hours[k, t] = back - val(S[k, t])
    res["routes"] = routes
    res["trip_hours"] = hours
    # valores sin redondear, para exportar la solución (heurística, etapa 2)
    res["split"] = {(m, pl): {p: val(q[m, pl, p]) for p in Pm[m]} for m in dem for pl in plans[m]}
    detail = {}
    for (k, t), r in routes.items():
        stops = []
        for loc, _, _ in r["stops"]:
            loads = {l["id"]: {p: val(u[k, t, l["id"], p]) for p in Pm[l["m"]]}
                     for l in leg_k[k] if l["loc"] == loc}
            stops.append({"loc": loc, "arrival": val(A[k, t, loc]), "legs": loads})
        detail[k, t] = {"start": val(S[k, t]), "stops": stops}
    res["detail"] = detail
    res["driver"] = sum(hour_cost[k] * hrs for (k, _), hrs in hours.items())
    res["vehicles_per_client"] = {c: sum(1 for k in K if c in V[k] and val(zC[c, k]) > 0.5)
                                  for c in clients}
    return res


# ---------------------------------------------------------------------------
# Cálculos independientes y utilidades de prueba
# ---------------------------------------------------------------------------
def tour_length(inst, base, locs):
    """Recorrido cerrado más corto desde la base que visita todas las ubicaciones."""
    if not locs:
        return 0.0
    best = math.inf
    for perm in itertools.permutations(locs):
        pts = [base, *perm, base]
        best = min(best, sum(dist(inst, a, b) for a, b in zip(pts, pts[1:])))
    return best


def check(name, cond, detail=""):
    print(f"  [{'OK' if cond else 'FALLA'}] {name} {detail}")
    return cond


def show(res):
    print(f"  estado={res['status']}  tiempo={res['time']:.1f}s  "
          f"variables={res['n_vars']} restricciones={res['n_cons']}")
    if "obj" not in res:
        return
    print(f"  objetivo={res['obj']:.4f}  fijo={res['fixed']:.1f} km={res['km']:.4f} "
          f"chofer={res['driver']:.4f} servicios={res['serv']:.2f} "
          f"almacenaje origen={res['stor_origin']:.2f} destino={res['stor_dest']:.2f} "
          f"division={res['div']:.1f}")
    print(f"  planes={res['plans']}")
    for (k, t), r in res["routes"].items():
        print(f"  {k} viaje {t + 1}: sale {r['start']}, vuelve {r['back']}, paradas {r['stops']}")


def total_ok(res, tol=1e-4):
    parts = res["fixed"] + res["km"] + res["driver"] + res["serv"] + \
        res["stor_origin"] + res["stor_dest"] + res["div"]
    return abs(parts - res["obj"]) < tol


# ---------------------------------------------------------------------------
# Casos de prueba
# ---------------------------------------------------------------------------
def cases():
    """Todas las instancias que resuelve main(), por nombre y en el mismo orden.

    Se construyen aquí para poder exportarlas sin resolverlas (heurística,
    etapa 1). Cada llamada devuelve copias nuevas.
    """
    out = {}

    out["caso1_base"] = base_instance()

    for close, tag in ((0.3, "a"), (0.6, "b")):
        inst = base_instance()
        inst["services"]["s1"]["l"] = close
        inst["services"]["s1"]["e"] = 0.0
        out[f"caso2{tag}_cierre_{close}"] = inst

    inst = base_instance()
    for v in inst["vehicles"].values():
        v["cap"]["frio"] = 0
    out["caso3_sin_frio"] = inst

    inst = base_instance()
    inst["coords"]["C4"] = (-25, -12)
    inst["shipments"] = {"e1": ("G", "C1", {"seco": 4}), "e4": ("G", "C4", {"seco": 5})}
    inst["services"] = {}
    inst["vehicles"] = {"G1": {"base": "G", "cap": {"seco": 5, "frio": 0}, "F": 100.0, "km": 0.5}}
    out["caso4a_dos_viajes"] = deepcopy(inst)
    inst["max_trips"] = 1
    out["caso4b_un_viaje"] = deepcopy(inst)
    inst["vehicles"]["G1"]["cap"]["seco"] = 10
    out["caso4c_capacidad_10"] = inst

    inst = base_instance()
    inst["shipments"] = {"e1": ("G", "C1", {"seco": 8})}
    inst["services"] = {}
    inst["max_trips"] = 1
    inst["vehicles"] = {
        "G1": {"base": "G", "cap": {"seco": 5, "frio": 0}, "F": 100.0, "km": 0.5},
        "G2": {"base": "G", "cap": {"seco": 5, "frio": 0}, "F": 100.0, "km": 0.5},
    }
    out["caso5a_B2"] = deepcopy(inst)
    inst["B"] = 1
    out["caso5b_B1_un_viaje"] = deepcopy(inst)
    inst["max_trips"] = 2
    out["caso5c_B1_dos_viajes"] = inst

    inst = base_instance()
    inst["shipments"] = {"e2": ("G", "C2", {"seco": 6})}
    inst["services"]["s1"].update({"e": 50, "l": 54, "r": 70})  # abre el día 2
    inst["vehicles"]["G1"]["latest"] = 30                        # el camión vuelve antes de la hora 30
    out["caso6a_limite_regreso"] = deepcopy(inst)
    inst["vehicles"]["G1"].pop("latest")
    out["caso6b_sin_limite"] = inst

    inst = base_instance()
    inst["vehicles"]["S1"]["alpha"] = 80  # la flota del puerto solo sale desde el día 3
    out["caso7_almacenaje_destino"] = inst

    inst = base_instance()
    inst["coords"]["P_M"] = (430, 200)
    inst["ports"].append("P_M")
    inst["shipments"] = {"e2": ("G", "C2", {"seco": 6})}
    inst["services"] = {
        "s1": {"a": "P_H", "b": "P_M", "e": 20, "l": 24, "r": 30, "cost": {"seco": 1.0, "frio": 1.0}},
        "s2": {"a": "P_M", "b": "P_S", "e": 100, "l": 104, "r": 120, "cost": {"seco": 1.0, "frio": 1.0}},
    }
    out["caso8_encadenados"] = inst

    inst = base_instance()
    inst["shipments"] = {"e1": ("G", "C1", {"seco": 10})}
    inst["services"] = {}
    inst["driver_cost"] = 2.0
    inst["unload_rate"] = 0.02
    out["caso9_chofer"] = inst
    return out


def main():
    ok = True
    tol = 1e-4
    cs = cases()

    print("CASO 1: base (C1 directo; C2 y C3 por el servicio s1)")
    inst = cs["caso1_base"]
    r = solve(inst)
    show(r)
    esp = (100 + 80 + 0.5 * tour_length(inst, "G", ["C1", "P_H"])
           + 0.5 * tour_length(inst, "P_S", ["C2", "C3"]) + 6 * 2.0 + 3 * 6.0)
    ok &= check("objetivo = costo calculado a mano", abs(r["obj"] - esp) < tol,
                f"(modelo {r['obj']:.4f} vs mano {esp:.4f})")
    s1_trip = [v for (k, _), v in r["routes"].items() if k == "S1"]
    ok &= check("la flota del puerto entrega a C2 y C3 en un mismo viaje",
                len(s1_trip) == 1 and {st[0] for st in s1_trip[0]["stops"]} == {"C2", "C3"})
    ok &= check("sale del puerto de destino con la carga disponible (hora 58)",
                all(v["start"] >= 58 - tol for v in s1_trip))
    g1_port = [st for (k, _), v in r["routes"].items() if k == "G1" for st in v["stops"] if st[0] == "P_H"]
    ok &= check("la descarga en el puerto de origen termina antes del cierre (hora 40)",
                bool(g1_port) and all(st[1] + inst["port_service"] <= 40 + tol for st in g1_port))
    ok &= check("el objetivo es la suma de sus partes", total_ok(r))

    print("\nCASO 2: cierre de carga con descarga")
    for key, close, label in (("caso2a_cierre_0.3", 0.3, "el camión no puede llegar antes del cierre"),
                              ("caso2b_cierre_0.6", 0.6, "llega antes del cierre, pero no termina de descargar")):
        inst = cs[key]
        r = solve(inst)
        esp = 100 + 0.5 * tour_length(inst, "G", ["C1", "C2", "C3"])
        ok &= check(f"cierre en la hora {close}: {label}; todo va directo por carretera",
                    abs(r["obj"] - esp) < tol and abs(r["serv"]) < tol,
                    f"(modelo {r['obj']:.4f} vs mano {esp:.4f})")

    print("\nCASO 3: ningún vehículo tiene capacidad para la clase frío")
    r = solve(cs["caso3_sin_frio"])
    ok &= check("instancia infactible", r["status"] == "Infeasible", f"({r['status']})")

    print("\nCASO 4: varios viajes de un mismo vehículo")
    inst = cs["caso4a_dos_viajes"]
    r = solve(inst)
    show(r)
    esp = 100 + 0.5 * (2 * dist(inst, "G", "C1") + 2 * dist(inst, "G", "C4"))
    ok &= check("dos viajes, costo fijo una sola vez", abs(r["obj"] - esp) < tol
                and len(r["routes"]) == 2, f"(modelo {r['obj']:.4f} vs mano {esp:.4f})")
    r1 = solve(cs["caso4b_un_viaje"])
    ok &= check("con un solo viaje permitido es infactible", r1["status"] == "Infeasible",
                f"({r1['status']})")
    inst = cs["caso4c_capacidad_10"]
    r10 = solve(inst)
    esp10 = 100 + 0.5 * tour_length(inst, "G", ["C1", "C4"])
    ok &= check("con capacidad 10 visita los dos clientes en un mismo viaje",
                abs(r10["obj"] - esp10) < tol and len(r10["routes"]) == 1,
                f"(modelo {r10['obj']:.4f} vs mano {esp10:.4f})")

    print("\nCASO 5: demanda dividida y cota B")
    inst = cs["caso5a_B2"]
    r = solve(inst)
    esp = 200 + 0.5 * 2 * (2 * dist(inst, "G", "C1")) + inst["phi"]
    ok &= check("B = 2: dos vehículos y penalización por división", abs(r["obj"] - esp) < tol,
                f"(modelo {r['obj']:.4f} vs mano {esp:.4f})")
    r1 = solve(cs["caso5b_B1_un_viaje"])
    ok &= check("B = 1 con un viaje por vehículo es infactible", r1["status"] == "Infeasible",
                f"({r1['status']})")
    inst = cs["caso5c_B1_dos_viajes"]
    r2 = solve(inst)
    esp2 = 100 + 0.5 * 2 * (2 * dist(inst, "G", "C1"))
    ok &= check("B = 1 con dos viajes: un vehículo atiende al cliente dos veces sin penalización",
                abs(r2["obj"] - esp2) < tol, f"(modelo {r2['obj']:.4f} vs mano {esp2:.4f})")

    print("\nCASO 6: almacenaje en el puerto de origen")
    r = solve(cs["caso6a_limite_regreso"])
    show(r)
    ok &= check("llega al puerto el día 1 y paga una noche (0,5 x 6 = 3)",
                abs(r["stor_origin"] - 3.0) < tol, f"({r['stor_origin']:.4f})")
    r_free = solve(cs["caso6b_sin_limite"])
    ok &= check("sin el límite de regreso llega el día de apertura y no paga almacenaje",
                abs(r_free["stor_origin"]) < tol and abs((r["obj"] - r_free["obj"]) - 3.0) < tol,
                f"(diferencia {r['obj'] - r_free['obj']:.4f})")

    print("\nCASO 7: almacenaje en el puerto de destino")
    r = solve(cs["caso7_almacenaje_destino"])
    show(r)
    ok &= check("la carga espera una noche en el puerto de destino (0,5 x 9 = 4,5)",
                abs(r["stor_dest"] - 4.5) < tol, f"({r['stor_dest']:.4f})")
    ok &= check("el objetivo es la suma de sus partes", total_ok(r))

    print("\nCASO 8: servicios encadenados y almacenaje intermedio")
    r = solve(cs["caso8_encadenados"])
    show(r)
    # disponible en P_M el día 1 (hora 31); s2 abre el día 4: tres noches
    esp_serv = 6 * (1.0 + 1.0 + 0.5 * 3)
    ok &= check("tarifas más tres noches en el puerto intermedio", abs(r["serv"] - esp_serv) < tol,
                f"(modelo {r['serv']:.4f} vs mano {esp_serv:.4f})")

    print("\nCASO 9: costo del chofer y descarga proporcional")
    inst = cs["caso9_chofer"]
    r = solve(inst)
    show(r)
    hours = 2 * travel(inst, "G", "C1") + 0.02 * 10
    esp = 100 + 0.5 * 2 * dist(inst, "G", "C1") + 2.0 * hours
    ok &= check("horas del viaje = ida + descarga proporcional + vuelta",
                abs(sum(r["trip_hours"].values()) - hours) < tol,
                f"(modelo {sum(r['trip_hours'].values()):.4f} vs mano {hours:.4f})")
    ok &= check("objetivo = costo calculado a mano", abs(r["obj"] - esp) < tol,
                f"(modelo {r['obj']:.4f} vs mano {esp:.4f})")

    print("\nRESULTADO GLOBAL:", "TODO OK" if ok else "HAY FALLOS")


if __name__ == "__main__":
    main()
