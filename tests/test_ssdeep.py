"""Notas de referência do ssdeep 2.14.1 (pacote do Debian trixie).

Cada linha de dados/ssdeep.txt é `nota hash hash`, da saída de `ssdeep -a -x` sobre arquivos
gerados: trechos trocados, arquivo com o dobro e com a metade do tamanho, 300 bytes.
"""

from pathlib import Path

import pytest

from cerne.ssdeep import comparar

LINHAS = (Path(__file__).parent / "dados/ssdeep.txt").read_text().splitlines()


@pytest.mark.parametrize("linha", LINHAS)
def test_nota_igual_a_do_ssdeep_de_referencia(linha: str) -> None:
    nota, a, b = linha.split()
    assert comparar(a, b) == comparar(b, a) == int(nota)


def test_hash_identico_da_100_mesmo_curto() -> None:
    assert comparar("3:abc:de", "3:abc:de") == 100


def test_tamanhos_de_bloco_incompativeis_dao_0() -> None:
    assert comparar("3:abcdefghij:klm", "12:abcdefghij:klm") == 0


def test_repeticao_longa_e_reduzida_a_tres_caracteres() -> None:
    assert comparar("96:AAAAAAAAbcdefghij:x", "96:AAAbcdefghij:y") == 100
