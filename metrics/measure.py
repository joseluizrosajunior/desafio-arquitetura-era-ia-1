"""Mede o acoplamento de app/helpdesk/ segundo a régua do requisito 3.

Uso:

    python3 metrics/measure.py <caminho-de-app/helpdesk> <nome>

Exemplo — medir a tag v1-coupled a partir de um worktree:

    git worktree add /tmp/v1 v1-coupled
    python3 metrics/measure.py /tmp/v1/app/helpdesk v1-coupled

Grava metrics/results/<nome>.csv (cabeçalho exato
``component,ca,ce,i,a,d``) e metrics/results/<nome>.png, o gráfico A x I
com a Main Sequence, no diretório metrics/results/ deste repositório
(o script resolve o destino a partir da própria localização, não do
checkout medido).

Régua (fixa, para que as medições sejam comparáveis):
- componente é cada módulo .py de app/helpdesk/, incluindo subpastas,
  identificado pelo caminho com pontos (ex.: ``adapters.gateway``),
  exceto os ``__init__.py``;
- uma dependência é um import, relativo ou absoluto, que resolve para
  outro componente (ex.: ``from ..ports import Gateway`` ou
  ``from helpdesk import config``); bibliotecas externas e da biblioteca
  padrão não contam;
- Ca é quantos componentes importam este, Ce é quantos este importa;
- I = Ce / (Ce + Ca), ou 0 quando os dois são zero;
- A é o número de classes abstratas (que herdam de ``typing.Protocol``
  ou ``abc.ABC``) dividido pelo total de classes do módulo, ou 0 quando
  o módulo não tem classes;
- D = |A + I - 1|; valores arredondados para 2 casas.
"""

import ast
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def component_name(code_dir: Path, path: Path) -> str:
    rel = path.relative_to(code_dir).with_suffix("")
    return ".".join(rel.parts)


def discover_components(code_dir: Path) -> dict[str, Path]:
    components = {}
    for path in sorted(code_dir.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        components[component_name(code_dir, path)] = path
    return components


def resolve_imported_module(current: str, level: int, module: str | None,
                            names: list[str], package: str) -> set[str]:
    """Devolve os módulos importados, como caminhos com pontos relativos a
    app/helpdesk/ (sem o prefixo do pacote)."""
    out: set[str] = set()
    if level == 0:
        # Import absoluto: "helpdesk.config" ou "helpdesk.adapters.gateway".
        base = module or ""
        if base == package:
            candidates = [f"{package}.{n}" for n in names]
        elif base.startswith(package + "."):
            candidates = [base]
        else:
            return out
        for cand in candidates:
            out.add(cand[len(package) + 1:])
        return out
    # Import relativo: sobe (level - 1) níveis a partir do pacote do módulo.
    parts = current.split(".")[:-1]  # pacote do módulo corrente
    up = level - 1
    base_parts = parts[: len(parts) - up] if up <= len(parts) else []
    if module:
        base_parts = base_parts + module.split(".")
        out.add(".".join(base_parts))
    else:
        for n in names:
            out.add(".".join(base_parts + [n]))
    return out


def analyse(code_dir: Path) -> list[dict]:
    components = discover_components(code_dir)
    package = code_dir.name  # "helpdesk"
    deps: dict[str, set[str]] = {name: set() for name in components}
    classes: dict[str, tuple[int, int]] = {}
    for name, path in components.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        total_classes = 0
        abstract_classes = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                total_classes += 1
                bases = []
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        bases.append(base.id)
                    elif isinstance(base, ast.Attribute):
                        bases.append(base.attr)
                if "Protocol" in bases or "ABC" in bases:
                    abstract_classes += 1
            if isinstance(node, ast.Import):
                for alias in node.names:
                    # "import helpdesk.config" resolve para o componente config.
                    if alias.name == package or alias.name.startswith(package + "."):
                        deps[name].add(alias.name[len(package) + 1:])
            elif isinstance(node, ast.ImportFrom):
                for mod in resolve_imported_module(
                        name, node.level, node.module,
                        [a.name for a in node.names], package):
                    deps[name].add(mod)
        classes[name] = (abstract_classes, total_classes)
    # Só contam dependências que resolvem para outro componente.
    for name in deps:
        deps[name] = {d for d in deps[name] if d in components and d != name}
    ca = {name: 0 for name in components}
    for name, ds in deps.items():
        for d in ds:
            ca[d] += 1
    rows = []
    for name in sorted(components):
        ce = len(deps[name])
        ca_n = ca[name]
        i = round(ce / (ce + ca_n), 2) if (ce + ca_n) else 0.0
        abstract, total = classes[name]
        a = round(abstract / total, 2) if total else 0.0
        d = round(abs(a + i - 1), 2)
        rows.append({"component": name, "ca": ca_n, "ce": ce,
                     "i": f"{i:.2f}", "a": f"{a:.2f}", "d": f"{d:.2f}"})
    return rows


def plot(rows: list[dict], out_png: Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 6))
    # Zona de dor: A < 0,5, I < 0,5 e D >= 0,5 (canto inferior esquerdo,
    # abaixo da Main Sequence).
    ax.axvspan(0, 0.5, ymin=0, ymax=0.5, color="#f2b8b5", alpha=0.35)
    ax.plot([0, 1], [1, 0], color="#555555", linestyle="--",
            label="Main Sequence (A + I = 1)")
    for row in rows:
        a, i = float(row["a"]), float(row["i"])
        ax.scatter([a], [i], s=70)
        ax.annotate(row["component"], (a, i), textcoords="offset points",
                    xytext=(6, 4), fontsize=9)
    ax.set_xlim(-0.05, 1.05)
    ax.set_ylim(-0.05, 1.05)
    ax.set_xlabel("A (abstração)")
    ax.set_ylabel("I (instabilidade)")
    ax.set_title("A × I — Main Sequence")
    ax.legend(loc="upper right")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_png, dpi=150)
    plt.close(fig)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    code_dir = Path(argv[1]).resolve()
    name = argv[2]
    results_dir = Path(__file__).resolve().parent / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    rows = analyse(code_dir)
    csv_path = results_dir / f"{name}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["component", "ca", "ce", "i", "a", "d"])
        writer.writeheader()
        writer.writerows(rows)
    plot(rows, results_dir / f"{name}.png")
    print(f"{len(rows)} componentes medidos em {code_dir}")
    for row in rows:
        print(row)
    print(f"CSV: {csv_path}")
    print(f"Gráfico: {results_dir / f'{name}.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
