# Resultados

Medidos em 24/12/2026 nos 12 projetos de teste, com parâmetros e limiares congelados na etiqueta
`limiares-congelados` antes da medida. O método, as hipóteses e as correções estão em
[metodo.md](metodo.md). Os números saem de `make experimento`, que grava os arquivos em
`experimento/resultados/`.

## Como ler

- **Reconhecido:** a nota da base de P contra a variante de P passou do limiar.
- **Falso positivo:** a nota da base de P contra a mesma variante de outro programa passou do limiar.
- **Primeiro lugar:** a variante de P teve a maior nota, sem empate, entre os 12 programas. Não usa
  limiar.
- **[a–b]:** intervalo de 95% por reamostragem dos 12 programas. Largura zero, como em 12 [12–12], não é
  certeza: 12 em 12 ainda são compatíveis com uma taxa real de 78%.
- As notas de técnicas diferentes não são comparáveis entre si.
- `ssdeep` e `tlsh` receberam só a seção `.text`, como todas as outras. No uso comum eles recebem o
  arquivo inteiro, com dados, textos e cabeçalhos, e isso não foi medido aqui.

## Total

Soma de 16 variantes, sem o controle, as de ordem e as de preenchimento: 12 programas x 16 = 192 pares
positivos.

| Técnica | Reconhecidos, de 192 | Falsos positivos, de 2.112 | Primeiro lugar, de 192 |
|---|---|---|---|
| `sha256` | 0 [0–0] | 0 | 0 [0–0] |
| `ssdeep` | 5 [0–12] | 0 | 5 [0–12] |
| `tlsh` | 59 [45–72] | 0 | 156 [144–167] |
| `bytes` | 144 [132–156] | 40 | 188 [183–192] |
| `instrucoes` | 119 [116–122] | 0 | 176 [171–181] |
| `instrucoes-sem-nop` | 126 [118–136] | 0 | 175 [169–182] |
| `cfg` | 134 [119–151] | 1 | 183 [167–192] |
| só o tamanho | não se aplica | não se aplica | 137 [115–156] |

A última linha não é uma técnica. Ela escolhe o programa de tamanho de `.text` mais próximo e mostra
quanto do primeiro lugar os 12 programas entregam só por terem tamanhos diferentes. Foi acrescentada
depois de ver os resultados.

## Por variante

Cada célula traz programas reconhecidos, de 12, com o intervalo, e depois da barra os falsos positivos,
de 132 pares. O `sha256` deu 0 / 0 em todas as linhas. O controle não aparece porque ali os 12 pares
positivos são mutação nula; nele, toda técnica deu nota 1 e só `bytes` teve falsos positivos, 6 de 132.

| Variante | `ssdeep` | `tlsh` | `bytes` | `instrucoes` | `instrucoes-sem-nop` | `cfg` |
|---|---|---|---|---|---|---|
| `gcc-O0` | 0 [0–0] / 0 | 0 [0–0] / 0 | 0 [0–0] / 0 | 0 [0–0] / 0 | 0 [0–0] / 0 | 1 [0–3] / 0 |
| `gcc-O1` | 0 [0–0] / 0 | 2 [0–5] / 0 | 12 [12–12] / 2 | 11 [9–12] / 0 | 11 [9–12] / 0 | 11 [9–12] / 0 |
| `gcc-O3` | 0 [0–0] / 0 | 3 [0–6] / 0 | 12 [12–12] / 7 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `gcc-Os` | 0 [0–0] / 0 | 0 [0–0] / 0 | 12 [12–12] / 0 | 11 [9–12] / 0 | 11 [9–12] / 0 | 7 [4–10] / 0 |
| `clang-O0` | 0 [0–0] / 0 | 0 [0–0] / 0 | 0 [0–0] / 0 | 0 [0–0] / 0 | 0 [0–0] / 0 | 1 [0–3] / 0 |
| `clang-O1` | 0 [0–0] / 0 | 0 [0–0] / 0 | 6 [3–9] / 1 | 0 [0–0] / 0 | 1 [0–3] / 0 | 4 [1–7] / 0 |
| `clang-O2` | 0 [0–0] / 0 | 0 [0–0] / 0 | 6 [3–9] / 1 | 0 [0–0] / 0 | 2 [0–5] / 0 | 5 [2–8] / 0 |
| `clang-O3` | 0 [0–0] / 0 | 0 [0–0] / 0 | 6 [3–9] / 1 | 0 [0–0] / 0 | 1 [0–3] / 0 | 3 [0–6] / 0 |
| `clang-Os` | 0 [0–0] / 0 | 0 [0–0] / 0 | 6 [3–9] / 0 | 1 [0–3] / 0 | 4 [1–7] / 0 | 6 [3–9] / 0 |
| `nops-1` | 1 [0–3] / 0 | 12 [12–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `nops-2` | 1 [0–3] / 0 | 12 [12–12] / 0 | 12 [12–12] / 5 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `nops-4` | 1 [0–3] / 0 | 11 [9–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `nops-8` | 1 [0–3] / 0 | 12 [12–12] / 0 | 12 [12–12] / 5 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `nops-16` | 2 [0–5] / 0 | 12 [12–12] / 0 | 12 [12–12] / 5 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `nops-32` | 2 [0–5] / 0 | 10 [7–12] / 0 | 12 [12–12] / 5 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `alinhamento` | 0 [0–0] / 0 | 2 [0–5] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `ordem-1` | 0 [0–0] / 0 | 12 [12–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `ordem-2` | 0 [0–0] / 0 | 11 [9–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `ordem-3` | 0 [0–0] / 0 | 11 [9–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `ordem-4` | 0 [0–0] / 0 | 12 [12–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `ordem-5` | 1 [0–3] / 0 | 12 [12–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `sem-r12` | 1 [0–3] / 0 | 10 [7–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `sem-escalonamento` | 0 [0–0] / 0 | 9 [6–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `sem-inline` | 0 [0–0] / 0 | 7 [4–10] / 0 | 12 [12–12] / 5 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 1 |
| `lto` | 2 [0–5] / 0 | 12 [12–12] / 0 | 12 [12–12] / 6 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `protetor-de-pilha` | 0 [0–0] / 0 | 5 [2–8] / 0 | 12 [12–12] / 5 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `com-frame-pointer` | 0 [0–0] / 0 | 2 [0–5] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |
| `x86-64-v3` | 2 [0–5] / 0 | 9 [6–12] / 0 | 12 [12–12] / 4 | 12 [12–12] / 0 | 12 [12–12] / 0 | 12 [12–12] / 0 |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../experimento/resultados/figuras/mapa-escuro.svg">
  <img alt="Programas reconhecidos e falsos positivos por técnica e variante; os números são os da tabela acima" src="../experimento/resultados/figuras/mapa-claro.svg">
</picture>

## Hipóteses

| | Previsão | Resultado | Situação |
|---|---|---|---|
| H1 | SHA-256 só passa no controle | 0 de 336 pares não nulos | verificação do código, passou |
| H2 | reordenar funções derruba o ssdeep | 0, 0, 0, 0 e 1 de 12 nas cinco sementes | não derrubada |
| H3 | sem o r12, `bytes` reconhece menos que `instrucoes` | 12 de 12 nas duas | **derrubada** |
| H4 | -O0 contra -O2 derruba todas | no máximo 1 de 12 (`cfg`) em `gcc-O0` | não derrubada |
| H5 | `cfg` acerta menos primeiros lugares que `instrucoes` | 183 contra 176, de 192 | **derrubada** |

- **H2.** A outra parte vale por construção e foi conferida: `instrucoes`, `instrucoes-sem-nop` e `cfg`
  deram nota 1 em todos os pares positivos de ordem, e as duas últimas também nos de preenchimento.
- **H3.** A regra conta empate como derrota da hipótese. As duas chegaram ao máximo, e com isso a
  contagem não separa uma da outra. Pelo critério original, que era a mediana da nota, a hipótese não
  cairia: 0,35 em `bytes` e 0,71 em `instrucoes`. Falsos positivos nessa variante: 4 em `bytes`, 0 em
  `instrucoes`.
- **H4.** Vale para o limiar, não para a ordem. Em `gcc-O0`, o primeiro lugar foi 11 de 12 em `bytes`, 10
  em `cfg`, 6 em `instrucoes-sem-nop`, 5 em `instrucoes` e 4 em `tlsh`. Só pelo tamanho, 3.
- **H5.** A diferença, contada programa a programa, é de +7 para o `cfg`, com intervalo de -10 a 19, que
  inclui o zero. O resultado nega a previsão, mas não mostra que o `cfg` confunda menos. A vantagem vem só
  de -O0: +5 em `gcc-O0` e +7 em `clang-O0`. Nas outras 14 variantes a soma é -5.

## Dose de NOP

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../experimento/resultados/figuras/dose-escuro.svg">
  <img alt="Nota de ssdeep, tlsh, bytes e instrucoes contra a quantidade de NOPs na entrada de cada função" src="../experimento/resultados/figuras/dose-claro.svg">
</picture>

- `ssdeep`: um NOP por função já zera a nota em 11 dos 12 programas.
- `tlsh`: a mediana vai de 0,90 com um NOP a 0,81 com 32, e a nota fica abaixo do limiar em 1 programa com
  4 NOPs e em 2 com 32.
- `bytes`: a mediana desce de 0,80 a 0,74 com 8 NOPs e volta a 0,80 com 32.
- `instrucoes`: a mediana desce de 0,97 a 0,78, sempre longe do limiar de 0,07.
- `cfg` e `instrucoes-sem-nop` dão 1 em todas as doses, por construção.

## O que surpreendeu

- **O ssdeep quase não reconheceu nada:** 5 de 192, sendo 3 no menor programa (utf8proc). Como o número é
  baixo, os 736 hashes e as 540.960 comparações entre eles foram conferidos com o ssdeep 2.14.1: nenhuma
  diferença. Isso vale para o `.text` sozinho e não diz que o ssdeep não sirva para triagem de arquivos
  inteiros.
- **Limiar e ordem contam histórias diferentes.** Contra o clang com -O1, -O2, -O3 e -Os, `instrucoes`
  reconheceu 0, 0, 0 e 1 programa, mas pôs o certo em primeiro lugar nos 12, nas quatro variantes. Boa
  parte disso é o limiar único; a conta está na seção seguinte.
- **O tamanho sozinho acerta 137 de 192 primeiros lugares,** e 12 de 12 nas cinco variantes de ordem. Com
  12 candidatas de 6 KB a 801 KB, o primeiro lugar é uma prova fácil.
- **`bytes` depende do tamanho.** Todos os seus falsos positivos envolvem só os seis maiores programas do
  teste (quickjs, brotli, yyjson, lua, lz4 e libexpat), todos maiores que o maior do ajuste. Os mesmos
  seis são os únicos que ele reconhece contra o clang com otimização.
- **Um par decide quase todos os limiares.** Em `tlsh`, `bytes` e nas duas `instrucoes`, a maior nota
  negativa do ajuste é entre cJSON e parson, dois leitores de JSON. Em `cfg`, é entre tinyexpr e sds.
- **32 NOPs prejudicam `bytes` menos que 8.** Uma explicação possível é que 16 e 32 são múltiplos do
  alinhamento de 16 bytes das funções. Não foi testada.

## Quanto depende do limiar (exploratório)

Contas feitas **depois de ver os resultados**, por `make exploratorio`. Servem para entender os números
acima, não para trocá-los: o limiar congelado continua sendo o da medida. Cada célula traz reconhecidos, de
192, e falsos positivos, de 2.112.

**Um limiar por variante.** O limiar único é a maior nota negativa entre todas as variantes, e em
`instrucoes` ela vem de um par compilado com gcc dos dois lados: 0,067. Contra o clang com -O1, -O2, -O3 e
-Os, os negativos do ajuste só chegam a 0,034. A tabela compara o limiar único com um limiar tirado, para
cada variante, só dos pares de ajuste dela.

| Técnica | Limiar único | Limiar por variante |
|---|---|---|
| `tlsh` | 59 / 0 | 112 / 26 |
| `bytes` | 144 / 40 | 175 / 225 |
| `instrucoes` | 119 / 0 | 153 / 15 |
| `instrucoes-sem-nop` | 126 / 0 | 152 / 15 |
| `cfg` | 134 / 1 | 161 / 7 |

Contra o clang nessas quatro variantes, `instrucoes` passa de 0, 0, 0 e 1 para 7 em cada uma, sem falso
positivo. O outro lado: em `gcc-O0` e em `clang-O0` ela passa a reconhecer 3 programas e a errar 7 pares em
cada, e os falsos positivos de `bytes` vão de 40 a 225. O limiar por variante também supõe saber com que
compilador e opções o arquivo foi feito, o que em geral não se sabe.

**Sem um projeto do ajuste.** O limiar é uma única nota máxima, então um par de programas parecidos pode
decidi-lo. A tabela refaz o limiar único sem cada um destes projetos. Tirar qualquer um dos outros sete não
muda nenhum número, e o `ssdeep` não muda com nenhum.

| Técnica | Os 11 | Sem cJSON | Sem parson | Sem tinyexpr | Sem sds |
|---|---|---|---|---|---|
| `tlsh` | 59 / 0 | 89 / 17 | 89 / 17 | 59 / 0 | 59 / 0 |
| `bytes` | 144 / 40 | 152 / 167 | 152 / 167 | 144 / 40 | 144 / 40 |
| `instrucoes` | 119 / 0 | 136 / 5 | 138 / 13 | 119 / 0 | 119 / 0 |
| `instrucoes-sem-nop` | 126 / 0 | 137 / 6 | 141 / 13 | 126 / 0 | 126 / 0 |
| `cfg` | 134 / 1 | 134 / 1 | 134 / 1 | 136 / 1 | 136 / 1 |

O zero de falsos positivos de `tlsh` e das duas `instrucoes` depende, portanto, de o ajuste ter cJSON e
parson, dois leitores de JSON. Não é uma propriedade das técnicas. O `cfg` quase não muda.

## Limites

- São 12 programas de teste em C, de um só tipo de arquivo, e um limiar tirado de 11. O intervalo não inclui
  a incerteza do limiar, que a seção anterior mostra ser grande.
- `ssdeep` e `tlsh` foram medidos só no `.text`, não no arquivo inteiro.
- Os resultados não valem para malware metamórfico. As transformações são opções de compilador.
- O corpus não tem duas versões do mesmo programa nem programas que compartilhem uma biblioteca, que são
  casos comuns fora daqui.
