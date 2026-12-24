import os
import subprocess
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest

Compilar = Callable[..., Path]

OPCOES_CORPUS = ("-g", "-fPIC", "-shared", "-nostdlib")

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


def compilar_em(
    pasta: Path,
    *opcoes: str,
    fonte: str = FONTE,
    compilador: str = "gcc",
    nome: str = "teste.so",
) -> Path:
    arquivo_c = pasta / "teste.c"
    arquivo_c.write_text(fonte)
    saida = pasta / nome
    subprocess.run(
        [compilador, *OPCOES_CORPUS, *opcoes, "-o", str(saida), str(arquivo_c)], check=True
    )
    return saida


@pytest.fixture(autouse=True)
def sem_variaveis_do_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rodados por um hook, os testes que usam git agiriam no repositório do hook."""
    for nome in [nome for nome in os.environ if nome.startswith("GIT_")]:
        monkeypatch.delenv(nome)


@pytest.fixture
def compilar(tmp_path: Path) -> Compilar:
    return partial(compilar_em, tmp_path)


@pytest.fixture
def sem_simbolos() -> Callable[[Path], Path]:
    def _remover(origem: Path) -> Path:
        destino = origem.with_suffix(".stripped")
        subprocess.run(["strip", "--strip-all", "-o", str(destino), str(origem)], check=True)
        return destino

    return _remover
