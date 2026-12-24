"""Notas de referência do ssdeep 2.14.1 (pacote do Debian trixie).

Cada linha de dados/ssdeep.txt é `nota hash hash`, da saída de `ssdeep -a -x`. As 45 primeiras
vêm de arquivos gerados: trechos trocados, dobro e metade do tamanho, 300 bytes. As demais vêm
de hashes escritos à mão para os casos de borda: só uma das duas assinaturas igual, repetição de
quatro caracteres, seis e sete caracteres seguidos em comum.
"""

from pathlib import Path

import pytest

from cerne.ssdeep import comparar

LINHAS = (Path(__file__).parent / "dados/ssdeep.txt").read_text().splitlines()


@pytest.mark.parametrize("linha", LINHAS)
def test_nota_igual_a_do_ssdeep_de_referencia(linha: str) -> None:
    nota, a, b = linha.split()
    assert comparar(a, b) == comparar(b, a) == int(nota)


def test_tamanhos_de_bloco_incompativeis_dao_0() -> None:
    assert comparar("3:abcdefghij:klm", "12:abcdefghij:klm") == 0
