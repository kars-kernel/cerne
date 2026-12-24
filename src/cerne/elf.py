"""Lê de um ELF x86-64 o que as técnicas comparam: o .text e as fronteiras de função.

As fronteiras vêm do .eh_frame, que o strip não remove, e não da tabela de símbolos.
"""

import io
import stat
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from elftools.dwarf.callframe import FDE, CallFrameInfo
from elftools.dwarf.structs import DWARFStructs
from elftools.elf.elffile import ELFFile

# O arquivo analisado não é confiável. O .eh_frame tem o menor teto porque o pyelftools
# cria um objeto Python por instrução de CFI, muitas vezes maior que o byte de origem.
TAMANHO_MAXIMO_ARQUIVO = 64 * 1024 * 1024
TAMANHO_MAXIMO_TEXTO = 16 * 1024 * 1024
TAMANHO_MAXIMO_EH_FRAME = 2 * 1024 * 1024

SHT_NOBITS = 8
SHF_EXECINSTR = 0x4
CABECALHO_DE_SECAO = struct.Struct("<IIQQQQIIQQ")


class ErroElf(Exception):
    """O arquivo não pode ser analisado; a mensagem diz o motivo."""


class Funcao(NamedTuple):
    endereco: int
    tamanho: int


@dataclass(frozen=True)
class Binario:
    texto: bytes
    endereco: int
    funcoes: tuple[Funcao, ...]

    def codigo(self, funcao: Funcao) -> bytes:
        inicio = funcao.endereco - self.endereco
        return self.texto[inicio : inicio + funcao.tamanho]


class _Secao(NamedTuple):
    nome: bytes
    tipo: int
    flags: int
    endereco: int
    deslocamento: int
    tamanho: int

    def contem(self, inicio: int, fim: int) -> bool:
        return self.endereco <= inicio and fim <= self.endereco + self.tamanho


def carregar(caminho: Path) -> Binario:
    """Lê o arquivo sem executá-lo. Sem .eh_frame, `funcoes` vem vazia."""
    dados = _ler_arquivo(caminho)
    secoes = _secoes(dados)
    texto = _procurar(secoes, b".text")
    if texto is None:
        raise ErroElf("o arquivo não tem seção .text")
    conteudo = _conteudo(dados, texto, TAMANHO_MAXIMO_TEXTO)
    eh_frame = _procurar(secoes, b".eh_frame")
    if eh_frame is None:
        return Binario(conteudo, texto.endereco, ())
    intervalos = _intervalos_dos_fdes(
        _conteudo(dados, eh_frame, TAMANHO_MAXIMO_EH_FRAME), eh_frame.endereco
    )
    return Binario(conteudo, texto.endereco, _funcoes(intervalos, texto, secoes))


def _ler_arquivo(caminho: Path) -> bytes:
    try:
        # Abrir um FIFO bloquearia, e /dev/zero não tem fim.
        if not stat.S_ISREG(caminho.stat().st_mode):
            raise ErroElf("não é um arquivo comum")
        with caminho.open("rb") as arquivo:
            dados = arquivo.read(TAMANHO_MAXIMO_ARQUIVO + 1)
    except OSError as erro:
        raise ErroElf(f"não foi possível ler o arquivo: {erro.strerror}") from erro
    if len(dados) > TAMANHO_MAXIMO_ARQUIVO:
        raise ErroElf(f"arquivo maior que o limite de {TAMANHO_MAXIMO_ARQUIVO} bytes")
    return dados


def _secoes(dados: bytes) -> list[_Secao]:
    try:
        cabecalho = ELFFile(io.BytesIO(dados)).header
    except Exception as erro:
        raise ErroElf("não é um ELF válido") from erro
    identificacao = cabecalho["e_ident"]
    if (identificacao["EI_CLASS"], identificacao["EI_DATA"], cabecalho["e_machine"]) != (
        "ELFCLASS64",
        "ELFDATA2LSB",
        "EM_X86_64",
    ):
        raise ErroElf("só há suporte a ELF x86-64 de 64 bits")
    if cabecalho["e_type"] not in ("ET_EXEC", "ET_DYN"):
        raise ErroElf("não é um executável ou biblioteca já ligado")

    # A tabela é lida aqui e não com ELFFile.iter_sections(), que interpreta o conteúdo de
    # cada seção: uma tabela de hash forjada, que nem interessa, consumiria toda a memória.
    inicio, quantidade = cabecalho["e_shoff"], cabecalho["e_shnum"]
    fim = inicio + quantidade * CABECALHO_DE_SECAO.size
    if (
        inicio == 0
        or cabecalho["e_shentsize"] != CABECALHO_DE_SECAO.size
        or cabecalho["e_shstrndx"] >= quantidade
        or fim > len(dados)
    ):
        raise ErroElf("tabela de seções ausente ou inválida")
    brutas = list(CABECALHO_DE_SECAO.iter_unpack(dados[inicio:fim]))
    nomes = brutas[cabecalho["e_shstrndx"]][4]
    return [
        _Secao(_nome(dados, nomes + nome), tipo, flags, endereco, deslocamento, tamanho)
        for nome, tipo, flags, endereco, deslocamento, tamanho, *_ in brutas
    ]


def _nome(dados: bytes, posicao: int) -> bytes:
    # Só interessam dois nomes curtos; o corte impede varrer o arquivo atrás do terminador.
    return dados[posicao : posicao + 16].partition(b"\0")[0]


def _procurar(secoes: list[_Secao], nome: bytes) -> _Secao | None:
    return next((secao for secao in secoes if secao.nome == nome), None)


def _conteudo(dados: bytes, secao: _Secao, limite: int) -> bytes:
    nome = secao.nome.decode()
    if secao.tipo == SHT_NOBITS:
        raise ErroElf(f"{nome} não ocupa bytes no arquivo")
    if secao.deslocamento + secao.tamanho > len(dados):
        raise ErroElf(f"{nome} passa do fim do arquivo")
    if secao.tamanho > limite:
        raise ErroElf(f"{nome} maior que o limite de {limite} bytes")
    return dados[secao.deslocamento : secao.deslocamento + secao.tamanho]


def _intervalos_dos_fdes(eh_frame: bytes, endereco: int) -> list[tuple[int, int]]:
    estruturas = DWARFStructs(little_endian=True, dwarf_format=32, address_size=8)
    try:
        entradas = CallFrameInfo(
            io.BytesIO(eh_frame), len(eh_frame), endereco, estruturas, for_eh_frame=True
        ).get_entries()
        return [
            (entrada["initial_location"], entrada["address_range"])
            for entrada in entradas
            if isinstance(entrada, FDE)
        ]
    # Com entrada malformada o pyelftools também lança AssertionError, KeyError e
    # RecursionError, entre outras; nenhuma pode sair deste módulo.
    except Exception as erro:
        raise ErroElf(".eh_frame malformado") from erro


def _funcoes(
    intervalos: list[tuple[int, int]], texto: _Secao, secoes: list[_Secao]
) -> tuple[Funcao, ...]:
    executaveis = [secao for secao in secoes if secao.flags & SHF_EXECINSTR]
    funcoes = set()
    for inicio, tamanho in intervalos:
        if tamanho < 0:
            raise ErroElf(f"FDE com tamanho negativo em {inicio:#x}")
        # .plt, .init e .fini também têm FDE, mas não são comparadas.
        if not any(secao.contem(inicio, inicio + tamanho) for secao in executaveis):
            raise ErroElf(f"FDE fora do código executável em {inicio:#x}")
        # O clang gera FDE vazio para função cujo corpo é inalcançável.
        if tamanho > 0 and texto.contem(inicio, inicio + tamanho):
            funcoes.add(Funcao(inicio, tamanho))

    ordenadas = sorted(funcoes)
    # Sem esta checagem, muitos FDEs cobrindo o .text inteiro multiplicariam o trabalho.
    for atual, seguinte in zip(ordenadas, ordenadas[1:], strict=False):
        if atual.endereco + atual.tamanho > seguinte.endereco:
            raise ErroElf(f"FDEs sobrepostos em {seguinte.endereco:#x}")
    return tuple(ordenadas)
