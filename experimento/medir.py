"""Calcula as notas do experimento.

`ajuste` mede os 11 projetos de ajuste com todos os parâmetros candidatos e grava os escolhidos
em limiares.toml. `teste` mede os outros 12 com esses valores, e só depois de congelados.
"""

import argparse
import csv
import hashlib
import subprocess
import sys
import tomllib
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from cerne.elf import Binario, carregar
from cerne.tecnicas import (
    TECNICAS,
    Tecnica,
    ngramas_de_bytes,
    ngramas_de_instrucoes,
    rotulos_de_cfg,
)
from construir import (
    CORPUS,
    EXPERIMENTO,
    PROCESSOS,
    Variante,
    ambiente_do_git,
    ler_projetos,
    ler_variantes,
)

LIMIARES = EXPERIMENTO / "limiares.toml"
RESULTADOS = EXPERIMENTO / "resultados"
ETIQUETA = "limiares-congelados"
PROJETOS_DE_AJUSTE = 11
SEM_PARAMETRO = 0

CANDIDATAS: dict[str, dict[int, Tecnica]] = {
    "sha256": {SEM_PARAMETRO: TECNICAS["sha256"]},
    "ssdeep": {SEM_PARAMETRO: TECNICAS["ssdeep"]},
    "tlsh": {SEM_PARAMETRO: TECNICAS["tlsh"]},
    "bytes": {n: ngramas_de_bytes(n) for n in (4, 6, 8)},
    "instrucoes": {n: ngramas_de_instrucoes(n, com_nop=True) for n in (3, 4, 5)},
    "instrucoes-sem-nop": {n: ngramas_de_instrucoes(n, com_nop=False) for n in (3, 4, 5)},
    "cfg": {rodadas: rotulos_de_cfg(rodadas) for rodadas in (1, 2, 3)},
}
# Não é técnica: diz quanto do primeiro lugar sai só de os programas terem tamanhos diferentes.
TAMANHO = "tamanho"
REFERENCIA = {
    TAMANHO: {
        SEM_PARAMETRO: Tecnica(
            lambda binario: len(binario.texto), lambda a, b: min(a, b) / max(a, b)
        )
    }
}
# As duas versões precisam do mesmo n para que a diferença entre elas seja só o NOP.
PARAMETRO_COPIADO = {"instrucoes-sem-nop": "instrucoes"}

Leitor = Callable[[str, str], Binario]


class ErroMedida(Exception):
    """O experimento não pode continuar; a mensagem diz o motivo."""


class Medida(NamedTuple):
    projeto_a: str  # na base da variante
    projeto_b: str  # na variante
    variante: str
    familia: str
    tecnica: str
    parametro: int
    nota: float | None  # None quando a técnica não se aplica
    nula: bool  # os dois .text são iguais

    @property
    def positiva(self) -> bool:
        return self.projeto_a == self.projeto_b


class Escolha(NamedTuple):
    parametro: int
    limiar: float


def separar(projetos: Iterable[str]) -> tuple[list[str], list[str]]:
    """Ajuste e teste, por uma regra que não deixa escolher a divisão."""
    ordem = sorted(projetos, key=lambda nome: hashlib.sha256(nome.encode()).hexdigest())
    return ordem[:PROJETOS_DE_AJUSTE], ordem[PROJETOS_DE_AJUSTE:]


def ler_do_corpus(projeto: str, variante: str) -> Binario:
    return carregar(CORPUS / "binarios" / projeto / f"{variante}.so")


def medir(
    nome: str,
    parametro: int,
    projetos: list[str],
    variantes: list[Variante],
    ler: Leitor = ler_do_corpus,
) -> list[Medida]:
    """Notas da base de cada projeto contra a mesma variante de todos os projetos."""
    tecnica = (CANDIDATAS | REFERENCIA)[nome][parametro]

    def extrair(variante: str) -> dict[str, tuple[bytes, object]]:
        binarios = {projeto: ler(projeto, variante) for projeto in projetos}
        return {p: (binario.texto, tecnica.extrair(binario)) for p, binario in binarios.items()}

    bases: dict[str, dict[str, tuple[bytes, object]]] = {}
    medidas = []
    for variante in variantes:
        if variante.base is None:
            continue
        if variante.base not in bases:
            bases[variante.base] = extrair(variante.base)
        candidatas = extrair(variante.nome)
        for a, (texto_a, extraido_a) in bases[variante.base].items():
            for b, (texto_b, extraido_b) in candidatas.items():
                aplicavel = extraido_a is not None and extraido_b is not None
                nota = tecnica.comparar(extraido_a, extraido_b) if aplicavel else None
                medidas.append(
                    Medida(
                        a,
                        b,
                        variante.nome,
                        variante.familia,
                        nome,
                        parametro,
                        nota,
                        texto_a == texto_b,
                    )
                )
    return medidas


def medir_tudo(configuracoes: list[tuple[str, int]], projetos: list[str]) -> list[Medida]:
    _, variantes = ler_variantes()
    with ProcessPoolExecutor(PROCESSOS) as executor:
        futuros = [executor.submit(medir, *c, projetos, variantes) for c in configuracoes]
        medidas = [medida for futuro in futuros for medida in futuro.result()]
    conferir_controle(medidas)
    return medidas


def conferir_controle(medidas: list[Medida]) -> None:
    """Se a recompilação idêntica não der a nota máxima, nenhuma outra nota merece confiança."""
    controle = [m for m in medidas if m.familia == "controle" and m.positiva]
    if not controle:
        raise ErroMedida("não há medida de controle")
    falhas = [f"{m.tecnica}/{m.projeto_a}: {m.nota}" for m in controle if m.nota != 1]
    if falhas:
        raise ErroMedida(f"controle sem nota máxima: {', '.join(falhas)}")


def reconhece(nota: float | None, limiar: float) -> bool:
    return nota is not None and nota > limiar


def limiar(medidas: list[Medida]) -> float:
    return max(m.nota for m in medidas if not m.positiva and m.nota is not None)


def media_entre_familias(medidas: list[Medida], limiar: float) -> Fraction:
    familias: dict[str, list[bool]] = defaultdict(list)
    for m in medidas:
        if m.positiva and not m.nula and m.familia != "controle":
            familias[m.familia].append(reconhece(m.nota, limiar))
    # Com float, o arredondamento desfaria empates e a regra do menor valor não valeria.
    fracoes = [Fraction(sum(acertos), len(acertos)) for acertos in familias.values()]
    return sum(fracoes, Fraction()) / len(fracoes)


def avaliar_parametros(medidas: list[Medida]) -> dict[tuple[str, int], tuple[float, Fraction]]:
    """Limiar e média entre famílias de cada técnica com cada parâmetro."""
    grupos: dict[tuple[str, int], list[Medida]] = defaultdict(list)
    for m in medidas:
        grupos[m.tecnica, m.parametro].append(m)
    resultado = {}
    for chave, grupo in grupos.items():
        corte = limiar(grupo)
        resultado[chave] = (corte, media_entre_familias(grupo, corte))
    return resultado


def escolher(medidas: list[Medida]) -> dict[str, Escolha]:
    avaliacoes = avaliar_parametros(medidas)
    escolhas = {}
    for nome in dict.fromkeys(tecnica for tecnica, _ in avaliacoes):
        modelo = PARAMETRO_COPIADO.get(nome, nome)
        medias = {p: media for (tecnica, p), (_, media) in avaliacoes.items() if tecnica == modelo}
        parametro = min(medias, key=lambda p: (-medias[p], p))
        escolhas[nome] = Escolha(parametro, avaliacoes[nome, parametro][0])
    return escolhas


def gravar_medidas(caminho: Path, medidas: list[Medida]) -> None:
    caminho.parent.mkdir(exist_ok=True)
    with caminho.open("w", newline="") as arquivo:
        tabela = csv.writer(arquivo, lineterminator="\n")
        tabela.writerow(Medida._fields)
        # O csv grava float com repr, que é lido de volta sem perda, e None como vazio.
        tabela.writerows((*m[:-1], int(m.nula)) for m in medidas)


def ler_medidas(caminho: Path) -> list[Medida]:
    with caminho.open(newline="") as arquivo:
        linhas = list(csv.reader(arquivo))[1:]
    return [
        Medida(a, b, variante, familia, tecnica, int(p), float(nota) if nota else None, nula == "1")
        for a, b, variante, familia, tecnica, p, nota, nula in linhas
    ]


def gravar_limiares(caminho: Path, escolhas: dict[str, Escolha]) -> None:
    linhas = ["# Gerado por `make ajuste`. Parâmetro 0 quer dizer que a técnica não tem nenhum."]
    for nome, escolha in escolhas.items():
        linhas += [
            "",
            f"[{nome}]",
            f"parametro = {escolha.parametro}",
            f"limiar = {escolha.limiar}",
        ]
    caminho.write_text("\n".join(linhas) + "\n")


def ler_limiares(caminho: Path = LIMIARES) -> dict[str, Escolha]:
    return {nome: Escolha(**t) for nome, t in tomllib.loads(caminho.read_text()).items()}


def exigir_congelamento(limiares: Path) -> None:
    """Recusa medir o teste se os limiares não forem os da etiqueta."""
    congelado = subprocess.run(
        ["git", "show", f"{ETIQUETA}:./{limiares.name}"],
        cwd=limiares.parent,
        env=ambiente_do_git(),
        capture_output=True,
    )
    if congelado.returncode != 0:
        raise ErroMedida(f"limiares não congelados: falta a etiqueta {ETIQUETA}")
    if congelado.stdout != limiares.read_bytes():
        raise ErroMedida(f"{limiares.name} difere do que está na etiqueta {ETIQUETA}")


def ajustar(projetos: list[str]) -> None:
    configuracoes = [(nome, p) for nome, opcoes in CANDIDATAS.items() for p in opcoes]
    medidas = medir_tudo(configuracoes, projetos)
    gravar_medidas(RESULTADOS / "ajuste.csv", medidas)
    escolhas = escolher(medidas)
    gravar_limiares(LIMIARES, escolhas)
    print(f"{'tecnica':20} parametro  limiar  media entre familias")
    for (nome, parametro), (corte, media) in avaliar_parametros(medidas).items():
        marca = "  escolhido" if escolhas[nome].parametro == parametro else ""
        print(f"{nome:20} {parametro:9}  {corte:.4f}  {float(media):.4f}{marca}")


def testar(projetos: list[str]) -> None:
    exigir_congelamento(LIMIARES)
    configuracoes = [(nome, escolha.parametro) for nome, escolha in ler_limiares().items()]
    medidas = medir_tudo(configuracoes, projetos)
    gravar_medidas(RESULTADOS / "medidas.csv", medidas)
    gravar_medidas(RESULTADOS / "tamanho.csv", medir_tudo([(TAMANHO, SEM_PARAMETRO)], projetos))
    print(f"{len(medidas)} notas em {RESULTADOS / 'medidas.csv'}")


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("etapa", choices=["ajuste", "teste"])
    etapa = analisador.parse_args().etapa
    ajuste, teste = separar(projeto.nome for projeto in ler_projetos())
    try:
        ajustar(ajuste) if etapa == "ajuste" else testar(teste)
    except ErroMedida as erro:
        print(f"ERRO {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
