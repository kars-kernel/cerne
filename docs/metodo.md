# Método

Registro feito em 23/12/2026, **antes de calcular qualquer nota de similaridade no corpus**. O que
estiver errado nas hipóteses fica aqui; correções entram como texto novo, com data.

## Pergunta

Dado o binário de um programa, a técnica T o reconhece depois da transformação M, sem confundi-lo
com outros programas compilados do mesmo jeito?

As transformações são opções públicas do gcc, do clang e do lld. O repositório não tem código que
altere binário, assembly ou fonte. Por isso os resultados **não valem para malware metamórfico**: no
máximo são um limite otimista para ele.

## O que as técnicas recebem

Todas recebem os mesmos bytes, a seção `.text` de um binário sem símbolos. As fronteiras de função
vêm do `.eh_frame`, que o `strip` preserva.

| Técnica | Cálculo |
|---|---|
| `sha256` | 1 se igual, 0 se diferente |
| `ssdeep` | nota do ssdeep dividida por 100 |
| `tlsh` | 100 / (100 + distância); só a ordem importa |
| `bytes` | Jaccard dos conjuntos de n-gramas de bytes |
| `instrucoes` | Jaccard ponderado dos n-gramas de instruções normalizadas, com NOP |
| `instrucoes-sem-nop` | o mesmo, descartando NOP |
| `cfg` | Jaccard ponderado dos rótulos de Weisfeiler-Lehman |

Escolhas que mudam o resultado e por isso ficam registradas:

- **ssdeep.** O hash é do ppdeep. A comparação é própria, porque a do ppdeep cobra 1 por caractere
  trocado e a do ssdeep cobra 2, o que infla as notas. A versão daqui bate com o ssdeep 2.14.1 nos 45
  pares de `tests/dados/ssdeep.txt`.
- **Token.** Mnemônico mais tipo e tamanho de cada operando (`mov r64 m64`). Função com menos de n
  instruções não gera n-grama e não conta.
- **NOP.** Descartá-lo torna a técnica imune à mutação de NOP por construção. As duas variantes são
  relatadas lado a lado.
- **Blocos.** Além de salto e retorno, `ud2` e `hlt` encerram o bloco sem sucessor: a execução não
  passa deles. Uma chamada a função que não retorna (`abort`) não é reconhecida e deixa uma aresta
  falsa para a instrução seguinte.
- **Salto indireto.** Fica sem sucessores. É uma perda real em `switch` com tabela.
- **Rótulo do CFG.** Começa com grau de entrada, grau de saída e número de chamadas, limitados a 3.
  Cada rodada junta o rótulo do bloco aos dos sucessores e dos predecessores, separados, para guardar
  a direção. Contam só os rótulos da última rodada.

## Corpus

São 23 projetos em C, fixados por commit em `experimento/corpus.toml`, e 31 variantes: 2 bases e 29
transformações, em `experimento/variantes.toml`. A compilação roda em `debian:trixie-slim`, com gcc
14.2.0, clang e lld 19.1.7; o digest da imagem e a data dos pacotes estão no `Dockerfile`. Cada
programa vira uma biblioteca compartilhada com `-nostdlib`, para que trechos estáticos da libc e da
libgcc não apareçam em vários deles.

Resultado de `make corpus`:

- 713 binários, nenhuma falha. O `.text` em gcc -O2 vai de 5.941 bytes (utf8proc) a 801.474
  (quickjs).
- As 148.450 funções lidas do `.eh_frame` coincidem com os símbolos, e todas desmontam até o fim.
- A recompilação idêntica repetiu o `.text` nos 23 projetos. É o controle: ali toda técnica deve dar
  nota máxima.
- Nenhuma mutação nula nas outras 28 variantes.
- Três sequências de mnemônicos com 20 instruções ou mais se repetem entre projetos: uma função que
  repassa argumentos variáveis (`gzprintf`, `sdscatprintf`, `parson_sprintf`) e duas quantidades de
  chamadas seguidas a `__assert_fail`, que o gcc põe na parte fria da função. Não há cópia de código,
  mas o `assert` é um trecho comum aos programas que o usam e aproxima um pouco os negativos.
- Em gcc -O2 há 714 saltos indiretos em 124.874 blocos.

Programas com menos de 4.096 bytes de `.text` ficaram de fora, porque neles o ssdeep não é confiável e
o resultado mediria tamanho.

## Separação

Projetos ordenados pelo SHA-256 do nome usado em `corpus.toml`. A regra é mecânica para que a divisão
não possa ser escolhida.

- **Ajuste (11):** tinyexpr, microui, zlib, cJSON, sds, fe, libtommath, parson, btree.c, BLAKE3,
  libyaml.
- **Teste (12):** quickjs, Monocypher, mpc, yyjson, tomlc99, QR-Code-generator, brotli, utf8proc,
  md4c, libexpat, lz4, lua.

No ajuste se escolhem `n` dos n-gramas de bytes (4, 6, 8) e de instruções (3, 4, 5), as rodadas de
Weisfeiler-Lehman (1, 2, 3) e o limiar de cada técnica: o menor que não aceita nenhum par negativo.
Os valores são congelados com etiqueta no git antes de calcular o teste. Os que estão no código hoje
(4, 4 e 2) são provisórios.

## Medidas

A unidade é o programa, não o par.

- **Par positivo:** base de P contra variante de P.
- **Par negativo:** base de P contra a mesma variante de Q, para que a técnica não acerte por
  reconhecer o compilador.
- **Mutação nula:** variante com `.text` idêntico ao da base. Sai da conta e é relatada à parte.

Por técnica e variante, no teste: sobrevivência (programas acima do limiar), falsos positivos,
primeiro lugar (a variante certa é a mais parecida entre as 12) e margem (nota do positivo menos a do
melhor negativo). Intervalos por bootstrap sobre os programas, com semente fixa.

## Hipóteses

São palpites, não resultados. A coluna da direita diz o que as derruba.

| | Hipótese | Está errada se |
|---|---|---|
| H1 | O SHA-256 só passa no controle. | ele reconhecer algum programa em mutação não nula |
| H2 | Reordenar funções quase não afeta n-gramas de instruções nem CFG, e derruba o ssdeep. | `instrucoes` ou `cfg` perderem algum programa nas variantes de ordem, ou o ssdeep reconhecer metade ou mais |
| H3 | Trocar registradores afeta bytes mais que instruções normalizadas. | em `sem-r12`, a mediana de `bytes` não for menor que a de `instrucoes` |
| H4 | -O0 contra -O2 derruba todas, inclusive o CFG, porque o inlining muda a forma. | alguma técnica reconhecer metade ou mais dos programas em `gcc-O0` |
| H5 | O CFG sozinho confunde mais programas diferentes do que os n-gramas de instruções. | o `cfg` acertar o primeiro lugar tanto quanto `instrucoes` ou mais, somadas as variantes |

## O que já se sabia ao escrever isto

- As mutações nulas e o código comum da seção Corpus foram contados antes; nenhum dos dois é nota de
  similaridade.
- Durante o desenvolvimento as técnicas rodaram em programas de teste e em dois executáveis do
  sistema fora do corpus (`make` e `bash`).
- O autor conhece as mutações e escolheu a normalização. As hipóteses escritas antes e a variante
  `instrucoes` com NOP servem para que isso não passe por descoberta.

## Limites

- São 23 programas em C, de um só tipo de arquivo. Os intervalos serão largos.
- Não há predicado opaco, código lixo, virtualização nem empacotamento.
- A desmontagem é linear. Dados no meio do código virariam instruções falsas.

## Correções antes de medir (24/12/2026)

Uma revisão do código e deste texto, feita **antes de qualquer nota no corpus**, levou às mudanças
abaixo. As seções anteriores ficam como estavam; onde houver conflito, vale esta.

### No código e no corpus

- **Blocos só de NOP.** O preenchimento que o compilador põe entre um `jmp` e um laço alinhado virava
  um bloco inalcançável com uma aresta falsa para o laço. Agora todo bloco só de NOP com sucessor é
  removido, e quem chegava nele passa a chegar no bloco seguinte. Se a entrada da função for um bloco
  desses, a função passa a começar no seguinte. A mudança depende da variante, e por isso a versão
  anterior mediria alinhamento como se fosse forma:

  | Variante | Blocos antes | Blocos depois | Removidos |
  |---|---|---|---|
  | `gcc-O0` | 136.504 | 134.164 | 1,7% |
  | `gcc-O1` | 107.276 | 106.423 | 0,8% |
  | `gcc-O2` | 124.874 | 110.414 | 11,6% |
  | `gcc-O3` | 156.627 | 140.001 | 10,6% |
  | `gcc-Os` | 94.217 | 94.217 | 0,0% |
  | `clang-O0` | 162.218 | 162.218 | 0,0% |
  | `clang-O1` | 136.900 | 132.237 | 3,4% |
  | `clang-O2` | 132.476 | 128.857 | 2,7% |
  | `clang-O3` | 141.510 | 137.347 | 2,9% |
  | `clang-Os` | 106.047 | 106.047 | 0,0% |
  | `gcc-O2-lld` | 124.876 | 110.414 | 11,6% |
  | `gcc-O2-sem-ipa-ra` | 124.882 | 110.430 | 11,6% |
  | `nops-4` | 124.863 | 110.430 | 11,6% |
  | `alinhamento` | 124.923 | 110.414 | 11,6% |

  A contagem de saltos indiretos em gcc -O2 não muda: 714, agora em 110.414 blocos.
- **Base das variantes de NOP.** O `-fpatchable-function-entry` desliga também a alocação de
  registradores entre funções (`-fipa-ra`), e em 16 dos 23 projetos o código mudava além dos NOPs. As
  variantes `nops-*` agora têm como base `gcc-O2-sem-ipa-ra`, e `make verificar` confere que só os
  NOPs diferem. São 32 variantes: 3 bases e 29 transformações, 736 binários e 153.073 funções.
- **LTO.** Sai da família `inlining` e forma a família `ligacao`. Em 11 dos 23 projetos há um só
  arquivo, e o LTO não tem o que juntar.
- **ssdeep.** A nota 100 exige as duas assinaturas iguais; antes bastava a primeira. A conferência com
  o ssdeep 2.14.1 passou de 45 para 65 pares.
- **Efeito das variantes.** `make verificar` falha se `sem-r12` ainda usar r12 ou se duas sementes de
  ordem derem o mesmo `.text`.

### Regras de medida

- **Reconhecer.** A técnica reconhece o programa se a nota for **maior** que o limiar. O limiar é a
  maior nota negativa do ajuste, um por técnica e conjunto de parâmetros, em precisão completa. Par
  sem nota (a técnica não se aplica) conta como não reconhecido e é relatado à parte.
- **Parâmetros.** Vence o valor com a maior média, entre famílias, da fração de pares positivos não
  nulos reconhecidos no ajuste, sem o controle. No empate, o menor valor. `instrucoes` e
  `instrucoes-sem-nop` usam o mesmo n, escolhido pela versão com NOP.
- **Primeiro lugar.** Só quando a nota do par positivo é estritamente maior que todas as negativas.
  Empates são relatados.
- **Base.** É sempre a da variante, também nos pares negativos: as de ordem usam `gcc-O2-lld` e as de
  NOP, `gcc-O2-sem-ipa-ra`. Uma variante nula de Q continua valendo como negativo para P.
- **Bootstrap.** Reamostra só os resultados por programa, com as candidatas e o limiar fixos. Não
  inclui, portanto, a incerteza da escolha do limiar.
- **Margem.** Não é comparada entre técnicas, porque as escalas são diferentes.

### Hipóteses

- **H1** deixa de ser hipótese e vira verificação do código: SHA-256 igual é o mesmo que `.text` igual.
- **H2.** A parte de `instrucoes` e `cfg` vale por construção, já que as duas somam contagens por função
  sem olhar a ordem. O mesmo ocorre com NOP para `cfg` e `instrucoes-sem-nop`. Esses resultados serão
  apresentados como verificação, não como descoberta. A parte do ssdeep continua hipótese: está errada
  se ele reconhecer 6 ou mais dos 12 programas em pelo menos 3 das 5 sementes.
- **H3** passa a comparar programas reconhecidos em `sem-r12`, e não medianas de escalas diferentes. Está
  errada se `bytes` reconhecer tantos programas quanto `instrucoes`, ou mais. A opção não só troca
  registradores: com um a menos, o compilador também cria acessos à pilha.
- **H4** fica só com a previsão, que -O0 contra -O2 derruba todas. A causa citada, o inlining, é
  conjectura que este experimento não testa.
- **H5** soma as variantes sem o controle, as de ordem e as de NOP, e compara `cfg` com `instrucoes` com
  NOP.

### Escopo e limites

- **Experimento por função: cortado desta versão.** O comando `cerne funcoes` fica, sem afirmação de
  desempenho.
- As partes `.cold`, que o gcc separa do corpo da função, têm FDE próprio e contam como funções
  separadas.

### Como as regras foram programadas

Decisões de detalhe, também tomadas antes de rodar `make ajuste`:

- O limiar olha os pares negativos das 29 variantes, incluindo o controle, cujos negativos comparam a
  base de P com a base de Q.
- As médias entre famílias são calculadas com frações exatas, para que o arredondamento não desfaça um
  empate.
- As candidatas ao primeiro lugar são sempre as 12 do teste. Uma candidata sem nota não concorre.
- Falsos positivos são contados em pares: 12 bases contra 11 outros programas dão 132 por variante.
- "As de NOP", em H5, é a família `preenchimento` inteira, com `alinhamento`.
- O intervalo é de 95%, por percentis de 10.000 reamostragens com semente fixa. Quando todos os
  programas dão o mesmo resultado, a reamostragem não tem o que variar e o intervalo tem largura zero.
  Isso não é certeza: 12 acertos em 12 ainda são compatíveis com uma taxa real de 78% (limite unilateral
  de 95%, 0,05 elevado a 1/12).
- `analisar.py` para se a recompilação idêntica não tiver nota máxima em toda técnica ou se, com os
  nomes dos programas embaralhados, o primeiro lugar passar de 1/12 mais 0,02.
- `medir.py teste` recusa rodar se `limiares.toml` não for o da etiqueta `limiares-congelados`.

## Ajuste e teste (24/12/2026)

`make ajuste` escolheu n = 4 em `bytes`, n = 5 nas duas `instrucoes` e 2 rodadas em `cfg`. Os valores
estão em `experimento/limiares.toml`, na etiqueta `limiares-congelados`, e substituem os provisórios da
seção Separação. As notas do ajuste estão em `experimento/resultados/ajuste.csv`. Os resultados estão em
[resultados.md](resultados.md).

Nenhum erro foi achado depois do teste, e nenhuma nota mudou. O que foi acrescentado **depois de ver os
resultados**, e por isso é exploratório:

- A referência que escolhe o programa só pelo tamanho do `.text` (`so_tamanho.csv`). O primeiro lugar saiu
  alto em quase todas as técnicas, e faltava saber quanto disso vinha do tamanho.
- A conferência dos 736 hashes do ppdeep e das 540.960 comparações entre eles com o ssdeep 2.14.1, porque
  o `ssdeep` reconheceu 5 de 192. Não houve diferença. Ela não faz parte de `make experimento`.
- As medianas de `sem-r12` pelo critério original de H3.

## Correções depois dos resultados (24/12/2026)

Uma segunda revisão refez as notas, os limiares e as contas com código independente e não achou diferença.
Limiares, notas e contagens continuam os mesmos. Mudou o seguinte:

- **O controle dos rótulos embaralhados foi removido.** Ele sorteava os nomes sem olhar para a escolha da
  análise, e por isso dava cerca de 1/12 com qualquer regra, até com uma que escolhesse a menor nota. Um
  controle que não consegue falhar não controla nada. Fica valendo o outro, o da recompilação idêntica.
- **Contas exploratórias.** `make exploratorio` refaz as contagens com um limiar por variante e sem cada
  projeto do ajuste, e calcula a diferença pareada de H5. A regra de H5 continua a registrada antes.
- **Escopo de `ssdeep` e `tlsh`.** Os textos passaram a dizer que os dois receberam só o `.text`, e que o
  uso comum, com o arquivo inteiro, não foi medido.

A etiqueta `limiares-congelados` precisa ir junto com o repositório publicado, porque `make experimento`
recusa medir sem ela. Um `git push` comum não envia etiquetas: use `git push origin limiares-congelados`.
Ela aponta para um commit anterior ao teste e não deve ser recriada.
