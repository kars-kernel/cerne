import random
from pathlib import Path

import pytest

import analisar
import figuras
from medir import ErroMedida, Escolha, Medida

NOMES = [f"p{i}" for i in range(12)]
LIMIARES = {t: Escolha(0, 0.5) for t in ("ssdeep", "bytes", "instrucoes", "cfg")}


def grupo(
    positivas: dict[str, float | None],
    negativa: float | None = 0.1,
    *,
    tecnica: str = "bytes",
    familia: str = "f",
    variante: str = "v",
    nulas: tuple[str, ...] = (),
) -> list[Medida]:
    """Todos os pares de uma variante: as notas positivas dadas e uma só nota negativa."""
    return [
        Medida(
            a,
            b,
            variante,
            familia,
            tecnica,
            0,
            positivas[a] if a == b else negativa,
            a == b and a in nulas,
        )
        for a in positivas
        for b in positivas
    ]


def acertando(quantos: int, **campos: str) -> list[Medida]:
    """Doze programas, dos quais `quantos` são reconhecidos e ficam em primeiro."""
    return grupo({nome: 0.9 if i < quantos else 0.0 for i, nome in enumerate(NOMES)}, **campos)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("notas", "esperada"),
    [
        ({"a": 0.2, "b": 0.3, "c": None}, "b"),
        ({"a": 0.3, "b": 0.3}, None),
        ({"a": None, "b": None}, None),
        ({"a": 0.0}, "a"),
    ],
)
def test_vencedora_exige_nota_estritamente_maior(
    notas: dict[str, float | None], esperada: str | None
) -> None:
    assert analisar.vencedora(notas) == esperada


def test_resume_cada_programa_contra_as_negativas() -> None:
    positivas = {"acima": 0.9, "igual": 0.5, "empata": 0.6, "sem": None, "nulo": 1.0}
    medidas = grupo(positivas, 0.6, nulas=("nulo",))
    [celula] = analisar.resumir(medidas, LIMIARES)

    assert {p.nome: (p.reconhecido, p.primeiro, p.empate) for p in celula.programas} == {
        "acima": (True, True, False),
        "igual": (False, False, False),
        "empata": (True, False, True),
        "sem": (False, False, False),
        "nulo": (True, True, False),
    }
    assert [p.nome for p in celula.programas if p.sem_nota] == ["sem"]
    assert [p.nome for p in celula.validos] == ["acima", "igual", "empata", "sem"]
    assert celula.programas[0].margem == pytest.approx(0.3)
    # A variante nula de um programa continua sendo candidata negativa dos outros.
    assert (celula.falsos_positivos, celula.negativos) == (20, 20)


def test_negativa_igual_ao_limiar_nao_e_falso_positivo() -> None:
    [celula] = analisar.resumir(grupo({"a": 1.0, "b": 1.0}, 0.5), LIMIARES)
    assert celula.falsos_positivos == 0


def test_intervalo_reamostra_programas() -> None:
    assert analisar.intervalo([1] * 12) == (12, 12)
    assert analisar.intervalo([0] * 12) == (0, 0)
    # Binomial(12; 0,5): os quantis de 2,5% e 97,5% são 3 e 9.
    assert analisar.intervalo([1, 0] * 6) == (3, 9)
    # Binomial(12; 0,25): P(0) = 3,2%, então o quantil de 2,5% é 0; o de 5% seria 1.
    assert analisar.intervalo([1, 0, 0, 0] * 3) == (0, 6)
    assert analisar.intervalo([]) == (0, 0)


def test_rotulos_embaralhados_levam_o_primeiro_lugar_ao_acaso() -> None:
    perfeita = acertando(12)
    [celula] = analisar.resumir(perfeita, LIMIARES)
    assert sum(p.primeiro for p in celula.programas) == 12
    sorteio = random.Random(1)
    qualquer = [m._replace(nota=sorteio.random(), tecnica="cfg") for m in perfeita]

    fracoes = analisar.acaso(perfeita + qualquer)

    assert fracoes == {
        "bytes": pytest.approx(1 / 12, abs=0.01),
        "cfg": pytest.approx(1 / 12, abs=0.01),
    }
    analisar.conferir_acaso(fracoes, 12)


def test_acerto_acima_do_acaso_com_rotulos_embaralhados_aborta() -> None:
    with pytest.raises(ErroMedida, match="acaso"):
        analisar.conferir_acaso({"bytes": 0.12}, 12)


def cenario(
    *, ordens: list[int], r12: tuple[int, int], o0: int, soma: tuple[int, int]
) -> dict[str, bool]:
    medidas = [
        m
        for i, quantos in enumerate(ordens)
        for m in acertando(quantos, tecnica="ssdeep", familia="ordem", variante=f"ordem-{i}")
    ]
    for tecnica, quantos in zip(("bytes", "instrucoes"), r12, strict=True):
        medidas += acertando(quantos, tecnica=tecnica, familia="r", variante="sem-r12")
    for tecnica in LIMIARES:
        medidas += acertando(o0, tecnica=tecnica, familia="otimizacao", variante="gcc-O0")
    for tecnica, quantos in zip(("cfg", "instrucoes"), soma, strict=True):
        medidas += acertando(quantos, tecnica=tecnica, familia="x", variante="outra")
    # Nada disto pode entrar na soma de H5.
    for familia in ("controle", "ordem", "preenchimento"):
        medidas += acertando(12, tecnica="cfg", familia=familia, variante=f"fora-{familia}")
    decisoes = analisar.decidir(analisar.resumir(medidas, LIMIARES))
    return {hipotese[:2]: caiu for hipotese, _, caiu in decisoes}


def test_hipoteses_se_mantem() -> None:
    # H5 soma também gcc-O0 e sem-r12: 5 + 6 do cfg contra 4 + 5 + 5 de instrucoes.
    assert cenario(ordens=[12, 12, 5, 0, 0], r12=(3, 4), o0=5, soma=(6, 5)) == {
        "H2": False,
        "H3": False,
        "H4": False,
        "H5": False,
    }


def test_hipoteses_caem_no_limite_registrado() -> None:
    assert cenario(ordens=[6, 6, 6, 0, 0], r12=(4, 4), o0=6, soma=(4 + 4, 4)) == {
        "H2": True,
        "H3": True,
        "H4": True,
        "H5": True,
    }


def test_soma_por_programa_ignora_mutacao_nula() -> None:
    medidas = [
        *grupo({"a": 0.9, "b": 0.9}, variante="v1", nulas=("b",)),
        *grupo({"a": 0.9, "b": 0.0}, variante="v2"),
    ]
    celulas = analisar.resumir(medidas, LIMIARES)
    assert analisar.somar_por_programa(celulas, "bytes", lambda p: p.reconhecido) == [2, 0]


def test_primeiro_lugar_so_pelo_tamanho() -> None:
    medidas = [
        *grupo({"a": 1.0, "b": 1.0}, familia="controle", variante="c", nulas=("a", "b")),
        *grupo({"a": 0.9, "b": 0.05}, familia="ordem", variante="v1"),
        *grupo({"a": 0.9, "b": 0.8}, variante="v2"),
    ]
    medidas = [m._replace(tecnica="tamanho") for m in medidas]
    linhas = analisar.linhas_do_tamanho(medidas)
    assert [linha[:2] for linha in linhas] == [["v1", 1], ["v2", 2], ["soma de H5", 2]]


def test_linha_da_tabela() -> None:
    medidas = grupo({"a": 0.9, "b": 0.2, "c": 1.0}, 0.3, nulas=("c",))
    [celula] = analisar.resumir(medidas, LIMIARES)
    linha = analisar.linha_da_celula(celula)
    assert linha[:6] == ["bytes", "f", "v", 1, 2, 1]
    assert linha[8:11] == [0, 6, 1]
    assert linha[13:] == [0, 0, "0.2500"]


def test_curva_de_dose_so_tem_tecnica_que_o_nop_altera() -> None:
    medidas = []
    for quantidade in (1, 32):
        nome = f"nops-{quantidade}"
        medidas += grupo({"a": 1 / quantidade, "b": 0.5}, tecnica="bytes", variante=nome)
        medidas += grupo({"a": 1.0, "b": 1.0}, tecnica="cfg", variante=nome)
    medidas += grupo({"a": 0.7, "b": 0.7}, variante="alinhamento")
    assert analisar.doses_de_nop(medidas, LIMIARES) == [
        figuras.Dose("bytes", 0.5, {"a": {1: 1.0, 32: 1 / 32}, "b": {1: 0.5, 32: 0.5}})
    ]


def test_figuras_saem_iguais_em_duas_execucoes(tmp_path: Path) -> None:
    doses = [figuras.Dose("bytes", 0.2, {"a": {1: 0.9, 2: 0.4}, "b": {1: 0.8, 2: 0.7}})]
    contagens = {("bytes", "v"): (3, 12), ("bytes", "w"): (12, 12)}
    for pasta in (tmp_path / "1", tmp_path / "2"):
        figuras.dose(doses, pasta)
        figuras.mapa([("f", "v"), ("g", "w")], ["bytes"], contagens, contagens, pasta)
    nomes = sorted(caminho.name for caminho in (tmp_path / "1").iterdir())
    assert nomes == ["dose-claro.svg", "dose-escuro.svg", "mapa-claro.svg", "mapa-escuro.svg"]
    for nome in nomes:
        assert (tmp_path / "1" / nome).read_bytes() == (tmp_path / "2" / nome).read_bytes()
