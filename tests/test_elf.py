import contextlib
import io
import os
import resource
import signal
import struct
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from elftools.elf.elffile import ELFFile
from elftools.elf.sections import SymbolTableSection

from cerne import elf
from cerne.elf import Binario, ErroElf, Funcao, carregar
from conftest import Compilar, elf_forjado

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
        (E_SHNUM, struct.pack("<H", 0xFF), "tabela de seções"),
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


def entrada(corpo: bytes) -> bytes:
    return struct.pack("<I", len(corpo)) + corpo


def cie(
    codificacao: int = 0x04,
    *,
    sigla: bytes = b"zR",
    dados: bytes | None = None,
    alinhamentos: bytes = b"\x01\x78",
    resto: bytes = b"",
) -> bytes:
    if dados is None:
        dados = bytes([codificacao])
    aumento = bytes([len(dados)]) + dados if sigla.startswith(b"z") else b""
    return entrada(bytes(4) + b"\x01" + sigla + b"\0" + alinhamentos + b"\x10" + aumento + resto)


def fde(posicao: int, campos: bytes, *, posicao_do_cie: int = 0) -> bytes:
    """FDE que começa em `posicao` no .eh_frame."""
    return entrada(struct.pack("<I", (posicao + 4 - posicao_do_cie) % 2**32) + campos)


def funcoes_de(carregar_bytes: CarregarBytes, eh_frame: bytes) -> tuple[Funcao, ...]:
    return carregar_bytes(elf_forjado(b"\x90" * 64, eh_frame)).funcoes


EH_FRAME = 0x10000000
UMA = (Funcao(0x1008, 5),)
CAMPOS = struct.pack("<QQ", 0x1008, 5)


@pytest.mark.parametrize(
    ("codificacao", "campos"),
    [
        (0x00, struct.pack("<QQ", 0x1008, 5)),
        (0x01, b"\x88\x20\x05"),
        (0x02, struct.pack("<HH", 0x1008, 5)),
        (0x03, struct.pack("<II", 0x1008, 5)),
        (0x04, struct.pack("<QQ", 0x1008, 5)),
        (0x09, b"\x88\x20\x05"),
        (0x0A, struct.pack("<hh", 0x1008, 5)),
        (0x0B, struct.pack("<ii", 0x1008, 5)),
        (0x0C, struct.pack("<qq", 0x1008, 5)),
    ],
)
def test_ponteiro_absoluto(carregar_bytes: CarregarBytes, codificacao: int, campos: bytes) -> None:
    primeiro = cie(codificacao)
    assert funcoes_de(carregar_bytes, primeiro + fde(len(primeiro), campos)) == UMA


@pytest.mark.parametrize(("codificacao", "formato"), [(0x14, "<Q"), (0x1B, "<i"), (0x1C, "<q")])
def test_ponteiro_relativo_ao_proprio_campo(
    carregar_bytes: CarregarBytes, codificacao: int, formato: str
) -> None:
    primeiro = cie(codificacao)
    distancia = 0x1008 - (EH_FRAME + len(primeiro) + 8)
    if formato == "<Q":
        distancia %= 2**64  # O .text vem antes: a soma dá a volta em 64 bits.
    campos = struct.pack(formato, distancia) + struct.pack(formato, 5)
    assert funcoes_de(carregar_bytes, primeiro + fde(len(primeiro), campos)) == UMA


@pytest.mark.parametrize(
    "primeiro",
    [
        # C++: personalidade de 4 bytes e LSDA antes ou depois da codificação dos ponteiros.
        cie(sigla=b"zPLR", dados=b"\x9b\x01\x02\x03\x04\x1b\x04"),
        cie(sigla=b"zRPL", dados=b"\x04\x01\x81\x01\x1b"),
        cie(sigla=b"zRS", dados=b"\x04"),
        cie(sigla=b""),
        cie(resto=b"\x0c\x07\x08" + bytes(5)),
    ],
)
def test_cie_com_outros_campos(carregar_bytes: CarregarBytes, primeiro: bytes) -> None:
    # Depois dos dois campos vêm o LSDA e as instruções de CFI, que não são interpretados.
    campos = struct.pack("<QQ", 0x1008, 5) + b"\x04abcd\xff\xff"
    assert funcoes_de(carregar_bytes, primeiro + fde(len(primeiro), campos)) == UMA


def test_cie_de_versao_3_tem_registrador_em_leb128(carregar_bytes: CarregarBytes) -> None:
    primeiro = entrada(bytes(4) + b"\x03zR\0\x01\x78\x90\x00\x01\x04")
    assert funcoes_de(carregar_bytes, primeiro + fde(len(primeiro), CAMPOS)) == UMA


def test_leb128_sem_sinal_nao_vira_negativo(carregar_bytes: CarregarBytes) -> None:
    # 0x40 é o bit que indicaria número negativo na versão com sinal.
    eh_frame = cie(0x01) + fde(len(cie()), b"\x80\x20\x40")
    assert funcoes_de(carregar_bytes, eh_frame) == (Funcao(0x1000, 0x40),)


def test_leb128_negativo(carregar_bytes: CarregarBytes) -> None:
    primeiro = cie(0x19)
    distancia = 0x1008 - (EH_FRAME + len(primeiro) + 8)
    septetos = [distancia >> 7 * i & 0x7F for i in range(5)]
    campos = bytes([*(s | 0x80 for s in septetos[:4]), septetos[4], 5])
    assert funcoes_de(carregar_bytes, primeiro + fde(len(primeiro), campos)) == UMA


def test_cada_fde_usa_o_seu_cie(carregar_bytes: CarregarBytes) -> None:
    dois = cie(0x04) + cie(0x03)
    um = fde(len(dois), struct.pack("<QQ", 0x1008, 5))
    outro = fde(len(dois + um), struct.pack("<II", 0x1010, 6), posicao_do_cie=len(cie(0x04)))
    assert funcoes_de(carregar_bytes, dois + um + outro + bytes(4)) == (*UMA, Funcao(0x1010, 6))


@pytest.mark.parametrize(
    ("eh_frame", "mensagem"),
    [
        (cie() + fde(len(cie()), CAMPOS, posicao_do_cie=9), "CIE"),
        (cie() + fde(len(cie()), CAMPOS, posicao_do_cie=len(cie())), "CIE"),
        (fde(0, CAMPOS, posicao_do_cie=len(fde(0, CAMPOS))) + cie(), "CIE"),
        (cie(alinhamentos=b"\x81" * 10 + b"\x01\x78"), "LEB128"),
        (cie(0x01) + fde(len(cie()), b"\x88" * 10 + b"\x01\x05"), "LEB128"),
        (cie(0x24), "codificação"),
        (cie(0x84), "codificação"),
        (cie(0xFF), "codificação"),
        (cie(0x05) + fde(len(cie()), CAMPOS), "codificação"),
        (cie(sigla=b"zPR", dados=b"\x50" + bytes(9)), "codificação"),
        (cie(sigla=b"zX"), "aumento"),
        (cie(sigla=b"eh"), "aumento"),
        (b"\xff" * 4 + struct.pack("<Q", 20) + bytes(20), "64 bits"),
        (cie() + fde(len(cie()), CAMPOS[:-1]), "fim"),
        (cie() + fde(len(cie()), CAMPOS[:-1]) + cie(), "fim"),
        (cie() + b"\x10\0\0\0" + bytes(15), "fim"),
        (entrada(bytes(4) + b"\x04zR\0\x01\x78\x10\x01\x04"), "versão 4"),
        (cie() + b"\0\0", "fim"),
        (entrada(b"\0\0"), "fim"),
        (entrada(bytes(4) + b"\x01zR"), "fim"),
        (entrada(bytes(4) + b"\x01zR\0\x81"), "fim"),
    ],
)
def test_eh_frame_forjado(carregar_bytes: CarregarBytes, eh_frame: bytes, mensagem: str) -> None:
    with pytest.raises(ErroElf, match=rf"\.eh_frame.*{mensagem}"):
        funcoes_de(carregar_bytes, eh_frame)


def carregar_com_limites(caminho: Path, *, megabytes: int, segundos: int) -> str:
    """Carrega em outro processo, com teto de memória virtual e de tempo."""

    def limitar() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (megabytes * 2**20,) * 2)

    programa = """
import sys
from pathlib import Path
from cerne.elf import ErroElf, carregar
try:
    print(len(carregar(Path(sys.argv[1])).funcoes))
except ErroElf as erro:
    print(erro)
"""
    return subprocess.run(
        [sys.executable, "-c", programa, str(caminho)],
        preexec_fn=limitar,
        timeout=segundos,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def test_cies_escondidos_dentro_de_outro_nao_multiplicam_a_memoria(tmp_path: Path) -> None:
    # Cada FDE aponta para um CIE falso no meio do verdadeiro, e todos vão até o fim da seção.
    falso = struct.pack("<II", 1_000_000, 0) + b"\x01zR\0\x01\x78\x10\x01\x04"
    primeiro = cie(resto=falso * 2000 + bytes(1_000_000))
    inicio_dos_falsos = len(cie())
    eh_frame = bytearray(primeiro)
    for i in range(2000):
        posicao_do_cie = inicio_dos_falsos + i * len(falso)
        eh_frame += fde(len(eh_frame), CAMPOS, posicao_do_cie=posicao_do_cie)
    caminho = tmp_path / "bomba.so"
    caminho.write_bytes(elf_forjado(b"\x90" * 64, bytes(eh_frame)))
    assert "CIE" in carregar_com_limites(caminho, megabytes=300, segundos=10)


def test_leb128_de_megabytes_nao_prende_a_cpu(tmp_path: Path) -> None:
    caminho = tmp_path / "leb.so"
    longo = cie(alinhamentos=b"\x81" * 2_000_000 + b"\x01\x78")
    caminho.write_bytes(elf_forjado(b"\x90" * 64, longo))
    assert "LEB128" in carregar_com_limites(caminho, megabytes=300, segundos=10)


@pytest.mark.parametrize("endereco", [2**63 - 32, 2**63, 2**64 - 1])
def test_texto_acima_de_63_bits(carregar_bytes: CarregarBytes, endereco: int) -> None:
    # jmp para si mesmo: o capstone daria o alvo como número negativo.
    dados = elf_forjado(b"\xeb\xfe" * 32, b"", endereco=endereco)
    with pytest.raises(ErroElf, match="63 bits"):
        carregar_bytes(dados)


def test_teto_de_secoes(carregar_bytes: CarregarBytes) -> None:
    fixas = 4
    no_limite = elf.SECOES_MAXIMAS - fixas
    carregar_bytes(elf_forjado(b"\xc3", b"", extras=no_limite))
    with pytest.raises(ErroElf, match="seções"):
        carregar_bytes(elf_forjado(b"\xc3", b"", extras=no_limite + 1))


def test_truncado_em_qualquer_ponto_nunca_vaza_excecao(
    valido: bytearray, carregar_bytes: CarregarBytes
) -> None:
    # A tabela de seções fica no fim do arquivo; todo corte a atinge.
    for corte in [*range(0, 256), *range(256, len(valido), 97), len(valido) - 1]:
        with pytest.raises(ErroElf):
            carregar_bytes(valido[:corte])


def test_byte_corrompido_no_cabecalho_nunca_vaza_excecao(carregar_bytes: CarregarBytes) -> None:
    valido = elf_forjado(b"\xc3", b"")
    for posicao in range(64):
        for valor in range(256):
            copia = bytearray(valido)
            copia[posicao] = valor
            with contextlib.suppress(ErroElf):
                carregar_bytes(copia)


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


def test_fifo_dispositivo_e_diretorio_sao_recusados_sem_bloquear(tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    for caminho in (fifo, Path("/dev/zero")):
        with pytest.raises(ErroElf, match="arquivo comum"):
            carregar(caminho)
    with pytest.raises(ErroElf, match="não foi possível ler"):
        carregar(tmp_path)


def test_arquivo_trocado_por_fifo_depois_da_checagem_nao_bloqueia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    comum = tmp_path / "comum"
    comum.touch()
    # Quem consulta o caminho antes de abri-lo vê um arquivo comum.
    monkeypatch.setattr(Path, "stat", lambda *_, **__: os.stat(comum))
    signal.alarm(5)
    try:
        with pytest.raises(ErroElf, match="arquivo comum"):
            carregar(fifo)
    finally:
        signal.alarm(0)
