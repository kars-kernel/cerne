import os
import struct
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


def elf_forjado(texto: bytes, eh_frame: bytes, *, endereco: int = 0x1000, extras: int = 0) -> bytes:
    """ELF mínimo com .text, .eh_frame em 0x10000000 e `extras` seções vazias."""
    nomes = b"\0.text\0.eh_frame\0"
    inicio_da_tabela = 64 + len(texto) + len(eh_frame) + len(nomes)
    # sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size e o resto, que não é lido.
    secoes = [
        (0, 0, 0, 0, 0, 0),
        (1, 1, 6, endereco, 64, len(texto)),
        (7, 1, 2, 0x10000000, 64 + len(texto), len(eh_frame)),
        (0, 3, 0, 0, 64 + len(texto) + len(eh_frame), len(nomes)),
        *[(0, 1, 6, 0, 0, 0)] * extras,
    ]
    cabecalho = b"\x7fELF\x02\x01\x01".ljust(16, b"\0") + struct.pack(
        "<HHIQQQIHHHHHH", 3, 62, 1, 0, 0, inicio_da_tabela, 0, 64, 56, 0, 64, len(secoes), 3
    )
    tabela = b"".join(struct.pack("<IIQQQQIIQQ", *secao, 0, 0, 1, 0) for secao in secoes)
    return cabecalho + texto + eh_frame + nomes + tabela


def eh_frame_de(tamanhos: list[int]) -> bytes:
    """Funções seguidas a partir de 0x1000, com ponteiros absolutos de 64 bits."""
    cie = bytes(4) + b"\x01zR\0\x01\x78\x10\x01\x04"
    dados = struct.pack("<I", len(cie)) + cie
    endereco = 0x1000
    for tamanho in tamanhos:
        dados += struct.pack("<IIQQB", 21, len(dados) + 4, endereco, tamanho, 0)
        endereco += tamanho
    return dados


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
