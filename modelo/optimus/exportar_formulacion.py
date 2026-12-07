"""Exporta a Markdown la formulación generada por OptiMUS a partir de su estado.

Uso:
    python exportar_formulacion.py ejecucion_parcial
"""
import io
import json
import os
import sys

run_dir = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
candidates = ["state_5_objective_modeled.json", "state_4_constraints_modeled.json"]
name = next(c for c in candidates if os.path.exists(os.path.join(run_dir, c)))
state = json.load(io.open(os.path.join(run_dir, name), encoding="utf-8"))

out = ["# Formulación generada por OptiMUS-0.3", "",
       f"Fuente: `{name}`. Texto reproducido tal como lo generó la herramienta, sin correcciones.", "",
       "## Objetivo", "", state["objective"]["description"], ""]
if state["objective"].get("formulation"):
    out += ["```latex", str(state["objective"]["formulation"]), "```", ""]
else:
    out += ["Formulación del objetivo: pendiente (etapa 5 sin terminar).", ""]

out += ["## Variables", "", "| Variable | Dimensiones | Tipo | Definición |", "|---|---|---|---|"]
for v, d in state["variables"].items():
    out.append(f"| `{v}` | {', '.join(str(x) for x in d['shape']) or 'escalar'} | {d['type']} | {d['definition']} |")
out += ["", "## Restricciones", ""]
n_main = 0
for i, c in enumerate(state["constraints"], 1):
    aux = c["description"] == "auxiliary constraint"
    n_main += 0 if aux else 1
    title = "auxiliar" if aux else c["description"]
    out += [f"**{i}.** {title}", "", "```latex", str(c["formulation"]), "```", ""]
io.open(os.path.join(here, "formulacion_optimus.md"), "w", encoding="utf-8").write("\n".join(out))

text = " ".join(str(c["formulation"]) for c in state["constraints"])
params = json.load(io.open(os.path.join(here, "params.json"), encoding="utf-8"))
unused = [p for p in params if p not in text]
print("restricciones:", len(state["constraints"]), "principales:", n_main, "variables:", len(state["variables"]))
print("parametros que no aparecen en ninguna restriccion:", unused)
