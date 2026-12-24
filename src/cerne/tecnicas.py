"""Técnicas de similaridade. Todas recebem o mesmo Binario e dão nota de 0 a 1."""

import hashlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

import ppdeep

from cerne import ssdeep
from cerne.cfg import construir_grafo, rotulos
from cerne.elf import Binario, Funcao
from cerne.instrucoes import ngramas

try:
    import tlsh
except ImportError:
    tlsh = None  # Não há pacote binário; vem no extra `experimento`.

SEM_HASH_TLSH = "TNULL"


@dataclass(frozen=True)
class Tecnica:
    """Extração separada da comparação: cada binário é comparado com dezenas de outros."""

    extrair: Callable[[Binario], Any]  # None quando a técnica não se aplica ao binário
    comparar: Callable[[Any, Any], float]

    def nota(self, a: Binario, b: Binario) -> float | None:
        extraido_a, extraido_b = self.extrair(a), self.extrair(b)
        if extraido_a is None or extraido_b is None:
            return None
        return self.comparar(extraido_a, extraido_b)


def _sha256(binario: Binario) -> str | None:
    return hashlib.sha256(binario.texto).hexdigest() if binario.texto else None


def _ssdeep(binario: Binario) -> str | None:
    return ppdeep.hash(binario.texto) if binario.texto else None


def _tlsh(binario: Binario) -> str | None:
    resumo = tlsh.hash(binario.texto)
    return None if resumo == SEM_HASH_TLSH else resumo


def _nota_tlsh(a: str, b: str) -> float:
    # A distância do TLSH não tem máximo. Só a ordem das notas importa, e esta conversão
    # a preserva sem precisar cortar distâncias grandes.
    distancia: int = tlsh.diff(a, b)
    return 100 / (100 + distancia)


def _jaccard(a: frozenset[bytes], b: frozenset[bytes]) -> float:
    # Montar a | b gastaria, em arquivos grandes, tanta memória quanto a e b juntos.
    comum = len(a & b)
    return comum / (len(a) + len(b) - comum)


def ngramas_de_bytes(n: int) -> Tecnica:
    def extrair(binario: Binario) -> frozenset[bytes] | None:
        texto = binario.texto
        return frozenset(texto[i : i + n] for i in range(len(texto) - n + 1)) or None

    return Tecnica(extrair, _jaccard)


def jaccard_ponderado(a: Counter[Any], b: Counter[Any]) -> float:
    """Jaccard de multiconjuntos: soma dos mínimos sobre soma dos máximos."""
    # Percorrer só o menor e obter a união por |a| + |b| - |a e b| evita montar dois
    # Counter novos por par, o que pesa ao comparar todas as funções entre si.
    menor, maior = sorted((a, b), key=len)
    comum = sum(min(vezes, maior[item]) for item, vezes in menor.items() if item in maior)
    return comum / (a.total() + b.total() - comum)


def ngramas_de_instrucoes(n: int, *, com_nop: bool) -> Tecnica:
    return Tecnica(lambda binario: ngramas(binario, n, com_nop=com_nop) or None, jaccard_ponderado)


def rotulos_de_cfg(rodadas: int) -> Tecnica:
    def extrair(binario: Binario) -> Counter[str] | None:
        contagem: Counter[str] = Counter()
        for funcao in binario.funcoes:
            contagem.update(rotulos(construir_grafo(binario, funcao), rodadas))
        return contagem or None

    return Tecnica(extrair, jaccard_ponderado)


# Parâmetros escolhidos no ajuste do experimento.
TECNICAS = {
    "sha256": Tecnica(_sha256, lambda a, b: float(a == b)),
    "ssdeep": Tecnica(_ssdeep, lambda a, b: ssdeep.comparar(a, b) / 100),
    "bytes": ngramas_de_bytes(4),
    "instrucoes": ngramas_de_instrucoes(5, com_nop=True),
    # Descartar NOP deixa a técnica imune à mutação de NOP por construção; por isso esta
    # variante é medida à parte, e não no lugar da anterior.
    "instrucoes-sem-nop": ngramas_de_instrucoes(5, com_nop=False),
    "cfg": rotulos_de_cfg(2),
}
if tlsh is not None:
    TECNICAS["tlsh"] = Tecnica(_tlsh, _nota_tlsh)

# Maior nota entre programas diferentes nos 11 projetos de ajuste: os valores de
# experimento/limiares.toml. Só uma nota maior que o limiar conta como reconhecimento.
LIMIARES = {
    "sha256": 0.0,
    "ssdeep": 0.0,
    "tlsh": 0.6060606060606061,
    "bytes": 0.07981803143093466,
    "instrucoes": 0.0669404973357016,
    "instrucoes-sem-nop": 0.06782039289055192,
    "cfg": 0.05518169582772544,
}


def mais_parecidas(tecnica: Tecnica, a: Binario, b: Binario) -> list[tuple[list[Funcao], float]]:
    """Para cada função de `a`, as funções de `b` com a maior nota e essa nota.

    Vem mais de uma quando há empate, e nenhuma quando nada em `b` se parece com a função.
    """
    candidatas = [(funcao, _extrair_de_uma(tecnica, b, funcao)) for funcao in b.funcoes]
    resultado = []
    for funcao in a.funcoes:
        alvo = _extrair_de_uma(tecnica, a, funcao)
        melhores: list[Funcao] = []
        maior = 0.0
        for candidata, extraida in candidatas:
            if alvo is None or extraida is None:
                continue
            nota = tecnica.comparar(alvo, extraida)
            if nota > maior:
                melhores, maior = [candidata], nota
            elif nota == maior > 0:
                melhores.append(candidata)
        resultado.append((melhores, maior))
    return resultado


def _extrair_de_uma(tecnica: Tecnica, binario: Binario, funcao: Funcao) -> Any:
    return tecnica.extrair(replace(binario, funcoes=(funcao,)))
