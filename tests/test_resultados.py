import csv
from pathlib import Path

import pytest

RAIZ = Path(__file__).parent.parent
RESULTADOS = RAIZ / "experimento/resultados"
TECNICAS = ("ssdeep", "tlsh", "bytes", "instrucoes", "instrucoes-sem-nop", "cfg")


def ler(nome: str) -> list[dict[str, str]]:
    with (RESULTADOS / nome).open(newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def contagem(linha: dict[str, str], coluna: str) -> str:
    return f"{linha[coluna]} [{linha[f'{coluna}_min']}–{linha[f'{coluna}_max']}]"


def linhas_do_total(tamanho: str, nao_se_aplica: str) -> dict[str, str]:
    """Início de cada linha da tabela de totais e os números que ela deve ter."""
    linhas = {
        f"| `{x['tecnica']}` |": f" {contagem(x, 'reconhecidos')} | {x['falsos_positivos']} "
        f"| {contagem(x, 'primeiro_lugar')} |"
        for x in ler("total.csv")
    }
    primeiro = contagem(ler("so_tamanho.csv")[-1], "primeiro_lugar")
    linhas[f"| {tamanho} |"] = f" {nao_se_aplica} | {nao_se_aplica} | {primeiro} |"
    return linhas


@pytest.mark.parametrize(
    ("nome", "tamanho", "nao_se_aplica"),
    [
        ("docs/resultados.md", "só o tamanho", "não se aplica"),
        ("README.pt-BR.md", "só o tamanho", "não se aplica"),
        ("README.md", "size only", "n/a"),
    ],
)
def test_totais_dos_textos_sao_os_dos_resultados(
    nome: str, tamanho: str, nao_se_aplica: str
) -> None:
    texto = (RAIZ / nome).read_text().splitlines()
    for inicio, numeros in linhas_do_total(tamanho, nao_se_aplica).items():
        # O README tem uma coluna a mais entre o nome e os números.
        [linha] = [x for x in texto if x.startswith(inicio) and x.endswith("] |")]
        assert linha.endswith(f"|{numeros}")


def test_tabela_por_variante_e_a_dos_resultados() -> None:
    documento = (RAIZ / "docs/resultados.md").read_text().splitlines()
    celulas = {
        (linha["tecnica"], linha["variante"]): linha
        for linha in ler("por_variante.csv")
        if linha["programas"] != "0"
    }
    for variante in {variante for _, variante in celulas}:
        linhas = [celulas[tecnica, variante] for tecnica in TECNICAS]
        textos = [f"{contagem(x, 'reconhecidos')} / {x['falsos_positivos']}" for x in linhas]
        assert f"| `{variante}` | {' | '.join(textos)} |" in documento


def test_tabelas_exploratorias_sao_as_dos_resultados() -> None:
    documento = (RAIZ / "docs/resultados.md").read_text().splitlines()
    unico = {
        (x["tecnica"], x["retirado"]): (int(x["reconhecidos"]), int(x["falsos_positivos"]))
        for x in ler("exploratorio/sem_um_projeto.csv")
    }
    por_variante = [
        (x["tecnica"], int(x["reconhecidos"]), int(x["falsos_positivos"]))
        for x in ler("exploratorio/limiar_por_variante.csv")
    ]
    colunas = ("nenhum", "cJSON", "parson", "tinyexpr", "sds")
    retirados = {retirado for _, retirado in unico}
    for tecnica in TECNICAS[1:]:
        reconhecidos = sum(r for t, r, _ in por_variante if t == tecnica)
        falsos = sum(f for t, _, f in por_variante if t == tecnica)
        todos = "{} / {}".format(*unico[tecnica, "nenhum"])
        assert f"| `{tecnica}` | {todos} | {reconhecidos} / {falsos} |" in documento
        celulas = ["{} / {}".format(*unico[tecnica, retirado]) for retirado in colunas]
        assert f"| `{tecnica}` | {' | '.join(celulas)} |" in documento
        for outro in retirados - set(colunas):
            assert unico[tecnica, outro] == unico[tecnica, "nenhum"]
    assert len({unico["ssdeep", retirado] for retirado in retirados}) == 1
