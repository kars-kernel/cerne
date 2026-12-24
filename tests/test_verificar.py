from pathlib import Path

import verificar
from cerne.elf import Binario, Funcao, carregar
from conftest import Compilar

RET = b"\xc3"
PUSH_RAX = b"\x50"
XOR_EAX = b"\x31\xc0"
XOR_ECX = b"\x31\xc9"


def binario(*codigos: bytes) -> Binario:
    funcoes, endereco = [], 0x1000
    for codigo in codigos:
        funcoes.append(Funcao(endereco, len(codigo)))
        endereco += len(codigo)
    return Binario(b"".join(codigos), 0x1000, tuple(funcoes))


def test_funcao_com_os_mesmos_mnemonicos_em_dois_projetos_e_codigo_comum() -> None:
    # Registradores diferentes: a cópia compilada em outro contexto troca a alocação.
    a = binario(PUSH_RAX + RET, XOR_EAX * 20 + RET)
    b = binario(XOR_ECX * 20 + RET)
    assert verificar.codigo_comum({"a": a, "b": b}) == [
        (21, {"a": [Funcao(0x1002, 41)], "b": [Funcao(0x1000, 41)]})
    ]


def test_funcao_curta_ou_repetida_no_mesmo_projeto_nao_conta() -> None:
    curta = XOR_EAX * 18 + RET
    longa = XOR_EAX * 30 + RET
    assert verificar.codigo_comum({"a": binario(curta, longa, longa), "b": binario(curta)}) == []


def test_mutacao_nula_compara_com_a_base_da_variante() -> None:
    textos = {
        ("a", "gcc-O2"): b"1",
        ("a", "gcc-O2-lld"): b"2",
        ("a", "gcc-O3"): b"1",
        ("a", "ordem-1"): b"1",
        ("b", "gcc-O2"): b"1",
        ("b", "gcc-O2-lld"): b"2",
        ("b", "gcc-O3"): b"3",
        ("b", "ordem-1"): b"2",
    }
    bases = {"gcc-O3": "gcc-O2", "ordem-1": "gcc-O2-lld"}
    assert verificar.mutacoes_nulas(textos, bases) == {"gcc-O3": ["a"], "ordem-1": ["b"]}


def test_simbolos_dao_nome_as_funcoes_do_eh_frame(compilar: Compilar) -> None:
    caminho: Path = compilar("-O2")
    simbolos = verificar.simbolos_de_funcao(caminho)
    assert set(simbolos) == set(carregar(caminho).funcoes)
    assert set(simbolos.values()) == {"soma", "maior", "interna", "chama"}


def test_conta_funcoes_que_nao_desmontam_ate_o_fim() -> None:
    # A segunda para no 0xea, que não existe em 64 bits.
    assert verificar.desmontagens_incompletas(binario(PUSH_RAX + RET, PUSH_RAX + b"\xea")) == 1
