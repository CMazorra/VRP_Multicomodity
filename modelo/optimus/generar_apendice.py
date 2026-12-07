"""Genera un fragmento LaTeX con la formulación completa producida por OptiMUS.

Lee el último estado de la ejecución (objetivo, variables y restricciones) y
escribe un archivo para incluir con \\input en el documento. Cada fórmula se
compila por separado: las que compilan se muestran como matemática y las que
no, como texto literal. El contenido no se corrige: es la salida de la
herramienta.

Requiere en el preámbulo del documento: amsmath, amssymb y listings.

Uso:
    python generar_apendice.py <carpeta_de_estados> <salida.tex>
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

UNICODE = {
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "--", "\u2014": "---",
    "\u2212": "-", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2007": " ",
    "\u2018": "'", "\u2019": "'", "\u201c": "``", "\u201d": "''",
}
UNICODE_MATH = {"\u00d7": r"\times ", "\u2264": r"\le ", "\u2265": r"\ge ", "\u2260": r"\neq ",
                "\u2208": r"\in ", "\u2200": r"\forall ", "\u2211": r"\sum ", "\u21d2": r"\Rightarrow ",
                "\u2227": r"\land ", "\u2228": r"\lor "}


def plain(s):
    for a, b in UNICODE.items():
        s = s.replace(a, b)
    return s


def text(s):
    """Texto en inglés de la herramienta, escapado para LaTeX."""
    s = plain(s)
    out = []
    for ch in s:
        if ch in "&%$#_{}":
            out.append("\\" + ch)
        elif ch == "\\":
            out.append(r"\textbackslash{}")
        elif ch == "^":
            out.append(r"\^{}")
        elif ch == "~":
            out.append(r"\~{}")
        elif ch in UNICODE_MATH:
            out.append("$" + UNICODE_MATH[ch].strip() + "$")
        else:
            out.append(ch)
    return "".join(out)


def math(s):
    s = plain(str(s)).strip()
    for a, b in UNICODE_MATH.items():
        s = s.replace(a, b)
    # quitar delimitadores exteriores
    if s.startswith("$$") and s.endswith("$$"):
        s = s[2:-2]
    elif s.startswith("$") and s.endswith("$"):
        s = s[1:-1]
    s = s.replace(r"\displaystyle", "").strip()
    return s


BREAK_AFTER = (",", ":", r"\;", r"\quad", r"\qquad", "+", r"\le", r"\ge", "=", r"\land", r"\Rightarrow")


def breakable(s):
    """Añade puntos de corte de línea en el nivel exterior de la fórmula.

    Solo cambia dónde puede partirse la línea al imprimir; el contenido de la
    fórmula queda igual."""
    out, depth, i = [], 0, 0
    while i < len(s):
        ch = s[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        matched = None
        if depth == 0:
            for tok in BREAK_AFTER:
                if s.startswith(tok, i) and not (tok[0] == "\\" and s[i + len(tok):i + len(tok) + 1].isalpha()):
                    matched = tok
                    break
        if matched:
            out.append(matched + r"\allowbreak ")
            i += len(matched)
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def render_math(s):
    """Devuelve el código LaTeX de una fórmula: en línea o en bloque."""
    if "$" in s:  # varias fórmulas pegadas: no se puede mostrar como una sola
        return None
    if r"\begin{" in s or "\\\\" in s:
        return "{\\small\\begin{gather*}\n" + s + "\n\\end{gather*}}"
    return "{\\raggedright\\noindent\\hangindent=1.5em $" + breakable(s) + "$\\par}"


def verbatim(s):
    return ("\\begin{lstlisting}[basicstyle=\\ttfamily\\scriptsize,breaklines=true,"
            "columns=fullflexible,frame=none]\n" + plain(str(s)).strip() + "\n\\end{lstlisting}")


PREAMBLE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{amsmath,amssymb,listings}
\begin{document}
"""


def failing_items(items):
    """Compila cada fórmula en un documento de prueba y devuelve las que fallan."""
    work = tempfile.mkdtemp()
    try:
        bad = set()
        while True:
            body, starts = [], {}
            line = PREAMBLE.count("\n") + 1
            for idx, code in items.items():
                if idx in bad or code is None:
                    continue
                starts[idx] = line
                chunk = code + "\n\\clearpage\n"
                body.append(chunk)
                line += chunk.count("\n")
            src = PREAMBLE + "".join(body) + "\\end{document}\n"
            io.open(os.path.join(work, "t.tex"), "w", encoding="utf-8").write(src)
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "t.tex"],
                           cwd=work, capture_output=True)
            log = io.open(os.path.join(work, "t.log"), encoding="latin-1").read()
            m = re.search(r"^! .*?\nl\.(\d+)", log, re.S | re.M)
            if not m:
                return bad
            err_line = int(m.group(1))
            culprit = max((i for i, s in starts.items() if s <= err_line), key=lambda i: starts[i])
            bad.add(culprit)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    run_dir, out = sys.argv[1], sys.argv[2]
    name = next(n for n in ("state_5_objective_modeled.json", "state_4_constraints_modeled.json")
                if os.path.exists(os.path.join(run_dir, n)))
    state = json.load(io.open(os.path.join(run_dir, name), encoding="utf-8"))

    formulas = {}
    if state["objective"].get("formulation"):
        formulas["obj"] = state["objective"]["formulation"]
    for i, c in enumerate(state["constraints"], 1):
        formulas[i] = c["formulation"]
    rendered = {k: render_math(math(v)) for k, v in formulas.items()}
    bad = failing_items(rendered)
    for k in list(rendered):
        if rendered[k] is None or k in bad:
            rendered[k] = verbatim(formulas[k])
    n_verb = sum(1 for k in rendered if rendered[k].startswith("\\begin{lstlisting}"))

    lines = [
        "% Generado por modelo/optimus/generar_apendice.py a partir de " + name + ".",
        "% No editar a mano: es la salida de OptiMUS, sin correcciones.",
        "\\paragraph{Objetivo.} " + text(state["objective"]["description"]),
        "",
        rendered.get("obj", "\\emph{(sin formulación del objetivo)}"),
        "",
        "\\paragraph{Variables.}",
        "\\begin{itemize}[leftmargin=1.5em,itemsep=0.1em]",
    ]
    for v, d in state["variables"].items():
        shape = ", ".join(str(x) for x in d["shape"]) or "escalar"
        lines.append(f"  \\item \\texttt{{{text(v)}}} [{text(shape)}], {text(d['type'])}: {text(d['definition'])}")
    lines += ["\\end{itemize}", "", "\\paragraph{Restricciones.}", ""]
    for i, c in enumerate(state["constraints"], 1):
        aux = c["description"] == "auxiliary constraint"
        title = "\\emph{auxiliary constraint}" if aux else text(c["description"])
        lines += [f"\\noindent\\textbf{{({i})}} {title}", "", rendered[i], "\\medskip", ""]
    io.open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"{out}: {len(state['constraints'])} restricciones, {len(state['variables'])} variables, "
          f"{n_verb} fórmulas en texto literal por no compilar")


if __name__ == "__main__":
    main()
