import random
from collections import Counter
from itertools import combinations_with_replacement

import pytest

from cerne.elf import Binario, Funcao, carregar
from cerne.tecnicas import TECNICAS, jaccard_ponderado, ngramas_de_bytes
from conftest import compilar_em


def so_texto(texto: bytes) -> Binario:
    return Binario(texto, 0x1000, ())


@pytest.fixture(scope="module")
def binarios(tmp_path_factory: pytest.TempPathFactory) -> list[Binario]:
    pasta = tmp_path_factory.mktemp("tecnicas")
    # Laço repetido com constantes diferentes: texto grande o bastante para ssdeep e TLSH.
    fonte = "\n".join(
        f"int f{i}(int *v, int n) {{ int s = {i * 7919}; for (int j = 0; j < n; j++) "
        f"s += v[j] * {i + 3}; return s % {i + 11}; }}"
        for i in range(60)
    )
    return [
        carregar(compilar_em(pasta, opcao, fonte=fonte, nome=f"{indice}.so"))
        for indice, opcao in enumerate(["-O0", "-O2", "-O3", "-Os"])
    ]


@pytest.mark.parametrize("nome", TECNICAS)
def test_nota_de_um_binario_consigo_mesmo_e_maxima(nome: str, binarios: list[Binario]) -> None:
    for binario in binarios:
        assert TECNICAS[nome].nota(binario, binario) == 1.0


@pytest.mark.parametrize("nome", TECNICAS)
def test_nota_e_simetrica_e_fica_entre_0_e_1(nome: str, binarios: list[Binario]) -> None:
    for a, b in combinations_with_replacement(binarios, 2):
        nota = TECNICAS[nome].nota(a, b)
        assert nota is not None
        assert 0.0 <= nota <= 1.0
        assert nota == TECNICAS[nome].nota(b, a)


@pytest.mark.parametrize("nome", TECNICAS)
def test_binario_vazio_nao_e_aplicavel(nome: str) -> None:
    cheio = so_texto(random.Random(1).randbytes(5000))
    vazio = so_texto(b"")
    assert TECNICAS[nome].nota(vazio, vazio) is None
    assert TECNICAS[nome].nota(cheio, vazio) is None


def test_sha256_nao_tem_meio_termo() -> None:
    sha256 = TECNICAS["sha256"]
    assert sha256.nota(so_texto(b"abc"), so_texto(b"abc")) == 1.0
    assert sha256.nota(so_texto(b"abc"), so_texto(b"abd")) == 0.0


@pytest.mark.parametrize("nome", ["ssdeep", "tlsh"])
def test_hash_difuso_percebe_alteracao_pequena(nome: str) -> None:
    gerador = random.Random(7)
    original = gerador.randbytes(20000)
    alterado = original[:9000] + gerador.randbytes(50) + original[9000:]
    outro = gerador.randbytes(20000)
    parecido = TECNICAS[nome].nota(so_texto(original), so_texto(alterado))
    diferente = TECNICAS[nome].nota(so_texto(original), so_texto(outro))
    assert parecido is not None and diferente is not None
    assert diferente < parecido


def test_jaccard_de_ngramas_de_bytes_calculado_a_mao() -> None:
    # {ab, bc, cd} e {ab, bc, cx}: 2 em comum de 4 no total.
    assert ngramas_de_bytes(2).nota(so_texto(b"abcd"), so_texto(b"abcx")) == 0.5


def test_texto_menor_que_o_ngrama_nao_e_aplicavel() -> None:
    assert ngramas_de_bytes(4).nota(so_texto(b"abc"), so_texto(b"abc")) is None


def test_tecnicas_de_instrucao_nao_se_aplicam_sem_funcoes() -> None:
    sem_funcoes = so_texto(b"\x50\x53\x51\x52\xc3" * 100)
    assert TECNICAS["bytes"].nota(sem_funcoes, sem_funcoes) == 1.0
    assert TECNICAS["instrucoes"].nota(sem_funcoes, sem_funcoes) is None


def test_jaccard_ponderado_conta_repeticoes() -> None:
    # Mínimos sobre máximos: (1 + 0) / (3 + 1).
    assert jaccard_ponderado(Counter(a=3), Counter(a=1, b=1)) == 0.25


def test_cfg_e_a_soma_dos_rotulos_de_todas_as_funcoes() -> None:
    # push; ret  em uma função  contra  a mesma função duas vezes.
    uma = Binario(b"\x50\xc3", 0, (Funcao(0, 2),))
    duas = Binario(b"\x50\xc3" * 2, 0, (Funcao(0, 2), Funcao(2, 2)))
    assert TECNICAS["cfg"].nota(uma, duas) == 0.5


def test_so_a_variante_sem_nop_ignora_preenchimento() -> None:
    # push rax; push rbx; push rcx; push rdx; ret  contra  o mesmo com dois NOPs no meio.
    limpo, com_nops = b"\x50\x53\x51\x52\xc3", b"\x50\x53\x90\x66\x90\x51\x52\xc3"
    a, b = (Binario(codigo, 0, (Funcao(0, len(codigo)),)) for codigo in (limpo, com_nops))
    assert TECNICAS["instrucoes-sem-nop"].nota(a, b) == 1.0
    assert TECNICAS["instrucoes"].nota(a, b) == 0.0
