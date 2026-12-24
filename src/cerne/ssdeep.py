"""Comparação de hashes ssdeep com a mesma nota do programa de referência.

O ppdeep calcula o hash certo, mas na comparação cobra 1 por caractere trocado; o ssdeep
cobra 2 (uma remoção e uma inserção). Com isso o ppdeep dá notas maiores: 91 em vez de 82
em um dos casos conferidos com o ssdeep 2.14.1.
"""

import re

JANELA = 7
TAMANHO_DA_ASSINATURA = 64
BLOCO_MINIMO = 3


def comparar(a: str, b: str) -> int:
    """Nota de 0 a 100 entre dois hashes no formato `bloco:assinatura:assinatura`."""
    partes_a, partes_b = _assinaturas(a), _assinaturas(b)
    if min(partes_a) == min(partes_b) and partes_a[min(partes_a)] == partes_b[min(partes_b)]:
        return 100
    # Só são comparáveis assinaturas feitas com o mesmo tamanho de bloco.
    comuns = partes_a.keys() & partes_b.keys()
    return max((_nota(partes_a[bloco], partes_b[bloco], bloco) for bloco in comuns), default=0)


def _assinaturas(hash_ssdeep: str) -> dict[int, str]:
    bloco, simples, dobro = hash_ssdeep.split(":")
    return {int(bloco): _encurtar(simples), 2 * int(bloco): _encurtar(dobro)}


def _encurtar(assinatura: str) -> str:
    # Repetições longas vêm de trechos sem informação, como zeros.
    return re.sub(r"(.)\1{3,}", r"\1\1\1", assinatura)


def _nota(a: str, b: str, bloco: int) -> int:
    janelas_a, janelas_b = (
        {assinatura[i : i + JANELA] for i in range(len(assinatura) - JANELA + 1)}
        for assinatura in (a, b)
    )
    if janelas_a.isdisjoint(janelas_b):
        return 0
    distancia = len(a) + len(b) - 2 * _maior_subsequencia_comum(a, b)
    # As duas divisões inteiras são do algoritmo original e afetam o arredondamento.
    proporcao = distancia * TAMANHO_DA_ASSINATURA // (len(a) + len(b))
    nota = 100 - 100 * proporcao // TAMANHO_DA_ASSINATURA
    # Bloco pequeno significa arquivo pequeno, em que coincidir é mais fácil.
    return min(nota, bloco // BLOCO_MINIMO * min(len(a), len(b)))


def _maior_subsequencia_comum(a: str, b: str) -> int:
    linha = [0] * (len(b) + 1)
    for caractere in a:
        anterior = linha
        linha = [0]
        for j, outro in enumerate(b):
            linha.append(anterior[j] + 1 if caractere == outro else max(anterior[j + 1], linha[j]))
    return linha[-1]
