from pathlib import Path

import pytest

import verificar
from cerne.elf import Binario, Funcao, carregar
from conftest import Compilar
from construir import Variante

RET = b"\xc3"
NOP = b"\x90"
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


def test_recorte_precisa_da_base_e_do_controle() -> None:
    nops = Variante("nops-4", "preenchimento", "gcc", [], "gcc-O2-sem-ipa-ra")
    principal = Variante("gcc-O2", "base", "gcc", [])
    assert verificar.bases_ausentes([nops, principal]) == ["gcc-O2-repetida", "gcc-O2-sem-ipa-ra"]


def test_efeito_ausente_e_apontado_so_nas_variantes_do_recorte() -> None:
    com_r12 = binario(bytes.fromhex("41 54") + RET)
    r12 = Variante("sem-r12", "registradores", "gcc", [], "gcc-O2")
    ordens = [Variante(f"ordem-{i}", "ordem", "gcc", [], "gcc-O2-lld") for i in (1, 2)]
    binarios = {("a", v.nome): com_r12 for v in (r12, *ordens)}
    assert verificar.efeitos_ausentes("a", binarios, []) == []
    assert verificar.efeitos_ausentes("a", binarios, [r12]) == ["a/sem-r12: ainda usa r12"]
    assert verificar.efeitos_ausentes("a", binarios, ordens) == [
        "a: duas sementes deram a mesma ordem"
    ]


def test_simbolos_dao_nome_as_funcoes_do_eh_frame(compilar: Compilar) -> None:
    caminho: Path = compilar("-O2")
    simbolos = verificar.simbolos_de_funcao(caminho)
    assert set(simbolos) == set(carregar(caminho).funcoes)
    assert sorted(simbolos.values()) == [["chama"], ["interna"], ["maior"], ["soma"]]


def test_simbolos_guardam_todos_os_nomes_do_endereco(compilar: Compilar) -> None:
    fonte = """
    int primeira(int x) { return x + 1; }
    int segunda(int) __attribute__((alias("primeira")));
    """
    simbolos = verificar.simbolos_de_funcao(compilar("-O2", fonte=fonte))
    assert list(simbolos.values()) == [["primeira", "segunda"]]


def test_conta_funcoes_que_nao_desmontam_ate_o_fim() -> None:
    # A segunda para no 0xea, que não existe em 64 bits.
    assert verificar.desmontagens_incompletas(binario(PUSH_RAX + RET, PUSH_RAX + b"\xea")) == 1


@pytest.mark.parametrize("codigo", ["41 54", "45 89 e4", "4d 8b 24 24", "4b 8d 04 20", "41 88 c4"])
def test_r12_e_achado_em_qualquer_tamanho_e_posicao(codigo: str) -> None:
    # push r12; mov r12d, r12d; mov r12, [r12]; lea rax, [r8+r12]; mov r12b, al
    assert verificar.usa_r12(binario(bytes.fromhex(codigo) + RET))


def test_r12_ausente() -> None:
    # push r13; mov rax, [rbx+0x12]
    assert not verificar.usa_r12(binario(bytes.fromhex("41 55 48 8b 43 12") + RET))


def test_nops_de_entrada_sao_a_unica_diferenca() -> None:
    base = binario(PUSH_RAX + RET, XOR_EAX + RET)
    nomes = {Funcao(0x1000, 4): ["f"], Funcao(0x1004, 3): ["f.cold"]}
    # A parte fria não é entrada de função e não recebe NOP.
    certa = binario(NOP * 2 + PUSH_RAX + RET, XOR_EAX + RET)
    assert verificar.so_acrescenta_nops(certa, base, nomes, 2)

    sem_nops = binario(PUSH_RAX + RET + NOP * 2, XOR_EAX + RET)
    assert not verificar.so_acrescenta_nops(sem_nops, base, nomes, 2)
    a_menos = binario(NOP + PUSH_RAX + NOP + RET, XOR_EAX + RET)
    assert not verificar.so_acrescenta_nops(a_menos, base, nomes, 2)
    outro_codigo = binario(NOP * 2 + XOR_EAX, XOR_EAX + RET)
    assert not verificar.so_acrescenta_nops(outro_codigo, base, nomes, 2)
