"""Contas feitas depois de ver os resultados. Não decidem hipótese nem mudam o limiar congelado.

Mostram quanto do resultado vem de usar um limiar só para todas as variantes, quanto depende de
quais projetos caíram no ajuste e de onde vem a diferença entre cfg e instrucoes.
"""

from collections.abc import Iterable

from analisar import FAMILIAS_FORA_DA_SOMA, Celula, gravar_tabela, intervalo, resumir
from medir import RESULTADOS, Medida, ler_limiares, ler_medidas, limiar, reconhece

Linha = list[object]


def contar(medidas: Iterable[Medida], corte: float) -> tuple[int, int]:
    """Programas reconhecidos e falsos positivos."""
    acima = [m for m in medidas if reconhece(m.nota, corte)]
    return sum(m.positiva and not m.nula for m in acima), sum(not m.positiva for m in acima)


def limiar_por_variante(ajuste: list[Medida], teste: list[Medida]) -> list[Linha]:
    """Cada variante com o limiar tirado só dos pares de ajuste dela."""
    linhas: list[Linha] = []
    for variante in dict.fromkeys(m.variante for m in teste):
        corte = limiar([m for m in ajuste if m.variante == variante])
        linhas.append(
            [variante, corte, *contar((m for m in teste if m.variante == variante), corte)]
        )
    return linhas


def sem_um_projeto(ajuste: list[Medida], teste: list[Medida]) -> list[Linha]:
    """O limiar único refeito sem cada projeto de ajuste; a primeira linha não tira nenhum."""
    linhas: list[Linha] = []
    for retirado in ["nenhum", *dict.fromkeys(m.projeto_a for m in ajuste)]:
        corte = limiar([m for m in ajuste if retirado not in (m.projeto_a, m.projeto_b)])
        linhas.append([retirado, corte, *contar(teste, corte)])
    return linhas


def diferenca_pareada(celulas: list[Celula]) -> list[Linha]:
    """Primeiros lugares do cfg menos os de instrucoes, por variante e na soma.

    O intervalo reamostra a diferença de cada programa, porque as duas técnicas foram medidas nos
    mesmos programas. Comparar os dois intervalos separados ignoraria isso.
    """
    primeiros = {(c.tecnica, c.variante, p.nome): p.primeiro for c in celulas for p in c.validos}
    diferencas = {
        (variante, nome): primeiro - primeiros["instrucoes", variante, nome]
        for (tecnica, variante, nome), primeiro in primeiros.items()
        if tecnica == "cfg"
    }
    linhas: list[Linha] = [
        [variante, sum(d for (v, _), d in diferencas.items() if v == variante), "", ""]
        for variante in dict.fromkeys(variante for variante, _ in diferencas)
    ]
    nomes = dict.fromkeys(nome for _, nome in diferencas)
    por_programa = [sum(d for (_, n), d in diferencas.items() if n == nome) for nome in nomes]
    return [*linhas, ["soma", sum(por_programa), *intervalo(por_programa)]]


def main() -> None:
    limiares = ler_limiares()
    ajuste = ler_medidas(RESULTADOS / "ajuste.csv")
    teste = [
        m for m in ler_medidas(RESULTADOS / "medidas.csv") if m.familia not in FAMILIAS_FORA_DA_SOMA
    ]
    por_variante: list[Linha] = []
    retirados: list[Linha] = []
    for tecnica, escolha in limiares.items():
        do_ajuste = [m for m in ajuste if (m.tecnica, m.parametro) == (tecnica, escolha.parametro)]
        do_teste = [m for m in teste if m.tecnica == tecnica]
        por_variante += [[tecnica, *x] for x in limiar_por_variante(do_ajuste, do_teste)]
        retirados += [[tecnica, *x] for x in sem_um_projeto(do_ajuste, do_teste)]

    pasta = RESULTADOS / "exploratorio"
    pasta.mkdir(exist_ok=True)
    contagens = ["limiar", "reconhecidos", "falsos_positivos"]
    gravar_tabela(
        pasta / "limiar_por_variante.csv", ["tecnica", "variante", *contagens], por_variante
    )
    gravar_tabela(pasta / "sem_um_projeto.csv", ["tecnica", "retirado", *contagens], retirados)
    gravar_tabela(
        pasta / "cfg_menos_instrucoes.csv",
        ["variante", "diferenca", "diferenca_min", "diferenca_max"],
        diferenca_pareada(resumir(teste, limiares)),
    )


if __name__ == "__main__":
    main()
