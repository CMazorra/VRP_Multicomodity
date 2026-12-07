"""Verificador de soluciones, independiente de la heurística y del modelo exacto.

Recibe una instancia y una solución y devuelve si la solución es válida, la
lista de violaciones y el costo desglosado. Solo usa de la heurística la
lectura de datos (instancia.py) y el formato de la solución (solucion.py); no
usa sus cachés ni su evaluación de viajes.

Horarios. Cada viaje fija su hora de salida. La llegada a cada parada es la
más temprana desde la parada anterior, salvo que la parada fije una llegada
posterior (esperar antes de llegar, como permite la variable A del modelo).
El regreso es el más temprano tras la última parada.

Noches de almacenaje (convención de medianoche del modelo: un instante justo a
medianoche se asigna al día más barato):
- origen: λ_p · u · max(0, ζ_s − g), con g el día de llegada al puerto;
- destino: λ_p · u · max(0, g − ζ_lib_s), con g el día de salida del viaje.

Uso:
    python -m heuristica.verificador instancia.json solucion.json
"""
from __future__ import annotations

import math
import sys
from dataclasses import asdict, dataclass, field

from .instancia import DIA, PRIMERO, ULTIMO, Instancia
from .solucion import Solucion

TOL = 1e-6


@dataclass
class Violacion:
    tipo: str
    detalle: str

    def __str__(self) -> str:
        return f"[{self.tipo}] {self.detalle}"


@dataclass
class Costo:
    fijo: float = 0.0
    km: float = 0.0
    chofer: float = 0.0
    servicios: float = 0.0           # tarifas y almacenaje intermedio (κ)
    almacenaje_origen: float = 0.0
    almacenaje_destino: float = 0.0
    division: float = 0.0

    @property
    def total(self) -> float:
        return (self.fijo + self.km + self.chofer + self.servicios
                + self.almacenaje_origen + self.almacenaje_destino + self.division)

    def to_dict(self) -> dict:
        return {**asdict(self), "total": self.total}


@dataclass
class Horario:
    salida: float
    llegadas: list
    regreso: float


@dataclass
class Resultado:
    violaciones: list = field(default_factory=list)
    costo: Costo = field(default_factory=Costo)
    horarios: dict = field(default_factory=dict)  # (vehículo, viaje) -> Horario

    @property
    def valida(self) -> bool:
        return not self.violaciones

    def tipos(self) -> set:
        return {v.tipo for v in self.violaciones}

    def resumen(self) -> str:
        c = self.costo
        lineas = [
            "VÁLIDA" if self.valida else f"NO VÁLIDA ({len(self.violaciones)} violaciones)",
            f"costo total {c.total:.4f}: fijo {c.fijo:.4f}, km {c.km:.4f}, chofer {c.chofer:.4f}, "
            f"servicios {c.servicios:.4f}, almacenaje origen {c.almacenaje_origen:.4f}, "
            f"destino {c.almacenaje_destino:.4f}, división {c.division:.4f}",
        ]
        lineas += [f"  {v}" for v in self.violaciones]
        return "\n".join(lineas)


def dia_llegada_origen(inst: Instancia, A: float, tol: float = TOL) -> int:
    """Día de llegada al puerto de origen; a medianoche, el día siguiente (más barato)."""
    g = math.floor((A + tol) / DIA)
    return min(max(g, 0), len(inst.dias) - 1)


def dia_salida_destino(inst: Instancia, S: float, tol: float = TOL) -> int:
    """Día de salida del puerto de destino; a medianoche, el día anterior (más barato)."""
    g = math.ceil((S - tol) / DIA) - 1
    return min(max(g, 0), len(inst.dias) - 1)


def verificar(inst: Instancia, sol: Solucion, tol: float = TOL) -> Resultado:
    res = Resultado()
    costo = res.costo

    def falla(tipo, detalle):
        res.violaciones.append(Violacion(tipo, detalle))

    if sol.pendientes:
        falla("pendientes", f"quedan partes sin colocar: {sol.pendientes}")

    # ---------------------------------------------------- cobertura y planes
    for m in sol.reparto:
        if m not in inst.demandas:
            falla("cobertura", f"la demanda {m} no existe")
    for m, dm in inst.demandas.items():
        planes = sol.reparto.get(m, {})
        for cadena, cant in planes.items():
            pl = inst.plan_de.get((m, tuple(cadena)))
            if pl is None:
                falla("plan", f"{m}: el plan {list(cadena)} no es un plan válido")
                continue
            for p, q in cant.items():
                if q < -tol:
                    falla("cobertura", f"{m}: cantidad negativa de {p} en el plan {pl.clave}")
                elif p not in dm.cantidad and q > tol:
                    falla("cobertura", f"{m}: el plan {pl.clave} lleva {p}, que la demanda no tiene")
                elif p in dm.cantidad:
                    costo.servicios += pl.kappa[p] * q
        for p, d in dm.cantidad.items():
            tot = sum(c.get(p, 0.0) for c in planes.values())
            if abs(tot - d) > tol:
                falla("cobertura", f"{m}: los planes reparten {tot:g} de {p} y la demanda es {d:g}")

    # ------------------------------------------------- viajes, piezas y carga
    llevado = {}            # tramo -> clase -> cantidad
    clientes = set(inst.clientes)
    puertos = set(inst.puertos)
    por_cliente = {c: set() for c in clientes}
    H = inst.horizonte

    for k, lista in sol.viajes.items():
        veh = inst.vehiculos.get(k)
        if veh is None:
            falla("vehiculo", f"el vehículo {k} no existe")
            continue
        usados = [v for v in lista if v.paradas]
        if not usados:
            continue
        costo.fijo += veh.fijo
        if len(usados) > inst.max_viajes:
            falla("viajes", f"{k} hace {len(usados)} viajes y el máximo es {inst.max_viajes}")
        visitables = {t.destino for t in inst.tramos.values() if t.base == veh.base}
        fin_anterior = veh.disponible

        for n, v in enumerate(usados, start=1):
            nombre = f"{k} viaje {n}"
            locs = [st.ubicacion for st in v.paradas]
            if len(set(locs)) < len(locs):
                falla("repetida", f"{nombre} visita dos veces la misma ubicación: {locs}")
            ruta = [veh.base, *locs, veh.base]
            costo.km += veh.km * sum(inst.dist(a, b) for a, b in zip(ruta, ruta[1:]))

            carga = {}
            for st in v.paradas:
                if st.ubicacion not in visitables:
                    falla("ubicacion", f"{nombre}: la flota de {veh.base} no atiende {st.ubicacion}")
                if st.ubicacion in clientes:
                    por_cliente[st.ubicacion].add(k)
                for pz in st.piezas:
                    tr = inst.tramos.get(pz.tramo)
                    if tr is None:
                        falla("tramo", f"{nombre}: el tramo {pz.tramo} no existe")
                        continue
                    if tr.base != veh.base:
                        falla("flota", f"{nombre}: el tramo {tr.id} es de la flota de {tr.base}")
                    if tr.destino != st.ubicacion:
                        falla("ubicacion", f"{nombre}: el tramo {tr.id} se entrega en {tr.destino}, "
                                           f"no en {st.ubicacion}")
                    acc = llevado.setdefault(tr.id, {})
                    for p, q in pz.cantidad.items():
                        if q < -tol:
                            falla("tramo", f"{nombre}: cantidad negativa de {p} en {tr.id}")
                        elif p not in inst.demandas[tr.demanda].cantidad and q > tol:
                            falla("tramo", f"{nombre}: {tr.id} lleva {p}, que la demanda no tiene")
                        carga[p] = carga.get(p, 0.0) + q
                        acc[p] = acc.get(p, 0.0) + q
            for p, q in carga.items():
                if q > veh.cap(p) + tol:
                    falla("capacidad", f"{nombre} lleva {q:g} de {p} y su capacidad es {veh.cap(p):g}")

            # --------------------------------------------------- horarios
            if v.salida is None:
                falla("salida", f"{nombre} no tiene hora de salida")
                fin_anterior = math.inf
                continue
            S = float(v.salida)
            if S < fin_anterior - tol:
                if n == 1:
                    falla("disponibilidad", f"{nombre} sale a las {S:g} y el vehículo está "
                                            f"disponible desde las {veh.disponible:g}")
                elif fin_anterior < math.inf:
                    falla("solape", f"{nombre} sale a las {S:g}, antes de que vuelva el viaje "
                                    f"anterior ({fin_anterior:g})")
            if S < -tol:
                falla("horizonte", f"{nombre} sale antes del inicio del horizonte ({S:g})")
            for st in v.paradas:
                for pz in st.piezas:
                    tr = inst.tramos.get(pz.tramo)
                    if tr is not None and tr.tipo == ULTIMO:
                        lib = inst.servicios[tr.servicio].liberacion
                        if S < lib - tol:
                            falla("liberacion", f"{nombre} sale a las {S:g} con {tr.id}, "
                                                f"disponible desde las {lib:g}")
            dia_salida = dia_salida_destino(inst, S, tol)

            pos, t, llegadas = veh.base, S, []
            for st in v.paradas:
                temprana = t + inst.tiempo(pos, st.ubicacion)
                A = temprana if st.llegada is None else float(st.llegada)
                if A < temprana - tol:
                    falla("llegada", f"{nombre} llega a {st.ubicacion} a las {A:g}, antes de lo "
                                     f"posible ({temprana:g})")
                llegadas.append(A)
                if st.ubicacion in puertos:
                    servicio = inst.sigma_puerto
                else:
                    servicio = inst.beta * sum(q for pz in st.piezas for q in pz.cantidad.values())
                dia_llegada = dia_llegada_origen(inst, A, tol)
                for pz in st.piezas:
                    tr = inst.tramos.get(pz.tramo)
                    if tr is None:
                        continue
                    sv = inst.servicios[tr.servicio] if tr.servicio else None
                    if tr.tipo == PRIMERO:
                        if A + servicio > sv.cierre + tol:
                            falla("cierre", f"{nombre} termina de descargar {tr.id} en "
                                            f"{st.ubicacion} a las {A + servicio:g}; "
                                            f"el cierre es a las {sv.cierre:g}")
                        noches = max(0, sv.dia_apertura - dia_llegada)
                        costo.almacenaje_origen += noches * sum(
                            inst.almacenaje[p] * q for p, q in pz.cantidad.items())
                    elif tr.tipo == ULTIMO:
                        noches = max(0, dia_salida - sv.dia_liberacion)
                        costo.almacenaje_destino += noches * sum(
                            inst.almacenaje[p] * q for p, q in pz.cantidad.items())
                t, pos = A + servicio, st.ubicacion
            R = t + inst.tiempo(pos, veh.base)
            if R > veh.limite + tol:
                falla("limite", f"{nombre} vuelve a las {R:g} y su límite es {veh.limite:g}")
            if R > H + tol:
                falla("horizonte", f"{nombre} vuelve a las {R:g}, después del horizonte ({H:g})")
            costo.chofer += veh.hora * (R - S)
            res.horarios[k, n - 1] = Horario(S, llegadas, R)
            fin_anterior = R

    # ------------------------------------------- cada tramo lleva su plan
    for tid, tr in inst.tramos.items():
        q_plan = sol.reparto.get(tr.demanda, {}).get(tr.plan, {})
        for p in inst.demandas[tr.demanda].cantidad:
            a, b = llevado.get(tid, {}).get(p, 0.0), q_plan.get(p, 0.0)
            if abs(a - b) > tol:
                falla("tramo", f"el tramo {tid} lleva {a:g} de {p} y su plan reparte {b:g}")

    # ------------------------------------------------------- división y B
    for c, ks in por_cliente.items():
        if len(ks) > inst.B:
            falla("cota_B", f"{c} recibe de {len(ks)} vehículos ({sorted(ks)}) y B = {inst.B}")
        costo.division += inst.phi * max(0, len(ks) - 1)
    return res


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    inst = Instancia.desde_json(argv[0])
    res = verificar(inst, Solucion.cargar(argv[1]))
    print(res.resumen())
    return 0 if res.valida else 1


if __name__ == "__main__":
    sys.exit(main())
