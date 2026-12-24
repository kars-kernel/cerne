"""As duas figuras do experimento, cada uma em versão para fundo claro e para fundo escuro."""

from pathlib import Path
from typing import NamedTuple

import matplotlib as mpl
import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

# Sem isto o SVG traria identificadores aleatórios e mudaria a cada execução.
mpl.rcParams["svg.hashsalt"] = "cerne"

TRACEJADO = (4, 2.7)
AZUIS = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]


class Tema(NamedTuple):
    nome: str
    fundo: str
    texto: str
    secundario: str
    grade: str
    programa: str
    serie: str
    zero: str
    escala: list[str]  # do menor ao maior; o menor fica perto do fundo


TEMAS = [
    Tema(
        "claro", "#ffffff", "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0", "#efefef", AZUIS
    ),
    Tema(
        "escuro",
        "#191919",
        "#efefef",
        "#9c9c9c",
        "#303030",
        "#575757",
        "#338ced",
        "#2b2b2b",
        AZUIS[::-1],
    ),
]

Contagem = tuple[int, int]  # acertos e total
Curvas = dict[str, dict[int, float]]  # programa -> quantidade de NOPs -> nota


class Dose(NamedTuple):
    tecnica: str
    limiar: float
    curvas: Curvas


def _gravar(figura: Figure, pasta: Path, nome: str, tema: Tema) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    figura.savefig(pasta / f"{nome}-{tema.nome}.svg", facecolor=tema.fundo, metadata={"Date": None})


def _decimal(valor: float) -> str:
    return f"{valor:.2f}".replace(".", ",")


def _luminancia(cor: tuple[float, ...]) -> float:
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in cor[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _painel_do_mapa(
    eixo: Axes,
    titulo: str,
    celulas: list[list[Contagem]],
    alturas: list[float],
    tecnicas: list[str],
    tema: Tema,
) -> None:
    escala = LinearSegmentedColormap.from_list("azuis", tema.escala)
    for altura, linha in zip(alturas, celulas, strict=True):
        for coluna, (acertos, total) in enumerate(linha):
            # Zero sai da escala: um azul claro o confundiria com poucos acertos.
            cor = to_rgb(tema.zero) if acertos == 0 else escala(acertos / total)
            eixo.barh(altura, 1, 1, coluna, color=cor, edgecolor=tema.fundo, linewidth=2)
            tinta = "#191919" if _luminancia(cor) > 0.2 else "#ffffff"
            eixo.text(
                coluna + 0.5, altura, str(acertos), color=tinta, ha="center", va="center", size=8
            )
    eixo.set_title(titulo, color=tema.texto, size=10, loc="left", pad=8)
    eixo.set_xlim(0, len(tecnicas))
    eixo.set_xticks([i + 0.5 for i in range(len(tecnicas))], tecnicas, rotation=40, ha="right")
    eixo.set_ylim(alturas[-1] + 0.5, alturas[0] - 0.5)
    eixo.tick_params(length=0, colors=tema.secundario, labelsize=9)
    eixo.set_facecolor(tema.fundo)
    eixo.spines[:].set_visible(False)


def mapa(
    variantes: list[tuple[str, str]],
    tecnicas: list[str],
    reconhecidos: dict[tuple[str, str], Contagem],
    falsos: dict[tuple[str, str], Contagem],
    pasta: Path,
) -> None:
    """Técnica por variante. `variantes` traz família e nome; as famílias ficam separadas."""
    alturas: list[float] = []
    for i, (familia, _) in enumerate(variantes):
        nova_familia = i > 0 and familia != variantes[i - 1][0]
        alturas.append((alturas[-1] + 1 if alturas else 0) + 0.35 * nova_familia)
    programas = max(total for _, total in reconhecidos.values())
    pares = max(total for _, total in falsos.values())
    for tema in TEMAS:
        figura = Figure(figsize=(9.5, 9), layout="constrained")
        eixos = figura.subplots(1, 2, sharey=True)
        for eixo, titulo, contagens in (
            (eixos[0], f"Programas reconhecidos, de {programas}", reconhecidos),
            (eixos[1], f"Falsos positivos, de {pares} pares", falsos),
        ):
            celulas = [[contagens[t, variante] for t in tecnicas] for _, variante in variantes]
            _painel_do_mapa(eixo, titulo, celulas, alturas, tecnicas, tema)
        eixos[0].set_yticks(alturas, [variante for _, variante in variantes])
        _gravar(figura, pasta, "mapa", tema)


def dose(doses: list[Dose], pasta: Path) -> None:
    """Nota contra a quantidade de NOPs na entrada de cada função, uma técnica por painel."""
    for tema in TEMAS:
        figura = Figure(figsize=(9.5, 3.6), layout="constrained")
        eixos = figura.subplots(
            1, len(doses), sharey=True, squeeze=False, gridspec_kw={"wspace": 0.08}
        )[0]
        for eixo, (tecnica, limiar, curvas) in zip(eixos, doses, strict=True):
            quantidades = sorted(next(iter(curvas.values())))
            notas = np.array([[curva[q] for q in quantidades] for curva in curvas.values()])
            eixo.plot(quantidades, notas.T, color=tema.programa, linewidth=0.8)
            eixo.plot(quantidades, np.median(notas, axis=0), color=tema.serie, linewidth=2)
            eixo.axhline(limiar, color=tema.secundario, linewidth=1.5, dashes=TRACEJADO, zorder=1.5)
            eixo.set_title(tecnica, color=tema.texto, size=10, loc="left")
            eixo.set_title(f"limiar {_decimal(limiar)}", color=tema.secundario, size=9, loc="right")
            eixo.set_xscale("log", base=2)
            eixo.set_xticks(quantidades, [str(q) for q in quantidades])
            eixo.set_ylim(0, 1.02)
            eixo.set_yticks([0, 0.25, 0.5, 0.75, 1], ["0", "0,25", "0,50", "0,75", "1"])
            eixo.grid(axis="y", color=tema.grade, linewidth=0.8)
            eixo.set_axisbelow(True)
            eixo.tick_params(length=0, colors=tema.secundario, labelsize=9)
            eixo.set_facecolor(tema.fundo)
            eixo.spines[:].set_visible(False)
        eixos[0].set_ylabel("nota", color=tema.secundario, size=9)
        figura.supxlabel("NOPs na entrada de cada função", color=tema.secundario, size=9)
        figura.legend(
            [
                Line2D([], [], color=tema.serie, lw=2),
                Line2D([], [], color=tema.programa, lw=0.8),
                Line2D([], [], color=tema.secundario, lw=1.5, dashes=TRACEJADO),
            ],
            ["mediana", "cada programa", "limiar"],
            loc="outside upper right",
            ncols=3,
            frameon=False,
            labelcolor=tema.secundario,
            fontsize=9,
        )
        _gravar(figura, pasta, "dose", tema)
