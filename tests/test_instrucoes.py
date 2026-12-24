from collections import Counter

import pytest

from cerne import instrucoes
from cerne.elf import Binario, ErroElf, Funcao
from cerne.instrucoes import desmontar, e_nop, ngramas, token


def binario(*codigos: str) -> Binario:
    """Um binário com uma função por sequência de bytes em hexadecimal."""
    funcoes, texto = [], b""
    for codigo in codigos:
        conteudo = bytes.fromhex(codigo)
        funcoes.append(Funcao(0x1000 + len(texto), len(conteudo)))
        texto += conteudo
    return Binario(texto, 0x1000, tuple(funcoes))


def tokens(codigo: str) -> list[str]:
    alvo = binario(codigo)
    return [token(instrucao) for instrucao in desmontar(alvo, alvo.funcoes[0])]


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("48 89 e5", "mov r64 r64"),  # mov rbp, rsp
        ("41 89 c4", "mov r32 r32"),  # mov r12d, eax
        ("48 8b 45 f8", "mov r64 m64"),  # mov rax, [rbp-8]
        ("c6 45 ff 01", "mov m8 i8"),  # mov byte [rbp-1], 1
        ("48 83 c0 01", "add r64 i64"),  # add rax, 1 (imediato de 1 byte)
        ("48 05 e8 03 00 00", "add r64 i64"),  # add rax, 1000 (imediato de 4 bytes)
        ("48 8d 05 7b 00 00 00", "lea r64 m64"),  # lea rax, [rip+0x7b]
        ("74 05", "je i64"),  # salto curto
        ("0f 84 05 00 00 00", "je i64"),  # salto longo
        ("0f 28 c1", "movaps r128 r128"),  # movaps xmm0, xmm1
        ("c5 fc 58 c1", "vaddps r256 r256 r256"),  # vaddps ymm0, ymm0, ymm1
        ("f3 48 a5", "rep movsq m64 m64"),
        ("c3", "ret"),
    ],
)
def test_token_guarda_mnemonico_tipo_e_tamanho(codigo: str, esperado: str) -> None:
    assert tokens(codigo) == [esperado]


def test_token_ignora_registrador_imediato_e_endereco() -> None:
    # mov rax,[rbx+8]; add eax,1; call +0  contra  mov r12,[rsp+64]; add ecx,99; call +256
    assert tokens("48 8b 43 08  83 c0 01  e8 00 00 00 00") == tokens(
        "4c 8b 64 24 40  83 c1 63  e8 00 01 00 00"
    )


@pytest.mark.parametrize(
    "codigo", ["90", "66 90", "0f 1f 00", "0f 1f 44 00 00", "66 2e 0f 1f 84 00 00 00 00 00"]
)
def test_nop_de_qualquer_tamanho_e_reconhecido(codigo: str) -> None:
    alvo = binario(codigo)
    assert [e_nop(instrucao) for instrucao in desmontar(alvo, alvo.funcoes[0])] == [True]


def test_ngramas_contam_repeticoes_e_nao_cruzam_funcoes() -> None:
    # push rax; push rbx; push rcx; ret  e  push rax; ret
    alvo = binario("50 53 51 c3", "50 c3")
    push, ret = "push r64", "ret"
    assert ngramas(alvo, 2, com_nop=True) == Counter({(push, push): 2, (push, ret): 2})


def test_nop_no_meio_so_quebra_ngrama_quando_e_mantido() -> None:
    limpo, com_nops = binario("50 53 c3"), binario("50 90 53 66 90 c3")
    assert ngramas(limpo, 2, com_nop=False) == ngramas(com_nops, 2, com_nop=False)
    assert ngramas(limpo, 2, com_nop=True) != ngramas(com_nops, 2, com_nop=True)


def test_funcao_menor_que_n_nao_contribui() -> None:
    assert ngramas(binario("50 c3", "50 53 c3"), 3, com_nop=True).total() == 1


def test_desmontagem_para_no_primeiro_byte_invalido() -> None:
    # push rax; ljmp com ponteiro imediato, que não existe em 64 bits; ret
    alvo = binario("50 ea c3")
    assert [i.mnemonic for i in desmontar(alvo, alvo.funcoes[0])] == ["push"]


def test_teto_de_instrucoes_por_funcao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(instrucoes, "INSTRUCOES_MAXIMAS_POR_FUNCAO", 3)
    aceita, recusada = binario("90 90 c3"), binario("90 90 90 c3")
    assert len(desmontar(aceita, aceita.funcoes[0])) == 3
    with pytest.raises(ErroElf, match="0x1000"):
        desmontar(recusada, recusada.funcoes[0])
