"""Técnicas de similaridade. Todas recebem o mesmo Binario e dão nota de 0 a 1."""

import hashlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import ppdeep

from cerne import ssdeep
from cerne.cfg import construir_grafo, rotulos
from cerne.elf import Binario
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
    return len(a & b) / len(a | b)


def ngramas_de_bytes(n: int) -> Tecnica:
    def extrair(binario: Binario) -> frozenset[bytes] | None:
        texto = binario.texto
        return frozenset(texto[i : i + n] for i in range(len(texto) - n + 1)) or None

    return Tecnica(extrair, _jaccard)


def jaccard_ponderado(a: Counter[Any], b: Counter[Any]) -> float:
    """Jaccard de multiconjuntos: soma dos mínimos sobre soma dos máximos."""
    return (a & b).total() / (a | b).total()


def ngramas_de_instrucoes(n: int, *, com_nop: bool) -> Tecnica:
    return Tecnica(lambda binario: ngramas(binario, n, com_nop=com_nop) or None, jaccard_ponderado)


def rotulos_de_cfg(rodadas: int) -> Tecnica:
    def extrair(binario: Binario) -> Counter[str] | None:
        contagem: Counter[str] = Counter()
        for funcao in binario.funcoes:
            contagem.update(rotulos(construir_grafo(binario, funcao), rodadas))
        return contagem or None

    return Tecnica(extrair, jaccard_ponderado)


TECNICAS = {
    "sha256": Tecnica(_sha256, lambda a, b: float(a == b)),
    "ssdeep": Tecnica(_ssdeep, lambda a, b: ssdeep.comparar(a, b) / 100),
    "bytes": ngramas_de_bytes(4),
    "instrucoes": ngramas_de_instrucoes(4, com_nop=True),
    # Descartar NOP deixa a técnica imune à mutação de NOP por construção; por isso esta
    # variante é medida à parte, e não no lugar da anterior.
    "instrucoes-sem-nop": ngramas_de_instrucoes(4, com_nop=False),
    "cfg": rotulos_de_cfg(2),
}
if tlsh is not None:
    TECNICAS["tlsh"] = Tecnica(_tlsh, _nota_tlsh)
