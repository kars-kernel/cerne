import contextlib
import io
import os
import struct
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from elftools.elf.elffile import ELFFile
from elftools.elf.sections import SymbolTableSection

from cerne import elf
from cerne.elf import Binario, ErroElf, Funcao, carregar
from conftest import Compilar

# Posições dos campos alterados nos testes, segundo elf(5).
EI_CLASS, EI_DATA = 4, 5
E_TYPE, E_MACHINE, E_SHOFF, E_SHENTSIZE, E_SHNUM, E_SHSTRNDX = 16, 18, 40, 58, 60, 62
SH_NAME, SH_TYPE, SH_ADDR, SH_OFFSET, SH_SIZE = 0, 4, 16, 24, 32

Bytes = bytes | bytearray
CarregarBytes = Callable[[Bytes], Binario]


def simbolos_de_funcao(caminho: Path) -> set[Funcao]:
    with caminho.open("rb") as arquivo:
        leitor = ELFFile(arquivo)
        indice_texto = leitor.get_section_index(".text")
        simbolos = leitor.get_section_by_name(".symtab")
        assert isinstance(simbolos, SymbolTableSection)
        return {
            Funcao(s["st_value"], s["st_size"])
            for s in simbolos.iter_symbols()
            if s["st_info"]["type"] == "STT_FUNC" and s["st_shndx"] == indice_texto
        }


def cabecalho(dados: Bytes, secao: str) -> int:
    """Posição, no arquivo, do cabeçalho da seção."""
    leitor = ELFFile(io.BytesIO(dados))
    indice = leitor.get_section_index(secao)
    assert indice is not None
    return int(leitor["e_shoff"] + indice * leitor["e_shentsize"])


def u32(dados: Bytes, posicao: int) -> int:
    return int(struct.unpack_from("<I", dados, posicao)[0])


def u64(dados: Bytes, posicao: int) -> int:
    return int(struct.unpack_from("<Q", dados, posicao)[0])


def primeiro_fde(dados: Bytes) -> int:
    """Posição, no arquivo, do primeiro FDE: vem logo depois do único CIE."""
    cie = u64(dados, cabecalho(dados, ".eh_frame") + SH_OFFSET)
    return cie + 4 + u32(dados, cie)


@pytest.fixture
def valido(compilar: Compilar) -> bytearray:
    return bytearray(compilar("-O2").read_bytes())


@pytest.fixture
def carregar_bytes(tmp_path: Path) -> CarregarBytes:
    def _carregar(dados: Bytes) -> Binario:
        caminho = tmp_path / "hostil.so"
        caminho.write_bytes(dados)
        return carregar(caminho)

    return _carregar


@pytest.mark.parametrize("compilador", ["gcc", "clang"])
@pytest.mark.parametrize("otimizacao", ["-O0", "-O2"])
def test_fdes_sem_simbolos_coincidem_com_os_simbolos(
    compilar: Compilar,
    sem_simbolos: Callable[[Path], Path],
    compilador: str,
    otimizacao: str,
) -> None:
    original = compilar(otimizacao, compilador=compilador)
    esperadas = simbolos_de_funcao(original)

    binario = carregar(sem_simbolos(original))

    assert len(esperadas) == 4
    assert set(binario.funcoes) == esperadas


def test_texto_e_igual_ao_do_objcopy(compilar: Compilar, tmp_path: Path) -> None:
    caminho = compilar("-O2")
    bruto = tmp_path / "texto.bin"
    subprocess.run(
        ["objcopy", "-O", "binary", "--only-section=.text", str(caminho), str(bruto)], check=True
    )
    assert carregar(caminho).texto == bruto.read_bytes()


def test_codigo_da_funcao_sai_do_texto() -> None:
    binario = Binario(b"\x90\xc3\xcc\xc3", 0x1000, (Funcao(0x1002, 2),))
    assert binario.codigo(binario.funcoes[0]) == b"\xcc\xc3"


def test_sem_eh_frame_devolve_texto_sem_funcoes(compilar: Compilar) -> None:
    binario = carregar(compilar("-O2", "-fno-asynchronous-unwind-tables", "-fno-unwind-tables"))
    assert binario.texto
    assert binario.funcoes == ()


def test_fde_de_outra_secao_executavel_e_ignorado(compilar: Compilar) -> None:
    fonte = """
    __attribute__((section(".fora"))) int fora(int x) { return x + 1; }
    int dentro(int x) { return x + 2; }
    """
    caminho = compilar("-O2", fonte=fonte)
    assert set(carregar(caminho).funcoes) == simbolos_de_funcao(caminho)


@pytest.mark.parametrize("dados", [b"", b"\x7fELF", b"MZ" + bytes(200), b"texto qualquer\n" * 20])
def test_arquivo_que_nao_e_elf(carregar_bytes: CarregarBytes, dados: bytes) -> None:
    with pytest.raises(ErroElf):
        carregar_bytes(dados)


@pytest.mark.parametrize(
    ("posicao", "valor", "mensagem"),
    [
        (EI_CLASS, b"\x01", "x86-64"),
        (EI_DATA, b"\x02", "x86-64"),
        (E_MACHINE, struct.pack("<H", 183), "x86-64"),
        (E_TYPE, struct.pack("<H", 1), "ligado"),
        (E_SHOFF, struct.pack("<Q", 0), "tabela de seções"),
        (E_SHOFF, struct.pack("<Q", 2**64 - 1), "tabela de seções"),
        (E_SHENTSIZE, struct.pack("<H", 0), "tabela de seções"),
        (E_SHNUM, struct.pack("<H", 0xFEFF), "tabela de seções"),
        (E_SHSTRNDX, struct.pack("<H", 0xFEFF), "tabela de seções"),
    ],
)
def test_cabecalho_do_arquivo_invalido(
    valido: bytearray, carregar_bytes: CarregarBytes, posicao: int, valor: bytes, mensagem: str
) -> None:
    valido[posicao : posicao + len(valor)] = valor
    with pytest.raises(ErroElf, match=mensagem):
        carregar_bytes(valido)


def test_elf_de_32_bits_de_verdade(carregar_bytes: CarregarBytes) -> None:
    identificacao = b"\x7fELF" + bytes([1, 1, 1]) + bytes(9)
    resto = struct.pack("<HHIIIIIHHHHHH", 3, 3, 1, 0, 0, 0, 0, 52, 0, 0, 0, 0, 0)
    with pytest.raises(ErroElf, match="x86-64"):
        carregar_bytes(identificacao + resto)


@pytest.mark.parametrize("secao", [".text", ".eh_frame"])
@pytest.mark.parametrize("campo", [SH_OFFSET, SH_SIZE])
@pytest.mark.parametrize("valor", [2**40, 2**64 - 1])
def test_secao_que_passa_do_fim_do_arquivo(
    valido: bytearray, carregar_bytes: CarregarBytes, secao: str, campo: int, valor: int
) -> None:
    struct.pack_into("<Q", valido, cabecalho(valido, secao) + campo, valor)
    with pytest.raises(ErroElf, match="fim do arquivo"):
        carregar_bytes(valido)


def test_texto_sem_bytes_no_arquivo(valido: bytearray, carregar_bytes: CarregarBytes) -> None:
    sht_nobits = 8
    struct.pack_into("<I", valido, cabecalho(valido, ".text") + SH_TYPE, sht_nobits)
    with pytest.raises(ErroElf, match="não ocupa bytes"):
        carregar_bytes(valido)


def test_binario_sem_texto(valido: bytearray, carregar_bytes: CarregarBytes) -> None:
    struct.pack_into("<I", valido, cabecalho(valido, ".text") + SH_NAME, 0)
    with pytest.raises(ErroElf, match=r"\.text"):
        carregar_bytes(valido)


@pytest.mark.parametrize("deslocamento", [0x100000, -0x100000])
def test_fde_fora_de_secao_executavel(
    valido: bytearray, carregar_bytes: CarregarBytes, deslocamento: int
) -> None:
    campo = primeiro_fde(valido) + 8
    inicio = struct.unpack_from("<i", valido, campo)[0]
    struct.pack_into("<i", valido, campo, inicio + deslocamento)
    with pytest.raises(ErroElf, match="FDE fora"):
        carregar_bytes(valido)


@pytest.mark.parametrize("tamanho", [0x7FFFFFFF, -5])
def test_fde_com_tamanho_mentiroso(
    valido: bytearray, carregar_bytes: CarregarBytes, tamanho: int
) -> None:
    struct.pack_into("<i", valido, primeiro_fde(valido) + 12, tamanho)
    with pytest.raises(ErroElf, match="FDE"):
        carregar_bytes(valido)


def test_fde_vazio_nao_vira_funcao(valido: bytearray, carregar_bytes: CarregarBytes) -> None:
    antes = carregar_bytes(valido).funcoes
    struct.pack_into("<I", valido, primeiro_fde(valido) + 12, 0)
    depois = carregar_bytes(valido).funcoes
    assert len(depois) == len(antes) - 1
    assert all(funcao.tamanho > 0 for funcao in depois)


def test_fdes_sobrepostos(valido: bytearray, carregar_bytes: CarregarBytes) -> None:
    campo = primeiro_fde(valido) + 12
    struct.pack_into("<I", valido, campo, u32(valido, campo) + 17)
    with pytest.raises(ErroElf, match="sobrepostos"):
        carregar_bytes(valido)


def test_fde_que_aponta_para_si_mesmo_como_cie(
    valido: bytearray, carregar_bytes: CarregarBytes
) -> None:
    struct.pack_into("<I", valido, primeiro_fde(valido) + 4, 4)
    with pytest.raises(ErroElf, match=r"\.eh_frame"):
        carregar_bytes(valido)


def test_truncado_em_qualquer_ponto_nunca_vaza_excecao(
    valido: bytearray, carregar_bytes: CarregarBytes
) -> None:
    # A tabela de seções fica no fim do arquivo; todo corte a atinge.
    for corte in [*range(0, 256), *range(256, len(valido), 97), len(valido) - 1]:
        with pytest.raises(ErroElf):
            carregar_bytes(valido[:corte])


def test_byte_corrompido_no_eh_frame_nunca_vaza_excecao(
    valido: bytearray, carregar_bytes: CarregarBytes
) -> None:
    secao = cabecalho(valido, ".eh_frame")
    inicio, tamanho = u64(valido, secao + SH_OFFSET), u64(valido, secao + SH_SIZE)
    for posicao in range(inicio, inicio + tamanho):
        for valor in (0x00, 0x7F, 0xFF):
            copia = bytearray(valido)
            copia[posicao] = valor
            with contextlib.suppress(ErroElf):
                carregar_bytes(copia)


@pytest.mark.parametrize(
    "limite", ["TAMANHO_MAXIMO_ARQUIVO", "TAMANHO_MAXIMO_TEXTO", "TAMANHO_MAXIMO_EH_FRAME"]
)
def test_teto_de_tamanho(
    valido: bytearray,
    carregar_bytes: CarregarBytes,
    monkeypatch: pytest.MonkeyPatch,
    limite: str,
) -> None:
    monkeypatch.setattr(elf, limite, 16)
    with pytest.raises(ErroElf, match="limite"):
        carregar_bytes(valido)


def test_arquivo_inexistente(tmp_path: Path) -> None:
    with pytest.raises(ErroElf, match="não foi possível ler"):
        carregar(tmp_path / "nada")


def test_fifo_e_diretorio_sao_recusados_sem_bloquear(tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    for caminho in (fifo, tmp_path):
        with pytest.raises(ErroElf, match="arquivo comum"):
            carregar(caminho)
