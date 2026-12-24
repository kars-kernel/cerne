"""Confere o corpus compilado antes de qualquer medida.

Termina com erro se faltar binário, se as fronteiras de função divergirem dos símbolos, se
um programa for pequeno demais, se a recompilação idêntica mudar o .text ou se uma opção não
tiver o efeito esperado.
"""

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.elf.sections import SymbolTableSection

from cerne.cfg import construir_grafo
from cerne.elf import Binario, ErroElf, Funcao, carregar
from cerne.instrucoes import desmontar, e_nop, token
from construir import CORPUS, Variante, ler_recorte

VARIANTE_PRINCIPAL = "gcc-O2"
VARIANTE_DE_CONTROLE = "gcc-O2-repetida"
TEXTO_MINIMO = 4096
INSTRUCOES_MINIMAS = 20
NOP = b"\x90"

Corpus = dict[tuple[str, str], Binario]  # chave: projeto e variante
CodigoComum = tuple[int, dict[str, list[Funcao]]]


def simbolos_de_funcao(gabarito: Path) -> dict[Funcao, list[str]]:
    """Nomes de cada função; há mais de um quando o código tem sinônimos."""
    nomes: dict[Funcao, list[str]] = {}
    with gabarito.open("rb") as arquivo:
        elf = ELFFile(arquivo)
        indice_do_texto = elf.get_section_index(".text")
        tabela = elf.get_section_by_name(".symtab")
        assert isinstance(tabela, SymbolTableSection)
        for simbolo in tabela.iter_symbols():
            if simbolo["st_info"]["type"] == "STT_FUNC" and simbolo["st_shndx"] == indice_do_texto:
                funcao = Funcao(simbolo["st_value"], simbolo["st_size"])
                nomes.setdefault(funcao, []).append(simbolo.name)
    return {funcao: sorted(lista) for funcao, lista in nomes.items()}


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


def usa_r12(binario: Binario) -> bool:
    return any(
        re.search(r"\br12[dwb]?\b", instrucao.op_str)
        for funcao in binario.funcoes
        for instrucao in desmontar(binario, funcao)
    )


def so_acrescenta_nops(
    variante: Binario, base: Binario, nomes: dict[Funcao, list[str]], quantos: int
) -> bool:
    """Toda função começa com os NOPs pedidos e, sem NOP algum, é igual à da base."""

    def sem_nops(binario: Binario) -> list[list[str]]:
        return [
            [token(i) for i in desmontar(binario, funcao) if not e_nop(i)]
            for funcao in binario.funcoes
        ]

    # A parte `.cold` de uma função é alcançada por salto: não é entrada e não recebe NOP.
    entradas = [f for f in variante.funcoes if not nomes[f][0].endswith(".cold")]
    return all(
        variante.codigo(funcao).startswith(NOP * quantos) for funcao in entradas
    ) and sem_nops(variante) == sem_nops(base)


def bases_ausentes(variantes: list[Variante]) -> list[str]:
    """Variantes sem as quais as escolhidas não podem ser conferidas."""
    precisas = {VARIANTE_PRINCIPAL, VARIANTE_DE_CONTROLE, *(v.base for v in variantes if v.base)}
    return sorted(precisas - {variante.nome for variante in variantes})


def efeitos_ausentes(projeto: str, binarios: Corpus, variantes: list[Variante]) -> list[str]:
    """Variantes cuja opção não fez no binário o que o experimento supõe."""
    erros = []
    for variante in variantes:
        if variante.nome == "sem-r12" and usa_r12(binarios[projeto, variante.nome]):
            erros.append(f"{projeto}/sem-r12: ainda usa r12")
        if variante.nome.startswith("nops-"):
            assert variante.base is not None
            nomes = simbolos_de_funcao(CORPUS / "gabarito" / projeto / f"{variante.nome}.so")
            atual, base = binarios[projeto, variante.nome], binarios[projeto, variante.base]
            if not so_acrescenta_nops(atual, base, nomes, int(variante.nome.split("-")[1])):
                erros.append(f"{projeto}/{variante.nome}: difere da base em mais que NOPs")
    ordens = [binarios[projeto, v.nome].texto for v in variantes if v.familia == "ordem"]
    if len(set(ordens)) != len(ordens):
        erros.append(f"{projeto}: duas sementes deram a mesma ordem")
    return erros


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
            locais += [f"{projeto}:{nomes[funcao][0]}" for funcao in funcoes]
        print(f"  {tamanho} instruções: {' '.join(locais)}")


def main() -> int:
    _, (recorte, variantes) = ler_recorte(argparse.ArgumentParser(description=__doc__))
    projetos = [projeto.nome for projeto in recorte]
    if faltam := bases_ausentes(variantes):
        print(f"ERRO o recorte precisa também de: {' '.join(faltam)}", file=sys.stderr)
        return 1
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

    ausentes = [erro for p in projetos for erro in efeitos_ausentes(p, binarios, variantes)]
    if ausentes:
        print("\n".join(f"ERRO {erro}" for erro in ausentes), file=sys.stderr)
        return 1
    conferidas = [v.nome for v in variantes if v.nome.startswith(("sem-r12", "nops-", "ordem-"))]
    print(f"\nEfeito conferido em: {' '.join(conferidas) or 'nenhuma variante do recorte'}")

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
