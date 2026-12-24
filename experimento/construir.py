"""Baixa os projetos do corpus e os compila em todas as variantes.

`baixar` roda na máquina e `compilar` dentro do contêiner, que só tem a biblioteca padrão.
Nenhum script dos projetos é executado, nem os binários gerados.
"""

import argparse
import os
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

EXPERIMENTO = Path(__file__).resolve().parent
CORPUS = EXPERIMENTO / "corpus"
PROCESSOS = 3


class ErroCorpus(Exception):
    """Falha ao baixar ou compilar; a mensagem começa pelo nome do projeto."""


@dataclass(frozen=True)
class Projeto:
    nome: str
    url: str
    commit: str
    licenca: str
    arquivo_licenca: str
    arquivos: list[str]
    inclusoes: list[str]
    definicoes: list[str] = field(default_factory=list)
    cabecalhos_vazios: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Variante:
    nome: str
    familia: str
    compilador: str
    opcoes: list[str]
    base: str | None = None


Recorte = tuple[list[Projeto], list[Variante]]


def ler_recorte(analisador: argparse.ArgumentParser) -> tuple[argparse.Namespace, Recorte]:
    """Projetos e variantes pedidos na linha de comando; sem pedido, o corpus inteiro."""
    projetos = {projeto.nome: projeto for projeto in ler_projetos()}
    variantes = {variante.nome: variante for variante in ler_variantes()[1]}
    analisador.add_argument("--projetos", nargs="+", choices=projetos, default=list(projetos))
    analisador.add_argument("--variantes", nargs="+", choices=variantes, default=list(variantes))
    argumentos = analisador.parse_args()
    return argumentos, (
        [projetos[nome] for nome in argumentos.projetos],
        [variantes[nome] for nome in argumentos.variantes],
    )


def ler_projetos() -> list[Projeto]:
    dados = tomllib.loads((EXPERIMENTO / "corpus.toml").read_text())
    return [Projeto(**tabela) for tabela in dados["projeto"]]


def ler_variantes() -> tuple[list[str], list[Variante]]:
    dados = tomllib.loads((EXPERIMENTO / "variantes.toml").read_text())
    return dados["opcoes_comuns"], [Variante(**tabela) for tabela in dados["variante"]]


def ambiente_do_git() -> dict[str, str]:
    """Dentro de um hook o git exporta GIT_DIR, e o comando agiria no repositório do hook."""
    return {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}


def baixar(projeto: Projeto, fontes: Path) -> None:
    pasta = fontes / projeto.nome
    pasta.mkdir(parents=True, exist_ok=True)
    # A configuração pessoal do git poderia mudar o conteúdo (autocrlf, filtros).
    ambiente = {**ambiente_do_git(), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}

    def git(*argumentos: str) -> str:
        resultado = subprocess.run(
            ["git", *argumentos], cwd=pasta, env=ambiente, capture_output=True, text=True
        )
        if resultado.returncode != 0:
            raise ErroCorpus(f"{projeto.nome}: git {argumentos[0]}: {resultado.stderr.strip()}")
        return resultado.stdout.strip()

    git("init", "--quiet")
    try:
        git("cat-file", "-e", projeto.commit)
    except ErroCorpus:
        git("fetch", "--quiet", "--depth=1", projeto.url, projeto.commit)
    git("reset", "--quiet", "--hard", projeto.commit)
    git("clean", "--quiet", "-ffdx")
    if not (pasta / projeto.arquivo_licenca).is_file():
        raise ErroCorpus(f"{projeto.nome}: licença não encontrada em {projeto.arquivo_licenca}")


def _fontes_do_projeto(projeto: Projeto, pasta: Path) -> list[str]:
    fontes = []
    for padrao in projeto.arquivos:
        # A ordem dos arquivos define a ordem das funções no .text.
        achados = sorted(str(caminho.relative_to(pasta)) for caminho in pasta.glob(padrao))
        if not achados:
            raise ErroCorpus(f"{projeto.nome}: nenhum arquivo em {padrao}")
        fontes += achados
    return fontes


def compilar(projeto: Projeto, variante: Variante, comuns: list[str], corpus: Path) -> None:
    """Gera gabarito/P/V.so, com símbolos, e binarios/P/V.so, sem eles."""
    relativo = Path(projeto.nome, f"{variante.nome}.so")
    gabarito, binario = corpus / "gabarito" / relativo, corpus / "binarios" / relativo
    for saida in (gabarito, binario):
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.unlink(missing_ok=True)

    pasta = corpus / "fontes" / projeto.nome
    with tempfile.TemporaryDirectory() as vazios:
        for cabecalho in projeto.cabecalhos_vazios:
            Path(vazios, cabecalho).touch()
        comando = [
            variante.compilador,
            *comuns,
            *variante.opcoes,
            *(f"-D{definicao}" for definicao in projeto.definicoes),
            *(f"-I{inclusao}" for inclusao in [*projeto.inclusoes, vazios]),
            *("-o", str(gabarito)),
            *_fontes_do_projeto(projeto, pasta),
        ]
        for passo in (comando, ["strip", "--strip-all", "-o", str(binario), str(gabarito)]):
            resultado = subprocess.run(passo, cwd=pasta, capture_output=True, text=True)
            if resultado.returncode != 0:
                gabarito.unlink(missing_ok=True)
                raise ErroCorpus(f"{projeto.nome} {variante.nome}: {resultado.stderr.strip()}")


def _executar(tarefas: Iterable[Callable[[], None]]) -> int:
    """Roda tudo mesmo que algo falhe, para listar todas as falhas de uma vez."""
    with ThreadPoolExecutor(PROCESSOS) as executor:
        futuros = [executor.submit(tarefa) for tarefa in tarefas]
    falhas = 0
    for futuro in futuros:
        erro = futuro.exception()
        if isinstance(erro, ErroCorpus):
            falhas += 1
            print(f"FALHA {erro}", file=sys.stderr)
        elif erro is not None:
            raise erro
    print(f"{len(futuros) - falhas} de {len(futuros)} concluídos, {falhas} falhas")
    return 1 if falhas else 0


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("etapa", choices=["baixar", "compilar"])
    argumentos, (projetos, variantes) = ler_recorte(analisador)
    if argumentos.etapa == "baixar":
        return _executar(lambda p=p: baixar(p, CORPUS / "fontes") for p in projetos)
    comuns, _ = ler_variantes()
    return _executar(
        lambda p=p, v=v: compilar(p, v, comuns, CORPUS) for p in projetos for v in variantes
    )


if __name__ == "__main__":
    sys.exit(main())
