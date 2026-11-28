#!/usr/bin/env python3
"""Mede acoplamento (Ca, Ce, I, A, D) dos componentes de app/helpdesk/ segundo a régua do desafio.

Uso:
    python3 metrics/coupling.py <caminho/para/app/helpdesk> <nome>

Grava metrics/results/<nome>.csv (cabeçalho exato component,ca,ce,i,a,d) e
metrics/results/<nome>.svg (gráfico A × I com a Main Sequence). Só usa a biblioteca
padrão (Python >= 3.9), para medir qualquer checkout sem instalar nada.

Régua (fixa):
- componente: cada módulo .py de app/helpdesk/ (inclusive subpastas), exceto __init__.py,
  identificado pelo caminho com pontos relativo à pasta (ex.: adapters.gateway);
- dependência: import relativo ou absoluto que resolve para OUTRO componente
  (ex.: `from ..ports import Gateway`, `from helpdesk import config`, `from . import llm`);
  bibliotecas externas e da biblioteca padrão não contam; cada par conta uma vez;
- Ca: quantos componentes importam este; Ce: quantos este importa;
- I = Ce / (Ce + Ca), ou 0 quando ambos são 0;
- A = classes abstratas (herdam diretamente de typing.Protocol ou abc.ABC) / total de
  classes do módulo, ou 0 sem classes;
- D = |A + I - 1|; tudo arredondado para 2 casas.
"""

import ast
import csv
import sys
from pathlib import Path

ABSTRACT_BASES = {"Protocol", "typing.Protocol", "typing_extensions.Protocol", "ABC", "abc.ABC"}


def discover(root: Path) -> dict[str, Path]:
    """Mapeia nome com pontos -> arquivo, para cada módulo .py (exceto __init__.py)."""
    components = {}
    for path in sorted(root.rglob("*.py")):
        if path.name == "__init__.py" or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).with_suffix("")
        components[".".join(rel.parts)] = path
    return components


def package_of(name: str) -> list[str]:
    """Partes do pacote que contém o componente (relativo à raiz medida)."""
    return name.split(".")[:-1]


def resolve(candidates: list[str], components: dict[str, Path]) -> set[str]:
    return {c for c in candidates if c in components}


def dependencies(name: str, tree: ast.AST, components: dict[str, Path], root_pkg: str) -> set[str]:
    deps: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] != root_pkg:
                    continue
                # `import helpdesk.a.b` -> tenta o mais longo que for componente
                for end in range(len(parts), 1, -1):
                    target = ".".join(parts[1:end])
                    if target in components:
                        deps.add(target)
                        break
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relativo
                base = package_of(name)
                up = node.level - 1
                if up > len(base):
                    continue
                base = base[: len(base) - up] if up else base
            else:  # absoluto: só conta o que está dentro do pacote medido
                if not node.module:
                    continue
                parts = node.module.split(".")
                if parts[0] != root_pkg:
                    continue
                base, node_module = [], ".".join(parts[1:]) or None
                node = ast.ImportFrom(module=node_module, names=node.names, level=0)
            module_parts = base + (node.module.split(".") if node.module else [])
            module = ".".join(module_parts)
            if module in components:
                # `from .schemas import X` -> o próprio módulo
                deps.add(module)
            else:
                # `from . import llm` / `from .adapters import gateway` -> submódulos
                for alias in node.names:
                    target = ".".join(module_parts + [alias.name])
                    deps |= resolve([target], components)
    deps.discard(name)
    return deps


def base_name(expr: ast.expr) -> str:
    if isinstance(expr, ast.Subscript):  # Protocol[T]
        expr = expr.value
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return f"{base_name(expr.value)}.{expr.attr}"
    return ""


def abstractness(tree: ast.AST) -> float:
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    if not classes:
        return 0.0
    abstract = [c for c in classes if any(base_name(b) in ABSTRACT_BASES for b in c.bases)]
    return len(abstract) / len(classes)


def measure(root: Path) -> list[dict]:
    components = discover(root)
    root_pkg = root.name
    trees = {n: ast.parse(p.read_text(encoding="utf-8"), filename=str(p)) for n, p in components.items()}
    efferent = {n: dependencies(n, t, components, root_pkg) for n, t in trees.items()}
    afferent = {n: {m for m, deps in efferent.items() if n in deps} for n in components}
    rows = []
    for n in sorted(components):
        ca, ce = len(afferent[n]), len(efferent[n])
        i = ce / (ce + ca) if (ce + ca) else 0.0
        a = abstractness(trees[n])
        d = abs(a + i - 1)
        rows.append({"component": n, "ca": ca, "ce": ce,
                     "i": round(i, 2), "a": round(a, 2), "d": round(d, 2)})
    return rows


def fmt(value) -> str:
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["component", "ca", "ce", "i", "a", "d"])
        for r in rows:
            writer.writerow([r["component"], r["ca"], r["ce"], fmt(r["i"]), fmt(r["a"]), fmt(r["d"])])


def in_pain_zone(r: dict) -> bool:
    return r["a"] < 0.5 and r["i"] < 0.5 and r["d"] >= 0.5


def write_svg(rows: list[dict], path: Path, title: str) -> None:
    size, pad = 560, 70
    plot = size - 2 * pad

    def x(i):  # instabilidade no eixo X
        return pad + i * plot

    def y(a):  # abstração no eixo Y
        return size - pad - a * plot

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size + 260}" height="{size}" '
           f'font-family="Helvetica, Arial, sans-serif" font-size="12">',
           f'<rect width="100%" height="100%" fill="white"/>',
           f'<text x="{pad}" y="30" font-size="16" font-weight="bold">A × I: {title}</text>',
           # zonas
           f'<polygon points="{x(0)},{y(0)} {x(0.5)},{y(0)} {x(0)},{y(0.5)}" fill="#f8d7da"/>',
           f'<text x="{x(0.02)}" y="{y(0.04)}" fill="#a33">zona de dor</text>',
           f'<polygon points="{x(1)},{y(1)} {x(0.5)},{y(1)} {x(1)},{y(0.5)}" fill="#fff3cd"/>',
           f'<text x="{x(0.78)}" y="{y(0.95)}" fill="#8a6d00">zona de inutilidade</text>',
           f'<rect x="{pad}" y="{pad}" width="{plot}" height="{plot}" fill="none" stroke="#333"/>',
           # main sequence A + I = 1
           f'<line x1="{x(0)}" y1="{y(1)}" x2="{x(1)}" y2="{y(0)}" stroke="#2a7" stroke-width="2" '
           f'stroke-dasharray="6,4"/>',
           f'<text x="{x(0.55)}" y="{y(0.5) - 8}" fill="#2a7">Main Sequence (A + I = 1)</text>']
    for t in (0, 0.25, 0.5, 0.75, 1):
        out.append(f'<text x="{x(t)}" y="{size - pad + 18}" text-anchor="middle">{t}</text>')
        out.append(f'<text x="{pad - 8}" y="{y(t) + 4}" text-anchor="end">{t}</text>')
    out.append(f'<text x="{x(0.5)}" y="{size - pad + 40}" text-anchor="middle">Instabilidade (I)</text>')
    out.append(f'<text x="20" y="{y(0.5)}" transform="rotate(-90 20 {y(0.5)})" '
               f'text-anchor="middle">Abstração (A)</text>')
    # pontos (componentes no mesmo lugar recebem um número; a legenda lista todos)
    by_point: dict[tuple, list[str]] = {}
    for r in rows:
        by_point.setdefault((r["i"], r["a"]), []).append(r["component"])
    for idx, r in enumerate(rows, 1):
        r["_n"] = idx
    for k, ((i, a), names) in enumerate(sorted(by_point.items())):
        nums = ",".join(str(next(r["_n"] for r in rows if r["component"] == n)) for n in names)
        dy = -9 if k % 2 == 0 else 20  # alterna acima/abaixo para pontos vizinhos não se sobreporem
        out.append(f'<circle cx="{x(i)}" cy="{y(a)}" r="6" fill="#1f5fbf" fill-opacity="0.8"/>')
        out.append(f'<text x="{x(i) + 4}" y="{y(a) + dy}" fill="#1f5fbf">{nums}</text>')
    lx = size + 10
    out.append(f'<text x="{lx}" y="{pad}" font-weight="bold">componente (I, A, D)</text>')
    for k, r in enumerate(rows):
        color = "#a33" if in_pain_zone(r) else "#222"
        out.append(f'<text x="{lx}" y="{pad + 20 + k * 17}" fill="{color}">{r["_n"]}. {r["component"]} '
                   f'({fmt(r["i"])}, {fmt(r["a"])}, {fmt(r["d"])})</text>')
    out.append(f'<text x="{lx}" y="{pad + 30 + len(rows) * 17}" fill="#a33">vermelho = zona de dor</text>')
    out.append("</svg>")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    root, name = Path(argv[1]).resolve(), argv[2]
    if not root.is_dir():
        print(f"pasta não encontrada: {root}", file=sys.stderr)
        return 2
    rows = measure(root)
    results = Path(__file__).resolve().parent / "results"
    results.mkdir(exist_ok=True)
    write_csv(rows, results / f"{name}.csv")
    write_svg(rows, results / f"{name}.svg", name)
    print(f"{'component':<28}{'ca':>4}{'ce':>4}{'i':>6}{'a':>6}{'d':>6}  zona de dor")
    for r in rows:
        print(f"{r['component']:<28}{r['ca']:>4}{r['ce']:>4}{fmt(r['i']):>6}{fmt(r['a']):>6}{fmt(r['d']):>6}"
              f"  {'SIM' if in_pain_zone(r) else ''}")
    print(f"-> {results / (name + '.csv')} e {results / (name + '.svg')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
