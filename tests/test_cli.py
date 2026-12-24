import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

import medir
from cerne import cli, tecnicas
from cerne.cli import main
from cerne.elf import Binario, Funcao, carregar
from cerne.tecnicas import LIMIARES, TECNICAS, mais_parecidas
from conftest import Compilar, eh_frame_de, elf_forjado
from verificar import simbolos_de_funcao

FONTE_COM_LACOS = """
int conta(const char *s, char c) {
    int n = 0;
    for (; *s; s++) if (*s == c) n++;
    return n;
}

unsigned mdc(unsigned a, unsigned b) {
    while (b) { unsigned t = a % b; a = b; b = t; }
    return a ? a : 1;
}

int busca(const int *v, int n, int x) {
    int lo = 0, hi = n - 1;
    while (lo <= hi) {
        int m = lo + (hi - lo) / 2;
        if (v[m] == x) return m;
        if (v[m] < x) lo = m + 1; else hi = m - 1;
    }
    return -1;
}

int soma(int a, int b) { return a + b; }
"""


@pytest.fixture
def par(compilar: Compilar, sem_simbolos: Callable[[Path], Path]) -> tuple[str, str]:
    """O mesmo programa com e sem otimização de espaço, os dois sem símbolos."""
    a = sem_simbolos(compilar("-O2", fonte=FONTE_COM_LACOS, nome="a.so"))
    b = sem_simbolos(compilar("-Os", fonte=FONTE_COM_LACOS, nome="b.so"))
    return str(a), str(b)


def test_comparar_lista_todas_as_tecnicas(
    par: tuple[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["comparar", *par]) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0].split() == ["tecnica", "nota", "limiar", "leitura"]
    assert [linha.split()[0] for linha in linhas[1:-2]] == list(TECNICAS)
    assert linhas[1].split(maxsplit=3) == ["sha256", "0,0000", "0,0000", "não passa do limiar"]
    assert "11 projetos em C" in linhas[-1]


def test_comparar_json_traz_as_mesmas_notas_da_biblioteca(
    par: tuple[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["comparar", *par, "--json"]) == 0
    saida = json.loads(capsys.readouterr().out)
    a, b = (carregar(Path(caminho)) for caminho in par)
    assert saida["versao"] == 1
    assert saida["arquivos"] == list(par)
    assert saida["notas"] == {nome: tecnica.nota(a, b) for nome, tecnica in TECNICAS.items()}
    assert saida["limiares"] == LIMIARES


def test_so_nota_maior_que_o_limiar_passa(
    par: tuple[str, str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for limiar, leitura in ((0.999, "acima do limiar"), (1.0, "não passa do limiar")):
        monkeypatch.setitem(LIMIARES, "cfg", limiar)
        assert main(["comparar", par[0], par[0], "--tecnica", "cfg"]) == 0
        assert capsys.readouterr().out.splitlines()[1].endswith(leitura)


def test_ajuda_diz_de_onde_vem_o_limiar(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["comparar", "--help"])
    assert "11 projetos em C" in " ".join(capsys.readouterr().out.split())


def test_parametros_e_limiares_sao_os_congelados(par: tuple[str, str]) -> None:
    escolhas = medir.ler_limiares()
    assert {nome: escolha.limiar for nome, escolha in escolhas.items()} == LIMIARES
    a, b = (carregar(Path(caminho)) for caminho in par)
    for nome, escolha in escolhas.items():
        congelada = medir.CANDIDATAS[nome][escolha.parametro]
        assert TECNICAS[nome].nota(a, b) == congelada.nota(a, b)


def test_comparar_uma_tecnica(par: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["comparar", par[0], par[0], "--tecnica", "cfg", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["notas"] == {"cfg": 1.0}


def test_binario_sem_eh_frame_gera_aviso_e_nota_nao_aplicavel(
    compilar: Compilar, capsys: pytest.CaptureFixture[str]
) -> None:
    caminho = str(compilar("-O2", "-fno-asynchronous-unwind-tables"))
    assert main(["comparar", caminho, caminho, "--tecnica", "cfg"]) == 0
    saida = capsys.readouterr()
    assert re.fullmatch(r"cfg +- +0,\d{4} +não se aplica", saida.out.splitlines()[1])
    assert ".eh_frame" in saida.err


def test_sem_tlsh_instalado_ha_aviso(
    par: tuple[str, str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(TECNICAS, "tlsh")
    assert main(["comparar", *par]) == 0
    assert "tlsh" in capsys.readouterr().err


def test_funcoes_acha_o_par_certo_sem_simbolos(
    compilar: Compilar, sem_simbolos: Callable[[Path], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    a = compilar("-O2", fonte=FONTE_COM_LACOS, nome="a.so")
    b = compilar("-O2", "-ffunction-sections", "-falign-functions=64", fonte=FONTE_COM_LACOS)
    argumentos = [str(sem_simbolos(a)), str(sem_simbolos(b))]
    assert main(["funcoes", *argumentos, "--json", "--min-blocos", "3"]) == 0

    saida = json.loads(capsys.readouterr().out)
    nomes_a = {hex(f.endereco): nome for f, [nome] in simbolos_de_funcao(a).items()}
    nomes_b = {hex(f.endereco): nome for f, [nome] in simbolos_de_funcao(b).items()}
    assert {nomes_a[item["endereco"]] for item in saida["funcoes"]} == {"conta", "mdc", "busca"}
    for item in saida["funcoes"]:
        assert item["blocos"] >= 3
        for tecnica in ("instrucoes", "cfg"):
            assert nomes_b[item[tecnica]["endereco"]] == nomes_a[item["endereco"]]
            assert item[tecnica]["nota"] == 1.0


def test_funcoes_em_texto(par: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["funcoes", *par, "--min-blocos", "1"]) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0].split() == ["funcao", "blocos", "instrucoes", "cfg"]
    assert len(linhas) == 1 + 4


def test_funcoes_sem_eh_frame_e_erro(
    compilar: Compilar, capsys: pytest.CaptureFixture[str]
) -> None:
    caminho = str(compilar("-O2", "-fno-asynchronous-unwind-tables"))
    assert main(["funcoes", caminho, caminho]) == 2
    assert ".eh_frame" in capsys.readouterr().err


@pytest.mark.parametrize("sobra", [0, 1])
def test_funcoes_limita_o_trabalho_pelas_instrucoes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    sobra: int,
) -> None:
    # A: uma função de 30 instruções e uma de 1, que o --min-blocos descarta. B: três de 1.
    # test eax, eax; je +0; 27 push rax; ret  são dois blocos.
    longa = b"\x85\xc0\x74\x00" + b"\x50" * 27 + b"\xc3"
    a, b = tmp_path / "a.so", tmp_path / "b.so"
    a.write_bytes(elf_forjado(longa + b"\xc3", eh_frame_de([len(longa), 1])))
    b.write_bytes(elf_forjado(b"\xc3" * 3, eh_frame_de([1, 1, 1])))
    trabalho = 3 * (30 + cli.CUSTO_FIXO_DO_PAR)
    monkeypatch.setattr(cli, "TRABALHO_MAXIMO", trabalho - sobra)

    codigo = main(["funcoes", str(a), str(b), "--min-blocos", "2"])

    assert codigo == (2 if sobra else 0)
    assert ("--min-blocos" in capsys.readouterr().err) == bool(sobra)


def test_mais_parecidas_informa_empate_e_ausencia() -> None:
    # push; push; ret   push; push; ret   ret; ret; ret
    b = Binario(b"\x50\x53\xc3" * 2 + b"\xc3" * 3, 0, (Funcao(0, 3), Funcao(3, 3), Funcao(6, 3)))
    a = Binario(b"\x51\x52\xc3\xc9\xc9\xc9", 0, (Funcao(0, 3), Funcao(3, 3)))
    resultado = mais_parecidas(tecnicas.ngramas_de_instrucoes(2, com_nop=True), a, b)
    assert resultado == [([Funcao(0, 3), Funcao(3, 3)], 1.0), ([], 0.0)]


@pytest.mark.parametrize("comando", ["comparar", "funcoes"])
def test_arquivo_invalido_sai_com_2(
    par: tuple[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str], comando: str
) -> None:
    ruim = tmp_path / "ruim"
    ruim.write_bytes(b"\x7fELF lixo")
    assert main([comando, par[0], str(ruim)]) == 2
    saida = capsys.readouterr()
    assert saida.out == ""
    assert saida.err.startswith("cerne: ") and str(ruim) in saida.err


@pytest.mark.parametrize("onde", ["carregar", "_comparar"])
def test_falta_de_memoria_sai_com_2_e_mensagem_propria(
    par: tuple[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    onde: str,
) -> None:
    def sem_memoria(*_: object) -> None:
        raise MemoryError

    monkeypatch.setattr(cli, onde, sem_memoria)
    assert main(["comparar", *par]) == 2
    saida = capsys.readouterr()
    assert saida.out == ""
    assert "memória" in saida.err


@pytest.mark.parametrize("comando", ["comparar", "funcoes"])
def test_caminho_nao_leva_sequencia_de_controle_ao_terminal(
    par: tuple[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str], comando: str
) -> None:
    ruim = tmp_path / "mal\x1b[31m\n\u202e\udcffção"
    ruim.touch()
    assert main([comando, par[0], str(ruim)]) == 2
    erro = capsys.readouterr().err
    assert r"mal\x1b[31m\n\u202e\udcffção" in erro
    assert erro.count("\n") == 1
    with pytest.raises(SystemExit):
        main([comando, *par, "sobra\x1b[31m"])
    assert "\x1b" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "argumentos",
    [[], ["comparar"], ["comparar", "a"], ["comparar", "a", "b", "--tecnica", "x"], ["outro"]],
)
def test_uso_incorreto_sai_com_1(argumentos: list[str]) -> None:
    with pytest.raises(SystemExit) as saida:
        main(argumentos)
    assert saida.value.code == 1


def test_pacote_nunca_cria_processo() -> None:
    fontes = Path(cli.__file__).parent.glob("*.py")
    proibido = re.compile(r"\b(subprocess|os\.(system|popen|exec|spawn|fork))")
    assert not [fonte.name for fonte in fontes if proibido.search(fonte.read_text())]
