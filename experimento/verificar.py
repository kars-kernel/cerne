"""Confere o corpus compilado antes de qualquer medida.

Termina com erro se faltar binário, se as fronteiras de função divergirem dos símbolos, se
um programa for pequeno demais ou se a recompilação idêntica mudar o .text.
"""

import sys
from collections import defaultdict
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.elf.sections import SymbolTableSection

from cerne.cfg import construir_grafo
from cerne.elf import Binario, ErroElf, Funcao, carregar
from cerne.instrucoes import desmontar
from construir import CORPUS, ler_projetos, ler_variantes

VARIANTE_PRINCIPAL = "gcc-O2"
VARIANTE_DE_CONTROLE = "gcc-O2-repetida"
TEXTO_MINIMO = 4096
INSTRUCOES_MINIMAS = 20

Corpus = dict[tuple[str, str], Binario]  # chave: projeto e variante
CodigoComum = tuple[int, dict[str, list[Funcao]]]


def simbolos_de_funcao(gabarito: Path) -> dict[Funcao, str]:
    with gabarito.open("rb") as arquivo:
        elf = ELFFile(arquivo)
        indice_do_texto = elf.get_section_index(".text")
        tabela = elf.get_section_by_name(".symtab")
        assert isinstance(tabela, SymbolTableSection)
        return {
            Funcao(simbolo["st_value"], simbolo["st_size"]): simbolo.name
            for simbolo in tabela.iter_symbols()
            if simbolo["st_info"]["type"] == "STT_FUNC" and simbolo["st_shndx"] == indice_do_texto
        }


def mutacoes_nulas(
    textos: dict[tuple[str, str], bytes], bases: dict[str, str]
) -> dict[str, list[str]]:
    """Para cada variante, os projetos em que ela não mudou nada em relação à base."""
    nulas: dict[str, list[str]] = {variante: [] for variante in bases}
    for (projeto, variante), texto in textos.items():
        if variante in bases and texto == textos[projeto, bases[variante]]:
            nulas[variante].append(projeto)
    return nulas


def codigo_comum(binarios: dict[str, Binario]) -> list[CodigoComum]:
    """Funções com a mesma sequência de mnemônicos em mais de um projeto."""
    ocorrencias: dict[tuple[str, ...], dict[str, list[Funcao]]] = defaultdict(dict)
    for projeto, binario in binarios.items():
        for funcao in binario.funcoes:
            sequencia = tuple(instrucao.mnemonic for instrucao in desmontar(binario, funcao))
            if len(sequencia) >= INSTRUCOES_MINIMAS:
                ocorrencias[sequencia].setdefault(projeto, []).append(funcao)
    return [
        (len(sequencia), projetos)
        for sequencia, projetos in ocorrencias.items()
        if len(projetos) > 1
    ]


def desmontagens_incompletas(binario: Binario) -> int:
    return sum(
        sum(instrucao.size for instrucao in desmontar(binario, funcao)) < funcao.tamanho
        for funcao in binario.funcoes
    )


def ler_binarios(projetos: list[str], variantes: list[str]) -> tuple[Corpus, list[str]]:
    binarios: Corpus = {}
    erros = []
    for projeto in projetos:
        for variante in variantes:
            relativo = Path(projeto, f"{variante}.so")
            try:
                binario = carregar(CORPUS / "binarios" / relativo)
            except ErroElf as erro:
                erros.append(f"{relativo}: {erro}")
                continue
            binarios[projeto, variante] = binario
            simbolos = simbolos_de_funcao(CORPUS / "gabarito" / relativo)
            if divergentes := simbolos.keys() ^ set(binario.funcoes):
                erros.append(f"{relativo}: {len(divergentes)} fronteiras diferem dos símbolos")
            if variante == VARIANTE_PRINCIPAL and len(binario.texto) < TEXTO_MINIMO:
                erros.append(f"{relativo}: .text tem só {len(binario.texto)} bytes")
    return binarios, erros


def imprimir_codigo_comum(principais: dict[str, Binario]) -> None:
    comuns = codigo_comum(principais)
    print(f"\nFunções iguais entre projetos, com {INSTRUCOES_MINIMAS} instruções ou mais: ", end="")
    print(len(comuns))
    for tamanho, ocorrencias in comuns:
        locais = []
        for projeto, funcoes in ocorrencias.items():
            nomes = simbolos_de_funcao(CORPUS / "gabarito" / projeto / f"{VARIANTE_PRINCIPAL}.so")
            locais += [f"{projeto}:{nomes[funcao]}" for funcao in funcoes]
        print(f"  {tamanho} instruções: {' '.join(locais)}")


def main() -> int:
    projetos = [projeto.nome for projeto in ler_projetos()]
    variantes = ler_variantes()[1]
    binarios, erros = ler_binarios(projetos, [variante.nome for variante in variantes])
    if erros:
        print("\n".join(f"ERRO {erro}" for erro in erros), file=sys.stderr)
        return 1
    print(f"{len(binarios)} binários lidos ({len(projetos)} projetos, {len(variantes)} variantes)")
    print(f"{sum(len(b.funcoes) for b in binarios.values())} funções, todas iguais aos símbolos")
    print(f"{sum(map(desmontagens_incompletas, binarios.values()))} com desmontagem incompleta")

    textos = {chave: binario.texto for chave, binario in binarios.items()}
    nulas = mutacoes_nulas(textos, {v.nome: v.base for v in variantes if v.base})
    print("\nMutações nulas (.text igual ao da base):")
    for variante, afetados in nulas.items():
        print(f"  {variante:20} {len(afetados):2} de {len(projetos)}  {' '.join(afetados)}")
    if len(nulas[VARIANTE_DE_CONTROLE]) != len(projetos):
        print("ERRO a recompilação idêntica mudou o .text", file=sys.stderr)
        return 1

    principais = {projeto: binarios[projeto, VARIANTE_PRINCIPAL] for projeto in projetos}
    print(f"\n.text em {VARIANTE_PRINCIPAL}, em bytes:")
    for projeto, binario in sorted(principais.items(), key=lambda item: len(item[1].texto)):
        print(f"  {projeto:20} {len(binario.texto):7}")
    grafos = [construir_grafo(b, funcao) for b in principais.values() for funcao in b.funcoes]
    blocos = sum(len(grafo.blocos) for grafo in grafos)
    indiretos = sum(grafo.saltos_indiretos for grafo in grafos)
    print(f"\nSaltos indiretos em {VARIANTE_PRINCIPAL}: {indiretos} em {blocos} blocos")
    imprimir_codigo_comum(principais)
    return 0


if __name__ == "__main__":
    sys.exit(main())
