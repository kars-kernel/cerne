"""Linha de comando: `cerne comparar` e `cerne funcoes`."""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import NoReturn

from cerne.cfg import construir_grafo
from cerne.elf import Binario, ErroElf, Funcao, carregar
from cerne.instrucoes import desmontar
from cerne.tecnicas import LIMIARES, TECNICAS, mais_parecidas

VERSAO_DO_JSON = 1
USO_INCORRETO = 1
ARQUIVO_INVALIDO = 2
ORIGEM_DO_LIMIAR = (
    "a maior nota entre programas diferentes em 11 projetos em C, compilados com gcc 14 e clang 19"
)
TECNICAS_POR_FUNCAO = ("instrucoes", "cfg")
# Comparar todas as funções custa (funções de B) x (instruções das escolhidas de A), mais um
# custo por par que equivale a cerca de 20 instruções. No pior caso medido, este teto dá
# sete minutos; sem ele, dois arquivos forjados levariam horas.
TRABALHO_MAXIMO = 2_000_000_000
CUSTO_FIXO_DO_PAR = 20

Pares = dict[str, list[tuple[list[Funcao], float]]]


class _Analisador(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        # O padrão do argparse é 2, que aqui significa arquivo inválido.
        self.exit(USO_INCORRETO, f"{self.prog}: {_imprimivel(message)}\n")


def _imprimivel(texto: str) -> str:
    """Um nome de arquivo pode conter sequências que mudam o terminal."""
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in texto
    )


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    analisador = _Analisador(
        prog="cerne", description="Compara dois ELF x86-64 sem executá-los nem usar símbolos."
    )
    comandos = analisador.add_subparsers(dest="comando", required=True)
    comparar = comandos.add_parser(
        "comparar",
        help="nota de cada técnica para o par de arquivos",
        description="Nota de 0 a 1 de cada técnica. As escalas são diferentes: 0,5 em uma "
        "técnica não equivale a 0,5 em outra. Um traço indica que a técnica não se aplica. "
        f"O limiar é {ORIGEM_DO_LIMIAR}. Fora desse corpus ele pode errar mais.",
    )
    funcoes = comandos.add_parser(
        "funcoes",
        help="para cada função de A, a mais parecida em B",
        description="Para cada função de A, a mais parecida em B segundo cada técnica. "
        "(+N) indica N outras funções empatadas com a mesma nota.",
    )
    for comando in (comparar, funcoes):
        comando.add_argument("a", type=Path, metavar="A")
        comando.add_argument("b", type=Path, metavar="B")
        comando.add_argument("--json", action="store_true", help="saída em JSON")
    comparar.add_argument("--tecnica", choices=TECNICAS, help="calcula só esta técnica")
    funcoes.add_argument(
        "--min-blocos",
        type=int,
        default=5,
        metavar="N",
        help="ignora funções de A com menos de N blocos básicos (padrão: 5)",
    )
    return analisador.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argumentos = _argumentos(argv)
    try:
        a, b = (_carregar(caminho) for caminho in (argumentos.a, argumentos.b))
        if argumentos.comando == "comparar":
            return _comparar(argumentos, a, b)
        return _funcoes(argumentos, a, b)
    except ErroElf as erro:
        print(f"cerne: {erro}", file=sys.stderr)
    except MemoryError:
        print("cerne: memória insuficiente para analisar estes arquivos", file=sys.stderr)
    return ARQUIVO_INVALIDO


def _carregar(caminho: Path) -> Binario:
    nome = _imprimivel(str(caminho))
    try:
        binario = carregar(caminho)
    except ErroElf as erro:
        raise ErroElf(f"{nome}: {erro}") from erro
    if not binario.funcoes:
        print(
            f"cerne: aviso: {nome}: sem funções no .eh_frame; "
            "as técnicas de instruções e de CFG não se aplicam",
            file=sys.stderr,
        )
    return binario


def _comparar(argumentos: argparse.Namespace, a: Binario, b: Binario) -> int:
    if "tlsh" not in TECNICAS:
        print("cerne: aviso: tlsh não instalado; vem no extra `experimento`", file=sys.stderr)
    nomes = [argumentos.tecnica] if argumentos.tecnica else list(TECNICAS)
    notas = {nome: TECNICAS[nome].nota(a, b) for nome in nomes}
    if argumentos.json:
        limiares = {nome: LIMIARES[nome] for nome in nomes}
        _imprimir_json(argumentos, {"notas": notas, "limiares": limiares})
        return 0
    print(f"{'tecnica':20} {'nota':8} {'limiar':8} leitura")
    for nome, nota in notas.items():
        print(
            f"{nome:20} {'-' if nota is None else _decimal(nota, 4):8} "
            f"{_decimal(LIMIARES[nome], 4):8} {_leitura(nota, LIMIARES[nome])}"
        )
    print(f"\nLimiar: {ORIGEM_DO_LIMIAR}.")
    return 0


def _leitura(nota: float | None, limiar: float) -> str:
    if nota is None:
        return "não se aplica"
    return "acima do limiar" if nota > limiar else "não passa do limiar"


def _funcoes(argumentos: argparse.Namespace, a: Binario, b: Binario) -> int:
    if not a.funcoes or not b.funcoes:
        return ARQUIVO_INVALIDO
    blocos = {funcao: len(construir_grafo(a, funcao).blocos) for funcao in a.funcoes}
    escolhidas = tuple(f for f in a.funcoes if blocos[f] >= argumentos.min_blocos)
    trabalho = len(b.funcoes) * sum(CUSTO_FIXO_DO_PAR + len(desmontar(a, f)) for f in escolhidas)
    if trabalho > TRABALHO_MAXIMO:
        raise ErroElf("funções demais para comparar; aumente --min-blocos")
    pares: Pares = {
        nome: mais_parecidas(TECNICAS[nome], replace(a, funcoes=escolhidas), b)
        for nome in TECNICAS_POR_FUNCAO
    }
    if argumentos.json:
        itens = [
            {
                "endereco": hex(funcao.endereco),
                "blocos": blocos[funcao],
                **{nome: _par_em_json(*pares[nome][i]) for nome in TECNICAS_POR_FUNCAO},
            }
            for i, funcao in enumerate(escolhidas)
        ]
        _imprimir_json(argumentos, {"funcoes": itens})
        return 0
    print(f"{'funcao':12} {'blocos':>6}  {'instrucoes':24} cfg")
    for i, funcao in enumerate(escolhidas):
        colunas = [_par_em_texto(*pares[nome][i]) for nome in TECNICAS_POR_FUNCAO]
        print(f"{funcao.endereco:<#12x} {blocos[funcao]:>6}  {colunas[0]:24} {colunas[1]}")
    return 0


def _par_em_json(melhores: list[Funcao], nota: float) -> dict[str, object] | None:
    if not melhores:
        return None
    return {"endereco": hex(melhores[0].endereco), "nota": nota, "empates": len(melhores) - 1}


def _par_em_texto(melhores: list[Funcao], nota: float) -> str:
    if not melhores:
        return "-"
    empates = f" (+{len(melhores) - 1})" if len(melhores) > 1 else ""
    return f"{melhores[0].endereco:#x} {_decimal(nota)}{empates}"


def _imprimir_json(argumentos: argparse.Namespace, conteudo: dict[str, object]) -> None:
    arquivos = [str(argumentos.a), str(argumentos.b)]
    print(json.dumps({"versao": VERSAO_DO_JSON, "arquivos": arquivos, **conteudo}, indent=2))


def _decimal(nota: float, casas: int = 2) -> str:
    return f"{nota:.{casas}f}".replace(".", ",")
