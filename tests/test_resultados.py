import csv
from pathlib import Path

RAIZ = Path(__file__).parent.parent
RESULTADOS = RAIZ / "experimento/resultados"
TECNICAS = ("ssdeep", "tlsh", "bytes", "instrucoes", "instrucoes-sem-nop", "cfg")


def ler(nome: str) -> list[dict[str, str]]:
    with (RESULTADOS / nome).open(newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def contagem(linha: dict[str, str], coluna: str) -> str:
    return f"{linha[coluna]} [{linha[f'{coluna}_min']}–{linha[f'{coluna}_max']}]"


def test_tabelas_do_documento_sao_as_dos_resultados() -> None:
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
    for x in ler("total.csv"):
        reconhecidos, primeiro = contagem(x, "reconhecidos"), contagem(x, "primeiro_lugar")
        esperada = f"| `{x['tecnica']}` | {reconhecidos} | {x['falsos_positivos']} | {primeiro} |"
        assert esperada in documento
    primeiro = contagem(ler("so_tamanho.csv")[-1], "primeiro_lugar")
    assert f"| só o tamanho | não se aplica | não se aplica | {primeiro} |" in documento
