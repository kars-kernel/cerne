# Uso com arquivos não confiáveis

O `cerne` lê os dois arquivos, não os executa e não cria processos. Um arquivo malformado termina com
uma mensagem e código 2.

## Tetos

| O que | Teto | Por quê |
|---|---|---|
| Arquivo | 64 MB | é lido inteiro para a memória |
| `.text` | 2 MB | o maior do corpus tem 1,24 MB |
| `.eh_frame` | 2 MB | o maior do corpus tem 0,11 MB |
| Seções | 256 | o corpus tem no máximo 22 |
| Instruções por função | 100.000 | o capstone aloca a função inteira de uma vez |
| Trabalho de `cerne funcoes` | 2 bilhões | funções de B x (instruções das escolhidas de A + 20 por função) |

## Tempo e memória no pior caso

Medidos com arquivos forjados no limite dos tetos, três medições ao mesmo tempo em um processador de
seis núcleos:

| Comando | Tempo | Memória |
|---|---|---|
| `cerne comparar` | 5 min 42 s | 1,1 GB |
| `cerne funcoes --min-blocos 1` | 7 min 3 s | 0,4 GB |

São medidas, não garantias: outra entrada ou outra máquina pode passar disso. O programa não tem limite
de tempo próprio. Com arquivos de origem desconhecida, imponha os dois limites por fora:

```sh
(ulimit -v 4000000; timeout 900 cerne comparar A B)
```

Se a memória acabar, o programa avisa e sai com 2. Com um `ulimit -v` abaixo de uns 250 MB, o processo
pode morrer antes de conseguir avisar.
