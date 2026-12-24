"""Grafos esperados tirados à mão de dados/grafos.objdump, não da saída do código.

A listagem veio do contêiner de referência (gcc 14.2):
    gcc -O1 -fPIC -c grafos.c && objdump -d -M intel grafos.o
"""

import re
from collections import Counter
from pathlib import Path

import pytest

from cerne.cfg import Bloco, Grafo, construir_grafo, rotulos
from cerne.elf import Binario, Funcao

LISTAGEM = Path(__file__).parent / "dados/grafos.objdump"


def ler_listagem() -> tuple[Binario, dict[str, Funcao]]:
    texto = b""
    inicios: dict[str, int] = {}
    for linha in LISTAGEM.read_text().splitlines():
        if cabecalho := re.fullmatch(r"([0-9a-f]+) <(\w+)>:", linha):
            inicios[cabecalho[2]] = int(cabecalho[1], 16)
        elif instrucao := re.match(r" +([0-9a-f]+):\t((?:[0-9a-f]{2} )+)", linha):
            assert int(instrucao[1], 16) == len(texto)
            texto += bytes.fromhex(instrucao[2])
    fins = [*list(inicios.values())[1:], len(texto)]
    funcoes = {
        nome: Funcao(inicio, fim - inicio)
        for (nome, inicio), fim in zip(inicios.items(), fins, strict=True)
    }
    return Binario(texto, 0, tuple(funcoes.values())), funcoes


ESPERADOS = {
    # Duas chamadas e nenhum salto: call não encerra bloco.
    "sequencia": Grafo({0x00: Bloco((), chamadas=2)}, saltos_indiretos=0),
    # jg 28 em 0x22; os dois lados terminam no próprio ret.
    "se": Grafo(
        {
            0x1F: Bloco((0x24, 0x28), chamadas=0),
            0x24: Bloco((), chamadas=0),
            0x28: Bloco((), chamadas=1),
        },
        saltos_indiretos=0,
    ),
    # jle 5e em 0x3b, jne 50 em 0x59 (a volta do laço) e jmp 5b em 0x63.
    "laco": Grafo(
        {
            0x39: Bloco((0x3D, 0x5E), chamadas=0),
            0x3D: Bloco((0x50,), chamadas=0),
            0x50: Bloco((0x50, 0x5B), chamadas=0),
            0x5B: Bloco((), chamadas=0),
            0x5E: Bloco((0x5B,), chamadas=0),
        },
        saltos_indiretos=0,
    ),
    # jmp rax em 0x7e lê a tabela do switch: o bloco 6a fica sem sucessores.
    "escolha": Grafo(
        {
            0x65: Bloco((0x6A, 0xCB), chamadas=0),
            0x6A: Bloco((), chamadas=0),
            0x80: Bloco((0x8A,), chamadas=1),
            0x8A: Bloco((), chamadas=0),
            0x8F: Bloco((0x8A,), chamadas=1),
            0x9E: Bloco((0x8A,), chamadas=1),
            0xAD: Bloco((0x8A,), chamadas=1),
            0xBC: Bloco((0x8A,), chamadas=1),
            0xCB: Bloco((), chamadas=0),
        },
        saltos_indiretos=1,
    ),
    # jg dc em 0xd9; a recursão é um call, portanto não é aresta.
    "fatorial": Grafo(
        {
            0xD1: Bloco((0xDB, 0xDC), chamadas=0),
            0xDB: Bloco((), chamadas=0),
            0xDC: Bloco((), chamadas=1),
        },
        saltos_indiretos=0,
    ),
}


@pytest.mark.parametrize("nome", ESPERADOS)
def test_grafo_igual_ao_derivado_do_objdump(nome: str) -> None:
    binario, funcoes = ler_listagem()
    assert construir_grafo(binario, funcoes[nome]) == ESPERADOS[nome]


def grafo_de(codigo: str) -> Grafo:
    texto = bytes.fromhex(codigo)
    return construir_grafo(Binario(texto, 0x1000, ()), Funcao(0x1000, len(texto)))


@pytest.mark.parametrize(
    ("codigo", "sucessores"),
    [
        ("75 7f c3", (0x1002,)),  # jne para depois do fim: sobra só a continuação
        ("eb 7f", ()),  # jmp para outra função (chamada de cauda)
        ("75 01 b8 00 00 00 00 c3", (0x1002,)),  # jne para o meio do mov
        ("e2 fe c3", (0x1000, 0x1002)),  # loop, que o capstone não põe no grupo de saltos
        ("e8 00 00 00 00", ()),  # função que termina em chamada sem retorno
    ],
)
def test_sucessores_do_primeiro_bloco(codigo: str, sucessores: tuple[int, ...]) -> None:
    assert grafo_de(codigo).blocos[0x1000].sucessores == sucessores


@pytest.mark.parametrize("codigo", ["75 02 0f 0b c3", "75 02 90 f4 c3"])
def test_ud2_e_hlt_nao_continuam_no_bloco_seguinte(codigo: str) -> None:
    # jne 1004; ud2 (ou nop; hlt); ret
    blocos = grafo_de(codigo).blocos
    assert blocos[0x1000].sucessores == (0x1002, 0x1004)
    assert blocos[0x1002].sucessores == ()


def forma(codigo: str) -> dict[int, tuple[tuple[int, ...], int]]:
    """O grafo com os blocos numerados em ordem, para comparar códigos de tamanhos diferentes."""
    blocos = grafo_de(codigo).blocos
    numero = {inicio: i for i, inicio in enumerate(sorted(blocos))}
    return {
        numero[inicio]: (tuple(numero[s] for s in bloco.sucessores), bloco.chamadas)
        for inicio, bloco in blocos.items()
    }


@pytest.mark.parametrize(
    ("sem_nop", "com_nop"),
    [
        # xor; jmp condição; [preenchimento]; laço: add; condição: cmp; jl laço; ret
        (
            "31 c0 eb 03 83 c0 01 39 f8 7c f9 c3",
            "31 c0 eb 08 0f 1f 44 00 00 83 c0 01 39 f8 7c f9 c3",
        ),
        # je fim; [nop alcançado por quem não salta]; fim: ret
        ("74 00 c3", "74 02 66 90 c3"),
        # [nop na entrada]; laço: add; jmp laço
        ("83 c0 01 eb fb", "90 83 c0 01 eb fb"),
        # jne b; [a: nop]; [b: nop]; c: ret; jmp c
        ("75 00 c3 eb fd", "75 01 90 90 c3 eb fd"),
    ],
)
def test_bloco_so_de_nop_nao_muda_o_grafo(sem_nop: str, com_nop: str) -> None:
    assert forma(sem_nop) == forma(com_nop)


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("90 eb fd", {0: ((0,), 0)}),  # nop; jmp para o nop: laço vazio
        ("90 66 90", {0: ((), 0)}),  # função inteira de nop
        ("74 01 c3 90", {0: ((1, 2), 0), 1: ((), 0), 2: ((), 0)}),  # nop no fim, sem sucessor
    ],
)
def test_nop_em_ciclo_ou_sem_sucessor_continua_no_grafo(
    codigo: str, esperado: dict[int, tuple[tuple[int, ...], int]]
) -> None:
    assert forma(codigo) == esperado


def test_funcao_que_nao_desmonta_tem_grafo_vazio() -> None:
    grafo = grafo_de("ea c3")
    assert grafo == Grafo({}, saltos_indiretos=0)
    assert rotulos(grafo, 2) == Counter()


def test_rotulo_inicial_usa_so_graus_e_chamadas() -> None:
    # Diamante contra diamante: mesma forma em endereços diferentes.
    a = Grafo({0: Bloco((1, 2), 0), 1: Bloco((3,), 1), 2: Bloco((3,), 0), 3: Bloco((), 0)}, 0)
    b = Grafo({9: Bloco((7, 8), 0), 7: Bloco((5,), 0), 8: Bloco((5,), 1), 5: Bloco((), 0)}, 0)
    for rodadas in (0, 1, 2):
        assert rotulos(a, rodadas) == rotulos(b, rodadas)


def test_graus_e_chamadas_sao_limitados_a_3() -> None:
    def estrela(entradas: int) -> Grafo:
        folhas = {i: Bloco((0,), 0) for i in range(1, entradas + 1)}
        return Grafo({0: Bloco((), chamadas=entradas), **folhas}, 0)

    centro_3 = set(rotulos(estrela(3), 0))
    assert set(rotulos(estrela(9), 0)) == centro_3
    assert set(rotulos(estrela(2), 0)) != centro_3


def test_segunda_rodada_enxerga_vizinho_do_vizinho() -> None:
    def cadeia(*chamadas: int) -> Grafo:
        ultimo = len(chamadas) - 1
        return Grafo(
            {i: Bloco((i + 1,) if i < ultimo else (), c) for i, c in enumerate(chamadas)}, 0
        )

    # Os rótulos iniciais são os mesmos; só a posição do bloco com chamada muda.
    a, b = cadeia(0, 1, 0, 0, 0, 0, 0), cadeia(0, 0, 0, 1, 0, 0, 0)
    assert rotulos(a, 0) == rotulos(b, 0)
    assert rotulos(a, 1) != rotulos(b, 1)
    meio, desvio = cadeia(0, 0, 0, 1, 0, 0, 0, 0, 0, 0), cadeia(0, 0, 0, 0, 1, 0, 0, 0, 0, 0)
    assert rotulos(meio, 1) == rotulos(desvio, 1)
    assert rotulos(meio, 3) != rotulos(desvio, 3)


def test_rotulo_distingue_a_direcao_da_aresta() -> None:
    bifurca = Grafo({0: Bloco((1, 2), 0), 1: Bloco((), 0), 2: Bloco((), 0)}, 0)
    junta = Grafo({0: Bloco((2,), 0), 1: Bloco((2,), 0), 2: Bloco((), 0)}, 0)
    assert rotulos(bifurca, 1) != rotulos(junta, 1)


def test_rotulo_enxerga_sucessor_e_predecessor() -> None:
    def par(chamadas_do_primeiro: int, chamadas_do_segundo: int) -> Grafo:
        return Grafo({0: Bloco((1,), chamadas_do_primeiro), 1: Bloco((), chamadas_do_segundo)}, 0)

    # Mudar um bloco tem de mudar também o rótulo do outro: nenhum sobra em comum.
    base = rotulos(par(0, 0), 1)
    assert not base & rotulos(par(0, 1), 1)
    assert not base & rotulos(par(1, 0), 1)


def test_rotulos_nao_dependem_do_processo() -> None:
    # Valor de fora do Python: printf '0,0,2||' | b2sum -l 64
    grafo = Grafo({0: Bloco((), 2)}, 0)
    assert rotulos(grafo, 1) == Counter({"3a06bbf6a367e34b": 1})
