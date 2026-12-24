"""Desmontagem e normalização de instruções."""

from collections import Counter

from capstone import CS_ARCH_X86, CS_MODE_64, Cs, CsInsn
from capstone.x86 import X86_INS_NOP, X86_OP_IMM, X86_OP_MEM, X86_OP_REG

from cerne.elf import Binario, ErroElf, Funcao

# O capstone aloca todas as instruções da função de uma vez, cerca de 5 KB cada.
INSTRUCOES_MAXIMAS_POR_FUNCAO = 100_000

TIPO_DE_OPERANDO = {X86_OP_REG: "r", X86_OP_IMM: "i", X86_OP_MEM: "m"}

_desmontador = Cs(CS_ARCH_X86, CS_MODE_64)
_desmontador.detail = True


def desmontar(binario: Binario, funcao: Funcao) -> list[CsInsn]:
    """Desmontagem linear; para no primeiro byte que não forma instrução."""
    instrucoes = list(
        _desmontador.disasm(
            binario.codigo(funcao), funcao.endereco, INSTRUCOES_MAXIMAS_POR_FUNCAO + 1
        )
    )
    if len(instrucoes) > INSTRUCOES_MAXIMAS_POR_FUNCAO:
        raise ErroElf(
            f"função em {funcao.endereco:#x} passa de {INSTRUCOES_MAXIMAS_POR_FUNCAO} instruções"
        )
    return instrucoes


def e_nop(instrucao: CsInsn) -> bool:
    return bool(instrucao.id == X86_INS_NOP)


def token(instrucao: CsInsn) -> str:
    """`mov rax, [rbx+8]` vira `mov r64 m64`: sem registrador, imediato nem endereço.

    O tamanho do imediato é o da operação, não o da codificação, então `add rax, 1` e
    `add rax, 1000` dão o mesmo token.
    """
    operandos = (f"{TIPO_DE_OPERANDO[op.type]}{op.size * 8}" for op in instrucao.operands)
    return " ".join([instrucao.mnemonic, *operandos])


def ngramas(binario: Binario, n: int, *, com_nop: bool) -> Counter[tuple[str, ...]]:
    """Multiconjunto dos n-gramas de tokens, sem juntar o fim de uma função à seguinte."""
    contagem: Counter[tuple[str, ...]] = Counter()
    for funcao in binario.funcoes:
        tokens = [token(i) for i in desmontar(binario, funcao) if com_nop or not e_nop(i)]
        contagem.update(tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1))
    return contagem
