import exploratorio
from analisar import resumir
from medir import Escolha, Medida


def par(
    a: str, b: str, nota: float | None, *, variante: str = "v", tecnica: str = "bytes"
) -> Medida:
    return Medida(a, b, variante, "f", tecnica, 4, nota, False)


def test_limiar_de_cada_variante_vem_so_dela() -> None:
    ajuste = [
        par("a", "b", 0.2, variante="gcc"),
        par("a", "b", 0.05, variante="clang"),
        par("a", "a", 0.9, variante="clang"),
    ]
    teste = [par("x", "x", 0.1, variante=variante) for variante in ("gcc", "clang")] + [
        par("x", "y", 0.06, variante=variante) for variante in ("gcc", "clang")
    ]
    assert exploratorio.limiar_por_variante(ajuste, teste) == [
        ["gcc", 0.2, 0, 0],
        ["clang", 0.05, 1, 1],
    ]


def test_limiar_sem_um_projeto_ignora_os_dois_lados_do_par() -> None:
    ajuste = [par("a", "b", 0.5), par("b", "a", 0.4), par("a", "c", 0.3), par("c", "b", 0.2)]
    teste = [par("x", "x", 0.35), par("x", "y", 0.25), par("y", "x", None)]
    assert exploratorio.sem_um_projeto(ajuste, teste) == [
        ["nenhum", 0.5, 0, 0],
        ["a", 0.2, 1, 1],
        ["b", 0.3, 1, 0],
        ["c", 0.5, 0, 0],
    ]


def test_mutacao_nula_nao_conta_como_reconhecida() -> None:
    nula = par("x", "x", 1.0)._replace(nula=True)
    assert exploratorio.contar([nula, par("y", "y", 1.0)], 0.5) == (1, 0)


def test_diferenca_pareada_soma_por_programa() -> None:
    acertos = {
        ("cfg", "O0"): {"a", "b"},
        ("cfg", "O1"): {"a"},
        ("instrucoes", "O0"): set(),
        ("instrucoes", "O1"): {"a", "b"},
    }
    medidas = [
        par(a, b, 0.5 if a != b else 0.9 if a in certos else 0.1, variante=v, tecnica=tecnica)
        for (tecnica, v), certos in acertos.items()
        for a in "ab"
        for b in "ab"
    ]
    celulas = resumir(medidas, {t: Escolha(4, 0.3) for t in ("cfg", "instrucoes")})
    # a: +1 e 0; b: +1 e -1. A reamostragem de {1, 0} vai de 0 a 2.
    assert exploratorio.diferenca_pareada(celulas) == [
        ["O0", 2, "", ""],
        ["O1", -1, "", ""],
        ["soma", 1, 0, 2],
    ]
