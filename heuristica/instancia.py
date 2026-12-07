"""Lectura de instancias y precálculo de planes, tramos y matrices.

El formato JSON es el mismo diccionario que usa el modelo exacto, con las
tuplas escritas como listas, de modo que una instancia en JSON también puede
resolverse con HiGHS. Claves (las del modelo exacto):

    horizon, coords, depots, ports, products, shipments, services, vehicles,
    max_trips, B, phi, store, handling, port_service, unload_rate, driver_cost

Claves opcionales que el modelo no usa:

    speed      velocidad en km/h para convertir distancias en tiempos (60)
    distances  matriz de distancias {i: {j: km}}; sustituye a las coordenadas
    times      matriz de tiempos {i: {j: h}}; por defecto, distancia / speed
    allowed    {demanda: [servicios]}: restringe los servicios de una demanda

Notación de la formulación (Carlos_Mazorra_Matos_Modelo_v3):
    servicio s = (a, b, t_open, t_close, t_arr, f);   handling = η
    ζ_s = ⌊t_open / 24⌋,   ζ_lib_s = ⌊(t_arr + η) / 24⌋
    κ_πp = Σ f_sp + λ_p Σ max(0, ζ_{s_i+1} − ζ_lib_{s_i})
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

DIA = 24.0
VELOCIDAD = 60.0  # km/h, la misma constante que el modelo exacto

DIRECTO, PRIMERO, ULTIMO = "directo", "primero", "ultimo"


@dataclass(frozen=True)
class Servicio:
    id: str
    origen: str          # a_s
    destino: str         # b_s
    apertura: float      # t_open
    cierre: float        # t_close
    llegada: float       # t_arr
    tarifa: dict         # f_sp por clase
    liberacion: float    # t_arr + η: la carga está disponible en el destino

    @property
    def dia_apertura(self) -> int:
        """ζ_s: día de apertura de carga."""
        return math.floor(self.apertura / DIA)

    @property
    def dia_liberacion(self) -> int:
        """ζ_lib_s: día en que la carga queda disponible en el destino."""
        return math.floor(self.liberacion / DIA)


@dataclass(frozen=True)
class Vehiculo:
    id: str
    base: str
    capacidad: dict      # Q_kp por clase (0 si no tiene compartimento)
    fijo: float          # F_k
    km: float            # γ_k
    hora: float          # ω_k
    disponible: float    # α_k
    limite: float        # ρ_k

    def cap(self, clase: str) -> float:
        return self.capacidad.get(clase, 0.0)


@dataclass(frozen=True)
class Demanda:
    id: str
    deposito: str        # o_m
    cliente: str         # δ_m
    cantidad: dict       # d_mp, solo clases con cantidad positiva

    @property
    def clases(self) -> tuple:
        return tuple(self.cantidad)

    @property
    def total(self) -> float:
        return sum(self.cantidad.values())


@dataclass(frozen=True)
class Tramo:
    """Traslado por carretera de parte de una demanda (definición 4)."""
    id: str              # mismo identificador que build_legs del modelo exacto
    demanda: str
    plan: tuple          # cadena de servicios; () es el plan directo
    tipo: str            # DIRECTO, PRIMERO o ULTIMO
    base: str            # b(τ): base de la flota que lo hace
    destino: str         # loc(τ)
    servicio: str | None  # s(τ)


@dataclass(frozen=True)
class Plan:
    """Plan de una demanda (definición 3) con sus datos derivados."""
    demanda: str
    cadena: tuple                     # (s1, ..., sn); () es directo
    kappa: dict                       # κ_πp por clase de la demanda
    tramos: tuple                     # (directo,) o (primero, último)
    cierre: float | None = None       # t_close del primer servicio
    liberacion: float | None = None   # t_arr + η del último servicio

    @property
    def directo(self) -> bool:
        return not self.cadena

    @property
    def clave(self) -> str:
        return "D" if self.directo else "-".join(self.cadena)


@dataclass
class Instancia:
    nombre: str
    horizonte: float
    clases: tuple
    depositos: tuple
    puertos: tuple
    ubicaciones: tuple
    servicios: dict
    vehiculos: dict
    demandas: dict
    max_viajes: int
    B: int
    phi: float
    almacenaje: dict       # λ_p
    eta: float             # η
    sigma_puerto: float    # σ̄
    beta: float            # β
    datos: dict = field(repr=False)  # diccionario original (formato del modelo exacto)

    # precálculo
    idx: dict = field(init=False, repr=False)
    D: list = field(init=False, repr=False)       # distancias por índice
    T: list = field(init=False, repr=False)       # tiempos por índice
    puertos_flota: frozenset = field(init=False)  # L^F
    clientes: tuple = field(init=False)           # H
    flota: dict = field(init=False, repr=False)   # base -> [vehículos]
    planes: dict = field(init=False, repr=False)  # demanda -> [Plan]
    tramos: dict = field(init=False, repr=False)  # id -> Tramo
    plan_de: dict = field(init=False, repr=False)  # (demanda, cadena) -> Plan

    # ----------------------------------------------------------------- carga
    @classmethod
    def desde_dict(cls, d: dict, nombre: str = "") -> "Instancia":
        clases = tuple(d["products"])
        hora_defecto = float(d.get("driver_cost", 0.0))
        H = float(d["horizon"])
        servicios = {
            s: Servicio(s, sv["a"], sv["b"], float(sv["e"]), float(sv["l"]), float(sv["r"]),
                        {p: float(sv["cost"].get(p, 0.0)) for p in clases},
                        float(sv["r"]) + float(d["handling"]))
            for s, sv in d["services"].items()
        }
        vehiculos = {
            k: Vehiculo(k, v["base"], {p: float(v["cap"].get(p, 0.0)) for p in clases},
                        float(v["F"]), float(v["km"]), float(v.get("hour", hora_defecto)),
                        float(v.get("alpha", 0.0)), float(v.get("latest", H)))
            for k, v in d["vehicles"].items()
        }
        demandas = {}
        for m, (origen, cliente, cant) in d["shipments"].items():
            demandas[m] = Demanda(m, origen, cliente,
                                  {p: float(cant[p]) for p in clases if cant.get(p, 0) > 0})
        ubic = tuple(d["coords"]) if "coords" in d else tuple(d["distances"])
        inst = cls(
            nombre=nombre, horizonte=H, clases=clases,
            depositos=tuple(d["depots"]), puertos=tuple(d["ports"]), ubicaciones=ubic,
            servicios=servicios, vehiculos=vehiculos, demandas=demandas,
            max_viajes=int(d["max_trips"]), B=int(d["B"]), phi=float(d["phi"]),
            almacenaje={p: float(d["store"].get(p, 0.0)) for p in clases},
            eta=float(d["handling"]), sigma_puerto=float(d["port_service"]),
            beta=float(d["unload_rate"]), datos=d,
        )
        inst._validar(d)
        inst._precalcular(d)
        return inst

    @classmethod
    def desde_json(cls, ruta) -> "Instancia":
        ruta = Path(ruta)
        with open(ruta, encoding="utf-8") as f:
            return cls.desde_dict(json.load(f), nombre=ruta.stem)

    # ------------------------------------------------------------ validación
    def _validar(self, d: dict) -> None:
        errores = []
        ubic = set(self.ubicaciones)
        for i in (*self.depositos, *self.puertos):
            if i not in ubic:
                errores.append(f"la ubicación {i} no tiene coordenadas ni distancias")
        if set(self.depositos) & set(self.puertos):
            errores.append("una ubicación no puede ser depósito y puerto a la vez")
        for s in self.servicios.values():
            if s.origen not in self.puertos or s.destino not in self.puertos:
                errores.append(f"el servicio {s.id} une ubicaciones que no son puertos")
            if s.origen == s.destino:
                errores.append(f"el servicio {s.id} tiene el mismo origen y destino")
            if not s.apertura <= s.cierre < s.llegada:
                errores.append(f"el servicio {s.id} no cumple apertura <= cierre < llegada")
            if any(f < 0 for f in s.tarifa.values()):
                errores.append(f"el servicio {s.id} tiene tarifas negativas")
        for v in self.vehiculos.values():
            if v.base not in self.depositos and v.base not in self.puertos:
                errores.append(f"el vehículo {v.id} tiene una base que no es depósito ni puerto")
            if any(q < 0 for q in v.capacidad.values()):
                errores.append(f"el vehículo {v.id} tiene capacidades negativas")
            if v.disponible > v.limite:
                errores.append(f"el vehículo {v.id} está disponible después de su límite de regreso")
        for m, (_, _, cant) in d["shipments"].items():
            dm = self.demandas[m]
            if dm.deposito not in self.depositos:
                errores.append(f"la demanda {m} no sale de un depósito")
            if dm.cliente not in ubic:
                errores.append(f"el cliente de la demanda {m} no tiene ubicación")
            if dm.cliente in self.depositos or dm.cliente in self.puertos:
                errores.append(f"el cliente de la demanda {m} es un depósito o un puerto")
            if set(cant) - set(self.clases):
                errores.append(f"la demanda {m} usa clases desconocidas: {set(cant) - set(self.clases)}")
            if any(q < 0 for q in cant.values()):
                errores.append(f"la demanda {m} tiene cantidades negativas")
            if not dm.cantidad:
                errores.append(f"la demanda {m} no tiene cantidad")
        if errores:
            raise ValueError("instancia no válida:\n  " + "\n  ".join(errores))

    # ------------------------------------------------------------ precálculo
    def _precalcular(self, d: dict) -> None:
        self.idx = {u: i for i, u in enumerate(self.ubicaciones)}
        n = len(self.ubicaciones)
        vel = float(d.get("speed", VELOCIDAD))
        if "distances" in d:
            M = d["distances"]
            self.D = [[0.0 if a == b else float(M[a][b]) for b in self.ubicaciones]
                      for a in self.ubicaciones]
        else:
            xy = [d["coords"][u] for u in self.ubicaciones]
            self.D = [[math.hypot(xy[i][0] - xy[j][0], xy[i][1] - xy[j][1]) for j in range(n)]
                      for i in range(n)]
        if "times" in d:
            M = d["times"]
            self.T = [[0.0 if a == b else float(M[a][b]) for b in self.ubicaciones]
                      for a in self.ubicaciones]
        else:
            self.T = [[self.D[i][j] / vel for j in range(n)] for i in range(n)]

        self.puertos_flota = frozenset(v.base for v in self.vehiculos.values()
                                       if v.base in self.puertos)
        self.clientes = tuple(sorted({dm.cliente for dm in self.demandas.values()}))
        self.flota = {}
        for v in self.vehiculos.values():
            self.flota.setdefault(v.base, []).append(v.id)

        cadenas = self._cadenas()
        permitidos = d.get("allowed")
        self.planes, self.tramos, self.plan_de = {}, {}, {}
        for m, dm in self.demandas.items():
            lista = [self._plan(dm, ())]
            for c in cadenas:
                if permitidos is None or m not in permitidos or set(c) <= set(permitidos[m]):
                    lista.append(self._plan(dm, c))
            self.planes[m] = lista
            for pl in lista:
                self.plan_de[m, pl.cadena] = pl
                for t in pl.tramos:
                    self.tramos[t.id] = t

    def _cadenas(self) -> list:
        """Secuencias de servicios compatibles que terminan en un puerto con flota.

        Mismo recorrido en profundidad que build_plans del modelo exacto.
        """
        S = self.servicios
        cadenas = []

        def extender(cadena):
            cadenas.append(tuple(cadena))
            ult = S[cadena[-1]]
            for s, sv in S.items():
                if s not in cadena and sv.origen == ult.destino and ult.liberacion <= sv.cierre:
                    extender(cadena + [s])

        for s in S:
            extender([s])
        return [c for c in cadenas if S[c[-1]].destino in self.puertos_flota]

    def costo_unitario(self, cadena: tuple, clase: str) -> float:
        """κ_πp: tarifas más almacenaje en los puertos intermedios."""
        S = self.servicios
        costo = sum(S[s].tarifa[clase] for s in cadena)
        for prev, sig in zip(cadena, cadena[1:]):
            noches = max(0, S[sig].dia_apertura - S[prev].dia_liberacion)
            costo += self.almacenaje[clase] * noches
        return costo

    def _plan(self, dm: Demanda, cadena: tuple) -> Plan:
        kappa = {p: self.costo_unitario(cadena, p) for p in dm.clases}
        if not cadena:
            t = Tramo(f"{dm.id}:D", dm.id, (), DIRECTO, dm.deposito, dm.cliente, None)
            return Plan(dm.id, (), kappa, (t,))
        S = self.servicios
        s1, sn = S[cadena[0]], S[cadena[-1]]
        clave = "-".join(cadena)
        t1 = Tramo(f"{dm.id}:{clave}:1", dm.id, cadena, PRIMERO, dm.deposito, s1.origen, s1.id)
        t2 = Tramo(f"{dm.id}:{clave}:2", dm.id, cadena, ULTIMO, sn.destino, dm.cliente, sn.id)
        return Plan(dm.id, cadena, kappa, (t1, t2), cierre=s1.cierre, liberacion=sn.liberacion)

    # ----------------------------------------------------------------- consultas
    def dist(self, a: str, b: str) -> float:
        return self.D[self.idx[a]][self.idx[b]]

    def tiempo(self, a: str, b: str) -> float:
        return self.T[self.idx[a]][self.idx[b]]

    def es_puerto(self, u: str) -> bool:
        return u in self.puertos

    def plan(self, demanda: str, cadena) -> Plan:
        return self.plan_de[demanda, tuple(cadena)]

    @property
    def dias(self) -> range:
        """Días del horizonte, {0, ..., ⌈t_hor / 24⌉ − 1}."""
        return range(math.ceil(self.horizonte / DIA))

    def resumen(self) -> str:
        n_planes = sum(len(p) for p in self.planes.values())
        return (f"{self.nombre}: {len(self.demandas)} demandas, {len(self.vehiculos)} vehículos, "
                f"{len(self.servicios)} servicios, {n_planes} planes, {len(self.tramos)} tramos")


def guardar_json(datos: dict, ruta) -> None:
    """Guarda una instancia en el formato del modelo exacto (tuplas como listas)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(json_legible(datos) + "\n")


def json_legible(datos) -> str:
    """JSON con sangría, pero con las listas y diccionarios cortos en una línea."""
    def pintar(obj, sangria):
        # un nodo va en una línea si su forma compacta cabe en 100 columnas
        linea = json.dumps(obj, ensure_ascii=False, separators=(", ", ": "))
        if not isinstance(obj, (dict, list)) or len(linea) + sangria <= 100:
            return linea
        pad = " " * (sangria + 2)
        if isinstance(obj, dict):
            items = [f"{pad}{json.dumps(k, ensure_ascii=False)}: {pintar(v, sangria + 2)}"
                     for k, v in obj.items()]
            return "{\n" + ",\n".join(items) + "\n" + " " * sangria + "}"
        items = [pad + pintar(v, sangria + 2) for v in obj]
        return "[\n" + ",\n".join(items) + "\n" + " " * sangria + "]"

    return pintar(datos, 0)


def cargar(ruta) -> Instancia:
    return Instancia.desde_json(ruta)
