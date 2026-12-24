import random
import subprocess
from pathlib import Path

import pytest

import medir
from cerne.elf import Binario, Funcao
from construir import EXPERIMENTO, Variante, ler_projetos
from medir import ErroMedida, Escolha, Medida

CONTROLE = Variante("repetida", "controle", "gcc", [], "base")
NOPS = Variante("nops", "preenchimento", "gcc", [], "base")
VARIANTES = [Variante("base", "base", "gcc", []), CONTROLE, NOPS]
PROGRAMAS = ["a", "b", "c"]


def corpus_sintetico(projeto: str, variante: str) -> Binario:
    """Programas de instruções de um byte, sorteadas com pesos próprios de cada programa."""
    sorteio = random.Random(projeto)
    opcoes = [bytes([codigo]) for codigo in range(0x50, 0x60)]
    funcoes = [
        b"".join(sorteio.choices(opcoes, [sorteio.random() for _ in opcoes], k=200)) + b"\xc3"
        for _ in range(4)
    ]
    if variante == "nops":
        funcoes = [b"\x90" + funcao for funcao in funcoes]
    tamanho = len(funcoes[0])
    inicios = range(0, 4 * tamanho, tamanho)
    return Binario(b"".join(funcoes), 0, tuple(Funcao(inicio, tamanho) for inicio in inicios))


def medida(
    nota: float | None, *, a: str = "p", b: str = "p", familia: str = "f", **campos: object
) -> Medida:
    padrao = {"variante": "v", "tecnica": "bytes", "parametro": 4, "nula": False}
    return Medida(a, b, familia=familia, nota=nota, **{**padrao, **campos})  # type: ignore[arg-type]


def test_separacao_e_a_registrada_no_metodo() -> None:
    ajuste, teste = medir.separar([projeto.nome for projeto in ler_projetos()])
    texto = " ".join((EXPERIMENTO.parent / "docs/metodo.md").read_text().split())
    assert f"**Ajuste (11):** {', '.join(ajuste)}." in texto
    assert f"**Teste (12):** {', '.join(teste)}." in texto


@pytest.mark.parametrize("tecnica", medir.CANDIDATAS)
def test_controle_sintetico_tem_nota_maxima_em_toda_tecnica(tecnica: str) -> None:
    for parametro in medir.CANDIDATAS[tecnica]:
        medidas = medir.medir(tecnica, parametro, PROGRAMAS, VARIANTES, corpus_sintetico)
        medir.conferir_controle(medidas)
        do_controle = [m for m in medidas if m.familia == "controle" and m.projeto_a == m.projeto_b]
        assert [(m.nota, m.nula) for m in do_controle] == [(1.0, True)] * 3


@pytest.mark.parametrize("nota", [None, 0.999999])
def test_controle_abaixo_do_maximo_aborta(nota: float | None) -> None:
    with pytest.raises(ErroMedida, match="controle"):
        medir.conferir_controle([medida(nota, familia="controle", nula=True)])


def test_controle_ausente_aborta() -> None:
    with pytest.raises(ErroMedida, match="controle"):
        medir.conferir_controle([medida(1.0)])


def test_mede_todos_os_pares_contra_a_base_da_variante() -> None:
    lidos = []

    def ler(projeto: str, variante: str) -> Binario:
        lidos.append((projeto, variante))
        return corpus_sintetico(projeto, variante)

    outra = Variante("outra-base", "base", "gcc", [])
    ordem = Variante("ordem", "ordem", "gcc", [], "outra-base")
    medidas = medir.medir("bytes", 4, PROGRAMAS, [*VARIANTES, outra, ordem], ler)

    assert len(medidas) == 3 * 3 * 3
    assert {(m.variante, m.familia) for m in medidas} == {
        ("repetida", "controle"),
        ("nops", "preenchimento"),
        ("ordem", "ordem"),
    }
    assert {variante for _, variante in lidos} == {
        "base",
        "repetida",
        "nops",
        "outra-base",
        "ordem",
    }
    assert len(lidos) == len(set(lidos))
    [par] = [m for m in medidas if (m.projeto_a, m.projeto_b, m.variante) == ("a", "b", "nops")]
    esperada = medir.CANDIDATAS["bytes"][4].nota(
        corpus_sintetico("a", "base"), corpus_sintetico("b", "nops")
    )
    assert (par.nota, par.nula) == (esperada, False)


def test_referencia_de_tamanho() -> None:
    medidas = medir.medir(medir.TAMANHO, 0, ["a"], VARIANTES, corpus_sintetico)
    # Cada uma das quatro funções de 201 bytes ganha um NOP.
    assert [m.nota for m in medidas] == [1.0, 201 / 202]


def test_tecnica_que_nao_se_aplica_fica_sem_nota() -> None:
    def sem_funcoes(projeto: str, variante: str) -> Binario:
        return Binario(corpus_sintetico(projeto, variante).texto, 0, ())

    medidas = medir.medir("cfg", 2, ["a"], VARIANTES, sem_funcoes)
    assert [m.nota for m in medidas] == [None, None]


def test_limiar_e_a_maior_nota_negativa() -> None:
    medidas = [medida(0.9), medida(0.25, b="q"), medida(0.3, a="q"), medida(None, b="r")]
    assert medir.limiar(medidas) == 0.3


def test_media_da_o_mesmo_peso_a_cada_familia_sem_controle_nem_nulas() -> None:
    medidas = [
        medida(1.0, familia="controle"),
        medida(1.0, familia="x", nula=True),
        # x: 1 de 4, porque igual ao limiar não passa e sem nota não é reconhecido.
        *(medida(nota, familia="x") for nota in (0.6, 0.5, 0.1, None)),
        medida(0.7, familia="y"),
        medida(0.99, familia="y", b="q"),
    ]
    assert medir.media_entre_familias(medidas, 0.5) == (0.25 + 1) / 2


def ajuste_sintetico(tecnica: str, positivas: dict[int, list[float]]) -> list[Medida]:
    medidas = []
    for parametro, notas in positivas.items():
        medidas += [medida(n, tecnica=tecnica, parametro=parametro) for n in notas]
        medidas.append(medida(parametro / 100, tecnica=tecnica, parametro=parametro, b="q"))
    return medidas


def test_escolhe_o_parametro_que_reconhece_mais_e_o_menor_no_empate() -> None:
    medidas = [
        *ajuste_sintetico("bytes", {4: [0.0, 0.0], 6: [0.9, 0.0], 8: [0.0, 0.9]}),
        *ajuste_sintetico("instrucoes", {3: [0.0], 4: [0.0], 5: [0.9]}),
        # A versão sem NOP preferiria 3, mas segue a escolha da outra, com limiar próprio.
        *ajuste_sintetico("instrucoes-sem-nop", {3: [0.9], 4: [0.0], 5: [0.0]}),
    ]
    assert medir.escolher(medidas) == {
        "bytes": Escolha(6, 0.06),
        "instrucoes": Escolha(5, 0.05),
        "instrucoes-sem-nop": Escolha(5, 0.05),
    }


def test_csv_guarda_a_nota_em_precisao_completa(tmp_path: Path) -> None:
    medidas = [medida(0.1 + 0.2), medida(None, b="q"), medida(1 / 3, nula=True)]
    medir.gravar_medidas(tmp_path / "m.csv", medidas)
    assert medir.ler_medidas(tmp_path / "m.csv") == medidas


def test_limiares_gravados_sao_lidos_iguais(tmp_path: Path) -> None:
    escolhas = {"instrucoes-sem-nop": Escolha(3, 0.1 + 0.2), "sha256": Escolha(0, 0.0)}
    medir.gravar_limiares(tmp_path / "l.toml", escolhas)
    assert medir.ler_limiares(tmp_path / "l.toml") == escolhas


def test_teste_e_recusado_sem_etiqueta_ou_com_limiar_alterado(tmp_path: Path) -> None:
    def git(*argumentos: str) -> None:
        identidade = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
        subprocess.run(["git", *identidade, *argumentos], cwd=tmp_path, check=True)

    limiares = tmp_path / "limiares.toml"
    limiares.write_text("[bytes]\n")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "limiares")
    with pytest.raises(ErroMedida, match="etiqueta"):
        medir.exigir_congelamento(limiares)
    git("tag", medir.ETIQUETA)
    medir.exigir_congelamento(limiares)
    limiares.write_text("[bytes]\nlimiar = 0.0\n")
    with pytest.raises(ErroMedida, match="difere"):
        medir.exigir_congelamento(limiares)
