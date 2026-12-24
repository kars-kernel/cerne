"""Grafo de fluxo de controle por função e rótulos de Weisfeiler-Lehman."""

import hashlib
from collections import Counter
from dataclasses import dataclass

from capstone import CsInsn
from capstone.x86 import (
    X86_GRP_BRANCH_RELATIVE,
    X86_GRP_CALL,
    X86_GRP_JUMP,
    X86_GRP_RET,
    X86_INS_HLT,
    X86_INS_JMP,
    X86_INS_UD2,
    X86_OP_IMM,
)

from cerne.elf import Binario, Funcao
from cerne.instrucoes import desmontar, e_nop

# Acima disto a contagem exata separaria blocos por detalhe, não por forma.
LIMITE_DO_ROTULO = 3


@dataclass(frozen=True)
class Bloco:
    sucessores: tuple[int, ...]
    chamadas: int


@dataclass(frozen=True)
class Grafo:
    blocos: dict[int, Bloco]  # chave: endereço da primeira instrução
    saltos_indiretos: int  # destinos desconhecidos, em geral tabelas de switch


def construir_grafo(binario: Binario, funcao: Funcao) -> Grafo:
    instrucoes = desmontar(binario, funcao)
    if not instrucoes:
        return Grafo({}, 0)
    enderecos = {instrucao.address for instrucao in instrucoes}

    inicios = {funcao.endereco}
    for instrucao in instrucoes:
        if _encerra_bloco(instrucao):
            inicios.add(instrucao.address + instrucao.size)
            inicios.update(_alvo(instrucao))
    # Alvo fora da função, ou no meio de uma instrução, é saída e não bloco.
    inicios &= enderecos

    blocos: dict[int, Bloco] = {}
    so_de_nop = set()
    saltos_indiretos = 0
    inicio, chamadas, ha_codigo = funcao.endereco, 0, False
    for instrucao in instrucoes:
        ha_codigo = ha_codigo or not e_nop(instrucao)
        chamadas += instrucao.group(X86_GRP_CALL)
        seguinte = instrucao.address + instrucao.size
        if not _encerra_bloco(instrucao) and seguinte in enderecos and seguinte not in inicios:
            continue
        saltos_indiretos += _e_salto(instrucao) and not _alvo(instrucao)
        sucessores = _alvo(instrucao)
        if not _interrompe_o_fluxo(instrucao):
            sucessores.add(seguinte)
        blocos[inicio] = Bloco(tuple(sorted(sucessores & inicios)), chamadas)
        if not ha_codigo:
            so_de_nop.add(inicio)
        inicio, chamadas, ha_codigo = seguinte, 0, False
    return Grafo(_sem_blocos_de_nop(blocos, so_de_nop), saltos_indiretos)


def _sem_blocos_de_nop(blocos: dict[int, Bloco], so_de_nop: set[int]) -> dict[int, Bloco]:
    """Remove o preenchimento, ligando quem chegava nele ao bloco seguinte.

    Sem isso, os NOPs que o compilador põe entre um `jmp` e um laço alinhado viram um bloco
    que ninguém executa com uma aresta para o laço.
    """
    destino: dict[int, int] = {}
    # Um bloco só de NOP não salta: seu sucessor é sempre o endereço seguinte. Por isso não
    # há ciclo entre eles, e de trás para a frente o destino do sucessor já está resolvido.
    for inicio in sorted(so_de_nop, reverse=True):
        if blocos[inicio].sucessores:
            [seguinte] = blocos[inicio].sucessores
            destino[inicio] = destino.get(seguinte, seguinte)
    return {
        inicio: Bloco(
            tuple(sorted({destino.get(sucessor, sucessor) for sucessor in bloco.sucessores})),
            bloco.chamadas,
        )
        for inicio, bloco in blocos.items()
        if inicio not in destino
    }


def _e_salto(instrucao: CsInsn) -> bool:
    # O capstone deixa a família `loop` fora de X86_GRP_JUMP.
    return not instrucao.group(X86_GRP_CALL) and (
        instrucao.group(X86_GRP_JUMP) or instrucao.group(X86_GRP_BRANCH_RELATIVE)
    )


def _interrompe_o_fluxo(instrucao: CsInsn) -> bool:
    return instrucao.group(X86_GRP_RET) or instrucao.id in (
        X86_INS_JMP,
        X86_INS_UD2,
        X86_INS_HLT,
    )


def _encerra_bloco(instrucao: CsInsn) -> bool:
    return _e_salto(instrucao) or _interrompe_o_fluxo(instrucao)


def _alvo(instrucao: CsInsn) -> set[int]:
    if _e_salto(instrucao) and instrucao.operands[0].type == X86_OP_IMM:
        return {instrucao.operands[0].imm}
    return set()


def rotulos(grafo: Grafo, rodadas: int) -> Counter[str]:
    """Rótulos dos blocos após as rodadas de Weisfeiler-Lehman.

    O rótulo inicial não usa nenhuma instrução. Cada rodada resume o bloco com seus vizinhos,
    então depois de k rodadas o rótulo descreve a vizinhança até a distância k.
    """
    predecessores: dict[int, list[int]] = {inicio: [] for inicio in grafo.blocos}
    for inicio, bloco in grafo.blocos.items():
        for sucessor in bloco.sucessores:
            predecessores[sucessor].append(inicio)

    atuais = {
        inicio: ",".join(
            str(min(valor, LIMITE_DO_ROTULO))
            for valor in (len(predecessores[inicio]), len(bloco.sucessores), bloco.chamadas)
        )
        for inicio, bloco in grafo.blocos.items()
    }
    for _ in range(rodadas):
        atuais = {
            inicio: _resumir(
                atuais[inicio],
                sorted(atuais[sucessor] for sucessor in bloco.sucessores),
                sorted(atuais[predecessor] for predecessor in predecessores[inicio]),
            )
            for inicio, bloco in grafo.blocos.items()
        }
    return Counter(atuais.values())


def _resumir(proprio: str, sucessores: list[str], predecessores: list[str]) -> str:
    texto = "|".join([proprio, ";".join(sucessores), ";".join(predecessores)])
    # O hash() do Python muda a cada processo para str; o resultado precisa ser reproduzível.
    return hashlib.blake2b(texto.encode(), digest_size=8).hexdigest()
