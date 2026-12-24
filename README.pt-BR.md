# cerne

[![ci](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml) [English](README.md)

Um programa é compilado de novo, com outro compilador ou com outras opções. O SHA-256 muda. Que técnica
de similaridade ainda o reconhece, sem confundi-lo com outros programas?

O `cerne` compara dois arquivos ELF x86-64 com sete técnicas, sem executá-los e sem usar símbolos. O
repositório traz também o experimento que mede essas técnicas: 23 projetos em C, cada um compilado em 32
variantes com opções públicas do gcc, do clang e do lld. Os limiares saíram de 11 projetos e foram
congelados em uma etiqueta do git antes de medir os outros 12.

## Resultado

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="experimento/resultados/figuras/mapa-escuro.svg">
  <img width="720" alt="Mapa de calor dos programas reconhecidos e dos falsos positivos, por técnica e variante de compilação" src="experimento/resultados/figuras/mapa-claro.svg">
</picture>

À esquerda, programas reconhecidos, de 12. À direita, falsos positivos, de 132 pares. `ordem` embaralha
as funções, `nops-N` põe N NOPs no começo de cada uma e `sem-r12` proíbe um registrador.

Totais de 16 variantes, sem as de ordem e as de preenchimento com NOP, que algumas técnicas ignoram por
construção. Entre colchetes, intervalos de 95% por reamostragem dos 12 programas.

| Técnica | Compara | Reconhecidos, de 192 | Falsos positivos, de 2.112 | Primeiro lugar, de 192 |
|---|---|---|---|---|
| `sha256` | bytes exatos | 0 [0–0] | 0 | 0 [0–0] |
| `ssdeep` | hash aproximado | 5 [0–12] | 0 | 5 [0–12] |
| `tlsh` | hash aproximado | 59 [45–72] | 0 | 156 [144–167] |
| `bytes` | sequências de 4 bytes | 144 [132–156] | 40 | 188 [183–192] |
| `instrucoes` | sequências de 5 instruções normalizadas | 119 [116–122] | 0 | 176 [171–181] |
| `instrucoes-sem-nop` | o mesmo, sem os NOPs | 126 [118–136] | 0 | 175 [169–182] |
| `cfg` | forma do grafo de fluxo de controle | 134 [119–151] | 1 | 183 [167–192] |
| só o tamanho | tamanho do `.text`, como referência | não se aplica | não se aplica | 137 [115–156] |

- **O ssdeep reconheceu 5 de 192,** recebendo só a seção `.text`, como todas as técnicas aqui. O uso comum
  dele é com o arquivo inteiro, que não foi medido; o número não diz que ele não sirva para triagem. Hashes
  e notas batem com o ssdeep 2.14.1.
- **`bytes` foi quem mais reconheceu e pagou com 40 falsos positivos,** todos entre os seis maiores
  programas do teste.
- **O tamanho sozinho põe o programa certo em primeiro lugar em 137 de 192 casos.** Com 12 candidatos, o
  primeiro lugar é uma prova fácil; leia essa coluna comparando com a última linha.

O zero de falsos positivos de `tlsh` e das duas `instrucoes` não é uma propriedade das técnicas. Ele depende
de o ajuste ter dois leitores de JSON parecidos. Sem um deles, o cJSON, `tlsh` vai de 59 reconhecidos e 0
falsos positivos para 89 e 17, e `instrucoes`, de 119 e 0 para 136 e 5
([contas exploratórias](docs/resultados.md#quanto-depende-do-limiar-exploratório)).

Duas das quatro previsões escritas antes de medir estavam erradas:

- Sem o registrador r12, `bytes` reconheceria menos programas que `instrucoes`. As duas reconheceram 12 de
  12.
- O `cfg` acertaria menos primeiros lugares que `instrucoes`. Acertou 183 contra 176. A diferença por
  programa é de +7 [-10, 19] e vem só de -O0, então isso não mostra que o `cfg` seja melhor.

Detalhes: [resultados](docs/resultados.md), [método](docs/metodo.md), [segurança](docs/seguranca.md).

## Uso

Precisa do [uv](https://docs.astral.sh/uv/) e de um compilador C++, porque o TLSH é compilado do fonte.

```
uv run --locked --all-extras cerne comparar A B
```

Lua compilado com gcc -O2 contra Lua compilado com clang -O2:

```
tecnica              nota     limiar   leitura
sha256               0,0000   0,0000   não passa do limiar
ssdeep               0,0000   0,0000   não passa do limiar
bytes                0,0993   0,0798   acima do limiar
instrucoes           0,0611   0,0669   não passa do limiar
instrucoes-sem-nop   0,0721   0,0678   acima do limiar
cfg                  0,0881   0,0552   acima do limiar
tlsh                 0,4386   0,6061   não passa do limiar

Limiar: a maior nota entre programas diferentes em 11 projetos em C, compilados com gcc 14 e clang 19.
```

Notas de técnicas diferentes não são comparáveis entre si. `cerne funcoes A B` lista, para cada função de
A, a mais parecida em B; o acerto dele não foi medido.

## Reproduzir

Tempos em uma máquina de 6 núcleos, com 3 processos por vez. O corpus precisa de Docker; a
construção da imagem não está na conta.

| Comando | O que faz | Tempo |
|---|---|---|
| `make test` | roda os testes; precisa de gcc, clang e binutils | menos de 1 min |
| `make corpus` | baixa os fontes fixados, compila os 736 binários e os confere | 25 min |
| `make experimento` | mede os 12 projetos de teste e regrava tabelas e figuras | 7 a 10 min |

`make ajuste` recalcula os limiares, em 3 a 4 min. Só para o exemplo do Lua:
`make corpus RECORTE="--projetos lua --variantes gcc-O2 gcc-O2-repetida clang-O2"`.

## Limites

- Não vale para malware metamórfico. As transformações são opções de compilador; não há empacotamento,
  código lixo nem virtualização.
- São 12 programas de teste, todos em C, e limiares tirados de 11. Os intervalos não incluem a incerteza dos
  limiares.
- `ssdeep` e `tlsh` foram medidos só no `.text`, não no arquivo inteiro.
- O corpus não tem duas versões do mesmo programa nem programas que compartilhem uma biblioteca.

## Trabalho anterior

O [BinKit](https://github.com/SoftSec-KAIST/BinKit), um conjunto de 371.928 binários de 8 arquiteturas, e o
[TikNib](https://github.com/SoftSec-KAIST/TikNib), que avalia características função por função, estudam a
mesma pergunta. Para comparar dois binários na prática, a ferramenta é o
[BinDiff](https://github.com/google/bindiff). Este projeto é um estudo pequeno, feito para entender as
técnicas.

Licença MIT.
