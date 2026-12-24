import re
import subprocess
from pathlib import Path

import pytest

import construir
from construir import ErroCorpus, Projeto, Variante

EXPERIMENTO = Path(construir.__file__).parent

GCC_O2 = Variante(nome="gcc-O2", familia="base", compilador="gcc", opcoes=["-O2"])


def git(pasta: Path, *argumentos: str) -> str:
    identidade = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
    return subprocess.run(
        ["git", *identidade, *argumentos], cwd=pasta, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def origem(tmp_path: Path) -> Path:
    pasta = tmp_path / "origem"
    pasta.mkdir()
    (pasta / "a.c").write_text("int f(int x) { return x + VALOR; }\n")
    (pasta / "LICENSE").write_text("MIT\n")
    git(pasta, "init", "-q")
    git(pasta, "add", ".")
    git(pasta, "commit", "-qm", "um")
    return pasta


def projeto(origem: Path, **campos: object) -> Projeto:
    padrao = {
        "nome": "exemplo",
        "url": origem.as_uri(),
        "commit": git(origem, "rev-parse", "HEAD"),
        "licenca": "MIT",
        "arquivo_licenca": "LICENSE",
        "arquivos": ["*.c"],
        "inclusoes": ["."],
        "definicoes": ["VALOR=3"],
    }
    return Projeto(**{**padrao, **campos})  # type: ignore[arg-type]


def test_corpus_tem_23_projetos_fixados_por_commit_completo() -> None:
    projetos = construir.ler_projetos()
    assert len({p.nome for p in projetos}) == len(projetos) == 23
    assert all(re.fullmatch(r"[0-9a-f]{40}", p.commit) for p in projetos)
    assert all(p.licenca and p.arquivo_licenca for p in projetos)


def test_toda_variante_tem_base_existente() -> None:
    _, variantes = construir.ler_variantes()
    nomes = [v.nome for v in variantes]
    assert len(set(nomes)) == len(nomes)
    bases = {v.nome for v in variantes if v.familia == "base"}
    assert all((v.base is None) == (v.familia == "base") for v in variantes)
    assert {v.base for v in variantes if v.base} == bases


def test_baixar_deixa_o_commit_pedido(origem: Path, tmp_path: Path) -> None:
    alvo = projeto(origem)
    (origem / "a.c").write_text("alterado depois\n")
    git(origem, "commit", "-qam", "dois")

    construir.baixar(alvo, tmp_path / "fontes")

    assert git(tmp_path / "fontes/exemplo", "rev-parse", "HEAD") == alvo.commit
    assert "VALOR" in (tmp_path / "fontes/exemplo/a.c").read_text()


def test_baixar_dentro_de_um_hook_nao_toca_no_repositorio_do_hook(
    origem: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alheio = tmp_path / "alheio"
    alheio.mkdir()
    git(alheio, "init", "-q")
    (alheio / "trabalho.txt").write_text("commitado\n")
    git(alheio, "add", ".")
    git(alheio, "commit", "-qm", "alheio")
    (alheio / "trabalho.txt").write_text("não commitado\n")
    alvo, cabeca = projeto(origem), git(alheio, "rev-parse", "HEAD")

    # É o que o git exporta para um hook.
    with monkeypatch.context() as ambiente:
        ambiente.setenv("GIT_DIR", str(alheio / ".git"))
        ambiente.setenv("GIT_WORK_TREE", str(alheio))
        ambiente.setenv("GIT_INDEX_FILE", str(alheio / ".git/index"))
        construir.baixar(alvo, tmp_path / "fontes")

    assert (alheio / "trabalho.txt").read_text() == "não commitado\n"
    assert git(alheio, "rev-parse", "HEAD") == cabeca
    assert git(tmp_path / "fontes/exemplo", "rev-parse", "HEAD") == alvo.commit


def test_baixar_de_novo_desfaz_alteracao_local(origem: Path, tmp_path: Path) -> None:
    alvo = projeto(origem)
    construir.baixar(alvo, tmp_path / "fontes")
    fonte = tmp_path / "fontes/exemplo/a.c"
    original = fonte.read_text()
    fonte.write_text("mexido\n")
    (fonte.parent / "sobra.c").write_text("int sobra;\n")

    construir.baixar(alvo, tmp_path / "fontes")

    assert fonte.read_text() == original
    assert not (fonte.parent / "sobra.c").exists()


@pytest.mark.parametrize("campos", [{"commit": "0" * 40}, {"arquivo_licenca": "COPYING"}])
def test_baixar_falha_sem_commit_ou_sem_licenca(
    origem: Path, tmp_path: Path, campos: dict[str, str]
) -> None:
    with pytest.raises(ErroCorpus, match="exemplo"):
        construir.baixar(projeto(origem, **campos), tmp_path / "fontes")


def test_compilar_gera_binario_e_gabarito(origem: Path, tmp_path: Path) -> None:
    alvo = projeto(origem)
    construir.baixar(alvo, tmp_path / "fontes")

    construir.compilar(alvo, GCC_O2, ["-g", "-fPIC", "-shared", "-nostdlib"], tmp_path)

    def tem_simbolos(caminho: Path) -> bool:
        secoes = subprocess.run(["readelf", "-SW", caminho], capture_output=True, text=True).stdout
        return ".symtab" in secoes

    assert tem_simbolos(tmp_path / "gabarito/exemplo/gcc-O2.so")
    assert not tem_simbolos(tmp_path / "binarios/exemplo/gcc-O2.so")


def test_compilar_usa_cabecalho_vazio_no_lugar_do_gerado(origem: Path, tmp_path: Path) -> None:
    (origem / "a.c").write_text('#include "config.h"\nint f(void) { return VALOR; }\n')
    git(origem, "commit", "-qam", "dois")
    alvo = projeto(origem, cabecalhos_vazios=["config.h"])
    construir.baixar(alvo, tmp_path / "fontes")
    construir.compilar(alvo, GCC_O2, ["-fPIC", "-shared", "-nostdlib"], tmp_path)
    assert (tmp_path / "binarios/exemplo/gcc-O2.so").exists()


def test_falha_de_compilacao_nao_deixa_binario_antigo(origem: Path, tmp_path: Path) -> None:
    construir.baixar(projeto(origem), tmp_path / "fontes")
    antigos = [tmp_path / pasta / "exemplo/gcc-O2.so" for pasta in ("binarios", "gabarito")]
    for antigo in antigos:
        antigo.parent.mkdir(parents=True)
        antigo.write_bytes(b"antigo")

    with pytest.raises(ErroCorpus, match=r"(?s)exemplo gcc-O2: .*VALOR"):
        construir.compilar(projeto(origem, definicoes=[]), GCC_O2, ["-shared"], tmp_path)

    assert not any(antigo.exists() for antigo in antigos)


def test_padrao_sem_arquivo_correspondente_e_erro(origem: Path, tmp_path: Path) -> None:
    alvo = projeto(origem, arquivos=["a.c", "sumiu/*.c"])
    construir.baixar(alvo, tmp_path / "fontes")
    with pytest.raises(ErroCorpus, match=r"sumiu/\*\.c"):
        construir.compilar(alvo, GCC_O2, ["-shared"], tmp_path)
