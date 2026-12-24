"""Lê de um ELF x86-64 o que as técnicas comparam: o .text e as fronteiras de função.

As fronteiras vêm do .eh_frame, que o strip não remove, e não da tabela de símbolos.
"""

import io
import os
import stat
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile

# O arquivo analisado não é confiável. O maior .text entre todas as variantes do corpus tem
# 1.237.523 bytes (brotli em gcc -O0), e nenhum binário do corpus passa de 22 seções.
TAMANHO_MAXIMO_ARQUIVO = 64 * 1024 * 1024
TAMANHO_MAXIMO_TEXTO = 2 * 1024 * 1024
TAMANHO_MAXIMO_EH_FRAME = 2 * 1024 * 1024
SECOES_MAXIMAS = 256

SHT_NOBITS = 8
SHF_EXECINSTR = 0x4
CABECALHO_DE_SECAO = struct.Struct("<IIQQQQIIQQ")

# Codificação dos ponteiros do .eh_frame (LSB, "DWARF Extensions"): os quatro bits baixos dão
# o formato, os outros a que o valor é relativo.
FORMATOS_FIXOS = {
    0x00: (8, False),
    0x02: (2, False),
    0x03: (4, False),
    0x04: (8, False),
    0x0A: (2, True),
    0x0B: (4, True),
    0x0C: (8, True),
}
FORMATO_ULEB128, FORMATO_SLEB128 = 0x01, 0x09
ABSOLUTO, RELATIVO_AO_CAMPO, ALINHADO = 0x00, 0x10, 0x50
# Dez grupos de sete bits já cobrem 64 bits. Sem o limite, um só número de 2 MB prenderia a
# CPU por minutos.
BYTES_MAXIMOS_DE_LEB128 = 10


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
    # O capstone dá o alvo de um salto como inteiro com sinal; acima disso ele sairia negativo.
    if texto.endereco + texto.tamanho > 2**63:
        raise ErroElf(".text em endereço acima de 63 bits")
    eh_frame = _procurar(secoes, b".eh_frame")
    if eh_frame is None:
        return Binario(conteudo, texto.endereco, ())
    intervalos = _intervalos_dos_fdes(
        _conteudo(dados, eh_frame, TAMANHO_MAXIMO_EH_FRAME), eh_frame.endereco
    )
    return Binario(conteudo, texto.endereco, _funcoes(intervalos, texto, secoes))


def _ler_arquivo(caminho: Path) -> bytes:
    try:
        # Sem O_NONBLOCK, abrir um FIFO bloquearia. A checagem usa o descritor já aberto para
        # que o caminho não possa ser trocado entre ela e a leitura.
        with open(
            caminho, "rb", opener=lambda c, modo: os.open(c, modo | os.O_NONBLOCK)
        ) as arquivo:
            if not stat.S_ISREG(os.fstat(arquivo.fileno()).st_mode):
                raise ErroElf("não é um arquivo comum")
            dados = arquivo.read(TAMANHO_MAXIMO_ARQUIVO + 1)
    except OSError as erro:
        raise ErroElf(f"não foi possível ler o arquivo: {erro.strerror}") from erro
    if len(dados) > TAMANHO_MAXIMO_ARQUIVO:
        raise ErroElf(f"arquivo maior que o limite de {TAMANHO_MAXIMO_ARQUIVO} bytes")
    return dados


def _secoes(dados: bytes) -> list[_Secao]:
    try:
        cabecalho = ELFFile(io.BytesIO(dados)).header
    except ELFError as erro:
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
    if quantidade > SECOES_MAXIMAS:
        raise ErroElf(f"mais de {SECOES_MAXIMAS} seções")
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


class _Leitor:
    """Lê os campos de uma entrada do .eh_frame, sem passar do fim dela."""

    def __init__(self, dados: bytes, posicao: int, fim: int) -> None:
        self.dados, self.posicao, self.fim = dados, posicao, fim

    def trecho(self, quantos: int) -> bytes:
        inicio, self.posicao = self.posicao, self.posicao + quantos
        if self.posicao > self.fim:
            raise ErroElf(".eh_frame malformado: campo passa do fim da entrada")
        return self.dados[inicio : self.posicao]

    def inteiro(self, tamanho: int, *, sinal: bool = False) -> int:
        return int.from_bytes(self.trecho(tamanho), "little", signed=sinal)

    def leb128(self, *, sinal: bool = False) -> int:
        valor = 0
        for i in range(BYTES_MAXIMOS_DE_LEB128):
            byte = self.inteiro(1)
            valor |= (byte & 0x7F) << 7 * i
            if byte < 0x80:
                return valor - (1 << 7 * (i + 1)) if sinal and byte & 0x40 else valor
        raise ErroElf(".eh_frame malformado: LEB128 longo demais")

    def texto(self) -> bytes:
        fim = self.dados.find(b"\0", self.posicao, self.fim)
        if fim == -1:
            raise ErroElf(".eh_frame malformado: texto passa do fim da entrada")
        return self.trecho(fim + 1 - self.posicao)[:-1]

    def ponteiro(self, formato: int) -> int:
        if formato in (FORMATO_ULEB128, FORMATO_SLEB128):
            return self.leb128(sinal=formato == FORMATO_SLEB128)
        if formato not in FORMATOS_FIXOS:
            raise ErroElf(f".eh_frame com codificação de ponteiro desconhecida: {formato:#x}")
        tamanho, sinal = FORMATOS_FIXOS[formato]
        return self.inteiro(tamanho, sinal=sinal)


def _intervalos_dos_fdes(eh_frame: bytes, endereco: int) -> list[tuple[int, int]]:
    """Início e tamanho de cada FDE, em uma só passada.

    As instruções de CFI e o LSDA não são interpretados: o comprimento da entrada basta para
    pulá-los. O leitor do pyelftools os guarda e, com um arquivo de 1 MB, chegava a 2,9 GB.
    """
    codificacoes: dict[int, int] = {}  # posição do CIE -> codificação dos ponteiros
    intervalos = []
    posicao = 0
    while posicao < len(eh_frame):
        entrada = _Leitor(eh_frame, posicao, len(eh_frame))
        comprimento = entrada.inteiro(4)
        if comprimento == 0xFFFFFFFF:
            raise ErroElf(".eh_frame com entrada de 64 bits não é suportado")
        inicio = entrada.posicao
        entrada.fim = inicio + comprimento
        if entrada.fim > len(eh_frame):
            raise ErroElf(".eh_frame malformado: entrada passa do fim da seção")
        # Comprimento zero é o terminador; o ligador pode deixar entradas depois dele.
        if comprimento > 0:
            distancia_do_cie = entrada.inteiro(4)
            if distancia_do_cie == 0:
                codificacoes[posicao] = _codificacao_do_cie(entrada)
            elif inicio - distancia_do_cie in codificacoes:
                codificacao = codificacoes[inicio - distancia_do_cie]
                base = endereco + entrada.posicao if codificacao & 0xF0 == RELATIVO_AO_CAMPO else 0
                formato = codificacao & 0x0F
                # A soma dá a volta em 64 bits, como no processador.
                primeiro = (base + entrada.ponteiro(formato)) % 2**64
                intervalos.append((primeiro, entrada.ponteiro(formato)))
            else:
                raise ErroElf(".eh_frame malformado: FDE não aponta para um CIE anterior")
        posicao = entrada.fim
    return intervalos


def _codificacao_do_cie(cie: _Leitor) -> int:
    """Lê o CIE, depois do campo de identificação, até a codificação usada nos seus FDEs."""
    versao = cie.inteiro(1)
    if versao not in (1, 3):
        raise ErroElf(f".eh_frame com CIE de versão {versao} não é suportado")
    aumento = cie.texto()
    cie.leb128()  # alinhamento do código
    cie.leb128()  # alinhamento dos dados
    if versao == 1:
        cie.inteiro(1)  # registrador de retorno
    else:
        cie.leb128()
    codificacao = ABSOLUTO
    if aumento:
        if not aumento.startswith(b"z"):
            raise ErroElf(".eh_frame com aumento de CIE desconhecido")
        cie.leb128()  # comprimento do aumento
    for letra in aumento[1:].decode("latin-1"):
        if letra == "R":
            codificacao = cie.inteiro(1)
        elif letra == "P":
            personalidade = cie.inteiro(1)
            if personalidade & 0x70 == ALINHADO:
                raise ErroElf(".eh_frame com codificação de ponteiro não suportada: alinhada")
            cie.ponteiro(personalidade & 0x0F)
        elif letra == "L":
            cie.inteiro(1)  # codificação do LSDA
        elif letra != "S":  # "S" marca tratador de sinal e não traz dados
            raise ErroElf(".eh_frame com aumento de CIE desconhecido")
    if codificacao & 0xF0 not in (ABSOLUTO, RELATIVO_AO_CAMPO):
        raise ErroElf(f".eh_frame com codificação de ponteiro não suportada: {codificacao:#x}")
    return codificacao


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
