import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

Compilar = Callable[..., Path]

OPCOES_CORPUS = ("-g", "-fPIC", "-shared", "-nostartfiles")

FONTE = """
#include <stddef.h>

int tabela[16];

int soma(const int *v, size_t n) {
    int total = 0;
    for (size_t i = 0; i < n; i++) total += v[i];
    return total;
}

int maior(int a, int b) { return a > b ? a : b; }

__attribute__((noinline)) static int interna(int x) { return x * 7 + tabela[x & 15]; }

int chama(int x) { return interna(x) + maior(x, 3); }
"""


@pytest.fixture
def compilar(tmp_path: Path) -> Compilar:
    def _compilar(
        *opcoes: str, fonte: str = FONTE, compilador: str = "gcc", nome: str = "teste.so"
    ) -> Path:
        arquivo_c = tmp_path / "teste.c"
        arquivo_c.write_text(fonte)
        saida = tmp_path / nome
        subprocess.run(
            [compilador, *OPCOES_CORPUS, *opcoes, "-o", str(saida), str(arquivo_c)], check=True
        )
        return saida

    return _compilar


@pytest.fixture
def sem_simbolos() -> Callable[[Path], Path]:
    def _remover(origem: Path) -> Path:
        destino = origem.with_suffix(".stripped")
        subprocess.run(["strip", "--strip-all", "-o", str(destino), str(origem)], check=True)
        return destino

    return _remover
