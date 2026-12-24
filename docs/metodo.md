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
