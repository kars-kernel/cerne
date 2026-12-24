"""Transforma resultados/medidas.csv em tabelas, na decisão das hipóteses e nas figuras."""

import csv
import math
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import numpy as np

import figuras
from medir import (
    RESULTADOS,
    SEM_PARAMETRO,
    TAMANHO,
    ErroMedida,
    Escolha,
    Medida,
    conferir_controle,
    ler_limiares,
    ler_medidas,
    reconhece,
)

SEMENTE = 20261224
REAMOSTRAGENS = 10_000
SORTEIOS = 1_000
TOLERANCIA_DO_ACASO = 0.02
# H5 não soma o que é igual por construção ou não transforma nada.
FAMILIAS_FORA_DA_SOMA = ("controle", "ordem", "preenchimento")


class Programa(NamedTuple):
    """O que aconteceu com um programa, em uma técnica e uma variante."""

    nome: str
    nula: bool
    sem_nota: bool
    reconhecido: bool
    primeiro: bool
    empate: bool
    margem: float | None


class Celula(NamedTuple):
    """Uma técnica em uma variante."""

    tecnica: str
    familia: str
    variante: str
    programas: list[Programa]
    falsos_positivos: int
    negativos: int

    @property
    def validos(self) -> list[Programa]:
        """Mutação nula não testa nada e sai da conta."""
        return [programa for programa in self.programas if not programa.nula]


def vencedora(notas: dict[str, float | None]) -> str | None:
    """A candidata com nota estritamente maior que todas as outras."""
    validas = {nome: nota for nome, nota in notas.items() if nota is not None}
    if not validas:
        return None
    maior = max(validas.values())
    melhores = [nome for nome, nota in validas.items() if nota == maior]
    return melhores[0] if len(melhores) == 1 else None


def _notas_por_programa(medidas: list[Medida]) -> dict[str, dict[str, float | None]]:
    notas: dict[str, dict[str, float | None]] = defaultdict(dict)
    for m in medidas:
        notas[m.projeto_a][m.projeto_b] = m.nota
    return notas


def _agrupar(medidas: list[Medida]) -> dict[tuple[str, str, str], list[Medida]]:
    grupos: dict[tuple[str, str, str], list[Medida]] = defaultdict(list)
    for m in medidas:
        grupos[m.tecnica, m.familia, m.variante].append(m)
    return grupos


def _programa(nome: str, notas: dict[str, float | None], *, nula: bool, limiar: float) -> Programa:
    certa = notas[nome]
    negativas = [nota for outro, nota in notas.items() if outro != nome and nota is not None]
    melhor_negativa = max(negativas, default=None)
    return Programa(
        nome=nome,
        nula=nula,
        sem_nota=certa is None,
        reconhecido=reconhece(certa, limiar),
        primeiro=vencedora(notas) == nome,
        empate=certa is not None and certa == melhor_negativa,
        margem=None if certa is None or melhor_negativa is None else certa - melhor_negativa,
    )


def resumir(medidas: list[Medida], limiares: dict[str, Escolha]) -> list[Celula]:
    celulas = []
    for (tecnica, familia, variante), grupo in _agrupar(medidas).items():
        limiar = limiares[tecnica].limiar
        nulas = {m.projeto_a for m in grupo if m.positiva and m.nula}
        programas = [
            _programa(nome, notas, nula=nome in nulas, limiar=limiar)
            for nome, notas in _notas_por_programa(grupo).items()
        ]
        negativas = [m.nota for m in grupo if not m.positiva]
        falsos = sum(reconhece(nota, limiar) for nota in negativas)
        celulas.append(Celula(tecnica, familia, variante, programas, falsos, len(negativas)))
    return celulas


def intervalo(por_programa: list[int]) -> tuple[int, int]:
    """Intervalo de 95% da soma, reamostrando os programas com reposição."""
    if not por_programa:
        return 0, 0
    # Um gerador novo por chamada: o resultado não depende da ordem das tabelas.
    sorteio = np.random.default_rng(SEMENTE)
    escolhidos = sorteio.integers(0, len(por_programa), (REAMOSTRAGENS, len(por_programa)))
    somas = np.array(por_programa)[escolhidos].sum(axis=1)
    minimo, maximo = np.percentile(somas, [2.5, 97.5], method="nearest")
    return int(minimo), int(maximo)


def acaso(medidas: list[Medida]) -> dict[str, float]:
    """Fração de primeiros lugares, por técnica, quando os nomes dos programas são embaralhados.

    Usa a mesma `vencedora` da análise. Se ela tirasse proveito de algo além da nota, a fração
    passaria de 1 sobre o número de candidatas.
    """
    sorteio = np.random.default_rng(SEMENTE)
    acertos: dict[str, list[float]] = defaultdict(list)
    for (tecnica, _, _), grupo in _agrupar(medidas).items():
        notas = _notas_por_programa(grupo)
        nomes = list(notas)
        indice = {nome: i for i, nome in enumerate(nomes)}
        escolhas = [vencedora(candidatas) for candidatas in notas.values()]
        vencedoras = np.array([-1 if nome is None else indice[nome] for nome in escolhas])
        rotulos = np.array([sorteio.permutation(len(nomes)) for _ in range(SORTEIOS)])
        acertos[tecnica].append(float((rotulos == vencedoras).mean()))
    return {tecnica: float(np.mean(fracoes)) for tecnica, fracoes in acertos.items()}


def conferir_acaso(fracoes: dict[str, float], candidatas: int) -> None:
    teto = 1 / candidatas + TOLERANCIA_DO_ACASO
    acima = {tecnica: fracao for tecnica, fracao in fracoes.items() if fracao > teto}
    if acima:
        raise ErroMedida(f"rótulos embaralhados acertam mais que o acaso ({teto:.3f}): {acima}")


def somar_por_programa(
    celulas: list[Celula], tecnica: str, acertou: Callable[[Programa], bool]
) -> list[int]:
    """Acertos de cada programa nas variantes que H5 soma."""
    soma: dict[str, int] = defaultdict(int)
    for celula in celulas:
        if celula.tecnica == tecnica and celula.familia not in FAMILIAS_FORA_DA_SOMA:
            for programa in celula.validos:
                soma[programa.nome] += acertou(programa)
    return list(soma.values())


def decidir(celulas: list[Celula]) -> list[tuple[str, str, bool]]:
    """Hipótese, números que a decidem e se eles a derrubam, pelas regras de docs/metodo.md."""
    por_chave = {(celula.tecnica, celula.variante): celula for celula in celulas}
    tecnicas = list(dict.fromkeys(celula.tecnica for celula in celulas))
    ordens = [c.variante for c in celulas if c.familia == "ordem" and c.tecnica == "ssdeep"]

    def reconhecidos(tecnica: str, variante: str) -> int:
        return sum(programa.reconhecido for programa in por_chave[tecnica, variante].validos)

    def metade(tecnica: str, variante: str) -> bool:
        validos = len(por_chave[tecnica, variante].validos)
        return 2 * reconhecidos(tecnica, variante) >= validos

    def lista(pares: list[tuple[str, int]]) -> str:
        return ", ".join(f"{nome} {valor}" for nome, valor in pares)

    primeiros = {
        t: sum(somar_por_programa(celulas, t, lambda p: p.primeiro)) for t in ("cfg", "instrucoes")
    }
    r12 = {t: reconhecidos(t, "sem-r12") for t in ("bytes", "instrucoes")}
    return [
        (
            "H2, ssdeep em cada semente de ordem",
            lista([(v, reconhecidos("ssdeep", v)) for v in ordens]),
            sum(metade("ssdeep", v) for v in ordens) >= 3,
        ),
        (
            "H3, reconhecidos em sem-r12",
            lista(list(r12.items())),
            r12["bytes"] >= r12["instrucoes"],
        ),
        (
            "H4, reconhecidos em gcc-O0",
            lista([(t, reconhecidos(t, "gcc-O0")) for t in tecnicas]),
            any(metade(t, "gcc-O0") for t in tecnicas),
        ),
        (
            "H5, primeiros lugares somados",
            lista(list(primeiros.items())),
            primeiros["cfg"] >= primeiros["instrucoes"],
        ),
    ]


def _gravar(caminho: Path, cabecalho: list[str], linhas: list[list[object]]) -> None:
    with caminho.open("w", newline="") as arquivo:
        tabela = csv.writer(arquivo, lineterminator="\n")
        tabela.writerow(cabecalho)
        tabela.writerows(linhas)


def linha_da_celula(celula: Celula) -> list[object]:
    validos = celula.validos
    reconhecidos = [int(p.reconhecido) for p in validos]
    primeiros = [int(p.primeiro) for p in validos]
    margens = [p.margem for p in validos if p.margem is not None]
    return [
        celula.tecnica,
        celula.familia,
        celula.variante,
        len(celula.programas) - len(validos),
        len(validos),
        sum(reconhecidos),
        *intervalo(reconhecidos),
        celula.falsos_positivos,
        celula.negativos,
        sum(primeiros),
        *intervalo(primeiros),
        sum(p.empate for p in validos),
        sum(p.sem_nota for p in validos),
        f"{np.median(margens):.4f}" if margens else "",
    ]


def linhas_do_tamanho(medidas: list[Medida]) -> list[list[object]]:
    """Primeiro lugar de quem só olha o tamanho do .text, por variante e na soma de H5."""
    # Limiar infinito: esta referência não foi ajustada e só vale para o primeiro lugar.
    celulas = resumir(medidas, {TAMANHO: Escolha(SEM_PARAMETRO, math.inf)})
    somas = [(c.variante, [int(p.primeiro) for p in c.validos]) for c in celulas if c.validos]
    somas.append(("soma de H5", somar_por_programa(celulas, TAMANHO, lambda p: p.primeiro)))
    return [[nome, sum(acertos), *intervalo(acertos)] for nome, acertos in somas]


def linha_do_total(celulas: list[Celula], tecnica: str) -> list[object]:
    somadas = [
        c for c in celulas if c.tecnica == tecnica and c.familia not in FAMILIAS_FORA_DA_SOMA
    ]
    reconhecidos = somar_por_programa(celulas, tecnica, lambda p: p.reconhecido)
    primeiros = somar_por_programa(celulas, tecnica, lambda p: p.primeiro)
    return [
        tecnica,
        sum(len(c.validos) for c in somadas),
        sum(reconhecidos),
        *intervalo(reconhecidos),
        sum(c.falsos_positivos for c in somadas),
        sum(c.negativos for c in somadas),
        sum(primeiros),
        *intervalo(primeiros),
    ]


def doses_de_nop(medidas: list[Medida], limiares: dict[str, Escolha]) -> list[figuras.Dose]:
    """Curvas das técnicas em que o NOP altera a nota."""
    curvas: dict[str, figuras.Curvas] = {}
    for m in medidas:
        if m.positiva and m.variante.startswith("nops-") and m.nota is not None:
            quantidade = int(m.variante.removeprefix("nops-"))
            curvas.setdefault(m.tecnica, {}).setdefault(m.projeto_a, {})[quantidade] = m.nota
    return [
        figuras.Dose(tecnica, limiares[tecnica].limiar, da_tecnica)
        for tecnica, da_tecnica in curvas.items()
        if len({nota for curva in da_tecnica.values() for nota in curva.values()}) > 1
    ]


def desenhar(medidas: list[Medida], celulas: list[Celula], limiares: dict[str, Escolha]) -> None:
    pasta = RESULTADOS / "figuras"
    figuras.dose(doses_de_nop(medidas, limiares), pasta)
    # No controle todos os pares são nulos e não há o que contar.
    celulas = [celula for celula in celulas if celula.validos]
    figuras.mapa(
        list(dict.fromkeys((c.familia, c.variante) for c in celulas)),
        list(limiares),
        {
            (c.tecnica, c.variante): (sum(p.reconhecido for p in c.validos), len(c.validos))
            for c in celulas
        },
        {(c.tecnica, c.variante): (c.falsos_positivos, c.negativos) for c in celulas},
        pasta,
    )


def main() -> int:
    medidas = ler_medidas(RESULTADOS / "medidas.csv")
    limiares = ler_limiares()
    try:
        conferir_controle(medidas)
        fracoes = acaso(medidas)
        conferir_acaso(fracoes, len({m.projeto_b for m in medidas}))
    except ErroMedida as erro:
        print(f"ERRO {erro}", file=sys.stderr)
        return 1
    celulas = resumir(medidas, limiares)
    primeiro_lugar = ["primeiro_lugar", "primeiro_lugar_min", "primeiro_lugar_max"]
    reconhecidos = ["reconhecidos", "reconhecidos_min", "reconhecidos_max"]
    _gravar(
        RESULTADOS / "por_variante.csv",
        ["tecnica", "familia", "variante", "nulas", "programas", *reconhecidos]
        + ["falsos_positivos", "negativos", *primeiro_lugar]
        + ["empates", "sem_nota", "margem_mediana"],
        [linha_da_celula(celula) for celula in celulas],
    )
    _gravar(
        RESULTADOS / "total.csv",
        ["tecnica", "pares_positivos", *reconhecidos]
        + ["falsos_positivos", "negativos", *primeiro_lugar],
        [linha_do_total(celulas, tecnica) for tecnica in limiares],
    )
    _gravar(
        RESULTADOS / "so_tamanho.csv",
        ["variante", *primeiro_lugar],
        linhas_do_tamanho(ler_medidas(RESULTADOS / "tamanho.csv")),
    )
    _gravar(
        RESULTADOS / "hipoteses.csv",
        ["hipotese", "valores", "situacao"],
        [[h, v, "derrubada" if caiu else "não derrubada"] for h, v, caiu in decidir(celulas)],
    )
    _gravar(
        RESULTADOS / "acaso.csv",
        ["tecnica", "primeiro_lugar_com_rotulos_embaralhados"],
        [[tecnica, f"{fracao:.4f}"] for tecnica, fracao in fracoes.items()],
    )
    desenhar(medidas, celulas, limiares)
    return 0


if __name__ == "__main__":
    sys.exit(main())
