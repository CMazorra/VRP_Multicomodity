"""Representación de una solución.

Una solución tiene dos partes que deben cuadrar entre sí:

- reparto: para cada demanda, qué cantidad de cada clase sigue cada plan;
- viajes: para cada vehículo, una lista ordenada de viajes. Cada viaje es una
  lista ordenada de paradas y cada parada guarda sus piezas: qué cantidad de
  cada clase entrega de qué tramo (el tramo identifica demanda, plan y tipo).

Cada viaje guarda en caché su carga por clase y sus kilómetros; la evaluación
de horarios y costos se añade en la etapa 3. Toda modificación de las paradas
debe ir seguida de viaje.invalidar().

Formato JSON:

    {"instancia": "caso1_base",
     "reparto": {"e1": [{"plan": [], "cantidad": {"seco": 4}}], ...},
     "viajes": {"G1": [{"salida": 37.1,
                        "paradas": [{"ubicacion": "C1",
                                     "piezas": [{"tramo": "e1:D", "cantidad": {"seco": 4}}]}]}]},
     "pendientes": []}
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

from .instancia import Instancia, json_legible

EPS = 1e-9


def _limpia(cant: dict) -> dict:
    return {p: float(q) for p, q in cant.items() if q > EPS}


@dataclass
class Pieza:
    tramo: str       # id del tramo (p. ej. "e2:s1:1")
    cantidad: dict   # clase -> cantidad

    def to_dict(self) -> dict:
        return {"tramo": self.tramo, "cantidad": dict(self.cantidad)}


@dataclass
class Parada:
    ubicacion: str
    piezas: list = field(default_factory=list)
    # hora de llegada; None = lo antes posible desde la parada anterior. Fijarla
    # más tarde equivale a esperar antes de llegar (variable A del modelo).
    llegada: float | None = None

    def carga(self) -> dict:
        tot = {}
        for pz in self.piezas:
            for p, q in pz.cantidad.items():
                tot[p] = tot.get(p, 0.0) + q
        return tot

    def unidades(self) -> float:
        return sum(q for pz in self.piezas for q in pz.cantidad.values())

    def to_dict(self) -> dict:
        d = {"ubicacion": self.ubicacion, "piezas": [pz.to_dict() for pz in self.piezas]}
        if self.llegada is not None:
            d["llegada"] = self.llegada
        return d


@dataclass
class Viaje:
    paradas: list = field(default_factory=list)
    salida: float | None = None   # hora de salida de la base; la fija la evaluación
    _carga: dict | None = field(default=None, repr=False, compare=False)
    _km: float | None = field(default=None, repr=False, compare=False)

    def invalidar(self) -> None:
        self._carga = None
        self._km = None

    def carga(self) -> dict:
        """Carga por clase con la que sale de la base."""
        if self._carga is None:
            tot = {}
            for st in self.paradas:
                for p, q in st.carga().items():
                    tot[p] = tot.get(p, 0.0) + q
            self._carga = tot
        return self._carga

    def km(self, inst: Instancia, base: str) -> float:
        """Kilómetros del recorrido base → paradas → base."""
        if self._km is None:
            ruta = [base, *(st.ubicacion for st in self.paradas), base]
            self._km = sum(inst.dist(a, b) for a, b in zip(ruta, ruta[1:])) if self.paradas else 0.0
        return self._km

    def cabe(self, inst: Instancia, vehiculo: str, extra: dict | None = None) -> bool:
        v = inst.vehiculos[vehiculo]
        carga = self.carga()
        extra = extra or {}
        return all(carga.get(p, 0.0) + extra.get(p, 0.0) <= v.cap(p) + EPS
                   for p in set(carga) | set(extra))

    def ubicaciones(self) -> list:
        return [st.ubicacion for st in self.paradas]

    def vacio(self) -> bool:
        return not self.paradas

    def to_dict(self) -> dict:
        return {"salida": self.salida, "paradas": [st.to_dict() for st in self.paradas]}


@dataclass
class Solucion:
    instancia: str = ""
    reparto: dict = field(default_factory=dict)     # demanda -> {cadena: {clase: cantidad}}
    viajes: dict = field(default_factory=dict)      # vehículo -> [Viaje]
    pendientes: list = field(default_factory=list)  # demandas (o partes) sin colocar

    @classmethod
    def vacia(cls, inst: Instancia) -> "Solucion":
        return cls(instancia=inst.nombre, reparto={m: {} for m in inst.demandas},
                   viajes={k: [] for k in inst.vehiculos})

    # ----------------------------------------------------------- consultas
    def viajes_usados(self):
        """Pares (vehículo, número de viaje, viaje) de los viajes no vacíos."""
        for k, lista in self.viajes.items():
            for t, v in enumerate(lista):
                if not v.vacio():
                    yield k, t, v

    def vehiculos_usados(self) -> list:
        return [k for k, lista in self.viajes.items() if any(not v.vacio() for v in lista)]

    def piezas_por_tramo(self) -> dict:
        """tramo -> cantidad por clase sumada en todos los viajes."""
        tot = {}
        for _, _, v in self.viajes_usados():
            for st in v.paradas:
                for pz in st.piezas:
                    acc = tot.setdefault(pz.tramo, {})
                    for p, q in pz.cantidad.items():
                        acc[p] = acc.get(p, 0.0) + q
        return tot

    def vehiculos_por_cliente(self, inst: Instancia) -> dict:
        clientes = set(inst.clientes)
        out = {c: set() for c in clientes}
        for k, _, v in self.viajes_usados():
            for st in v.paradas:
                if st.ubicacion in clientes:
                    out[st.ubicacion].add(k)
        return out

    def copia(self) -> "Solucion":
        return copy.deepcopy(self)

    # -------------------------------------------------------------- JSON
    def to_dict(self) -> dict:
        return {
            "instancia": self.instancia,
            "reparto": {m: [{"plan": list(c), "cantidad": dict(q)} for c, q in planes.items()]
                        for m, planes in self.reparto.items()},
            "viajes": {k: [v.to_dict() for v in lista] for k, lista in self.viajes.items()},
            "pendientes": list(self.pendientes),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Solucion":
        reparto = {m: {tuple(e["plan"]): _limpia(e["cantidad"]) for e in planes}
                   for m, planes in d.get("reparto", {}).items()}
        viajes = {
            k: [Viaje([Parada(st["ubicacion"],
                              [Pieza(pz["tramo"], _limpia(pz["cantidad"])) for pz in st["piezas"]],
                              st.get("llegada"))
                       for st in v["paradas"]], v.get("salida"))
                for v in lista]
            for k, lista in d.get("viajes", {}).items()
        }
        return cls(d.get("instancia", ""), reparto, viajes, list(d.get("pendientes", [])))

    def guardar(self, ruta) -> None:
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(json_legible(self.to_dict()) + "\n")

    @classmethod
    def cargar(cls, ruta) -> "Solucion":
        with open(ruta, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))
