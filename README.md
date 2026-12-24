# cerne

[![ci](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml) [Português](README.pt-BR.md)

A program is compiled again with another compiler, or with other flags. Its SHA-256 changes. Which
similarity technique still recognizes it, without confusing it with other programs?

`cerne` compares two x86-64 ELF files with seven techniques, without running them and without using
symbols. This repository also holds the experiment that measures those techniques: 23 C projects, each
compiled in 32 variants with public gcc, clang and lld options. The thresholds were set on 11 projects
and frozen in a git tag before the other 12 were measured.

## Result

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="experimento/resultados/figuras/mapa-escuro.svg">
  <img width="720" alt="Heat map of recognized programs and false positives, by technique and compilation variant" src="experimento/resultados/figuras/mapa-claro.svg">
</picture>

Left: programs recognized, out of 12. Right: false positives, out of 132 pairs. Labels are in
Portuguese: `ordem` shuffles the functions, `nops-N` puts N NOPs at the start of each one, `sem-r12`
forbids a register.

Totals over 16 variants, leaving out function order and NOP padding, which some techniques ignore by
construction. Brackets are 95% intervals from resampling the 12 programs.

| Technique | Compares | Recognized, of 192 | False positives, of 2,112 | Ranked first, of 192 |
|---|---|---|---|---|
| `sha256` | exact bytes | 0 [0–0] | 0 | 0 [0–0] |
| `ssdeep` | fuzzy hash | 5 [0–12] | 0 | 5 [0–12] |
| `tlsh` | fuzzy hash | 59 [45–72] | 0 | 156 [144–167] |
| `bytes` | 4-byte sequences | 144 [132–156] | 40 | 188 [183–192] |
| `instrucoes` | sequences of 5 normalized instructions | 119 [116–122] | 0 | 176 [171–181] |
| `instrucoes-sem-nop` | the same, without NOPs | 126 [118–136] | 0 | 175 [169–182] |
| `cfg` | shape of the control-flow graph | 134 [119–151] | 1 | 183 [167–192] |
| size only | `.text` size, as a baseline | n/a | n/a | 137 [115–156] |

- **ssdeep recognized 5 of 192,** given only the `.text` section, like every technique here. Its common use
  is on whole files, which was not measured, so this does not say it is useless for triage. Hashes and
  scores match ssdeep 2.14.1.
- **`bytes` recognized the most and paid for it with 40 false positives,** all among the six largest
  programs of the test.
- **Size alone ranks the right program first in 137 of 192 cases.** With 12 candidates, ranking first is
  an easy test, so read that column against the last row.

The zero false positives of `tlsh` and of both `instrucoes` are not a property of the techniques. They depend
on the tuning set having two similar JSON parsers. Without one of them, cJSON, `tlsh` goes from 59 recognized
and 0 false positives to 89 and 17, and `instrucoes` from 119 and 0 to 136 and 5
([exploratory counts](docs/resultados.md#quanto-depende-do-limiar-exploratório)).

Two of the four predictions written before measuring were wrong:

- Without register r12, `bytes` would recognize fewer programs than `instrucoes`. Both recognized 12 of 12.
- `cfg` would rank fewer programs first than `instrucoes`. It ranked 183 against 176. The difference per
  program is +7 [-10, 19] and comes only from -O0, so this does not show that `cfg` is better.

Details, in Portuguese: [results](docs/resultados.md), [method](docs/metodo.md),
[security](docs/seguranca.md).

## Use

Needs [uv](https://docs.astral.sh/uv/) and a C++ compiler, because TLSH is built from source.

```
uv run --locked --all-extras cerne comparar A B
```

Lua compiled with gcc -O2 against Lua compiled with clang -O2:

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

The columns are technique, score, threshold and reading (`acima do limiar` means above the threshold).
Scores of different techniques are not comparable. `cerne funcoes A B` lists, for each function of A, the
most similar one in B; its accuracy was not measured.

## Reproduce

Times on a 6-core machine, 3 processes at a time. The corpus needs Docker; building the image is not
counted.

| Command | Does | Time |
|---|---|---|
| `make test` | runs the tests; needs gcc, clang and binutils | under 1 min |
| `make corpus` | downloads the pinned sources, compiles the 736 binaries, checks them | 25 min |
| `make experimento` | measures the 12 test projects, rewrites tables and figures | 7 to 10 min |

`make ajuste` recomputes the thresholds, in 3 to 4 min. For the Lua example alone:
`make corpus RECORTE="--projetos lua --variantes gcc-O2 gcc-O2-repetida clang-O2"`.

## Limits

- This does not apply to metamorphic malware. The transformations are compiler options; there is no
  packing, junk code or virtualization.
- 12 test programs, all in C, and thresholds taken from 11. The intervals do not include the uncertainty of
  the thresholds.
- `ssdeep` and `tlsh` were measured on `.text` only, not on whole files.
- The corpus has no two versions of the same program, and no programs that share a library.

## Previous work

[BinKit](https://github.com/SoftSec-KAIST/BinKit), a set of 371,928 binaries for 8 architectures, and
[TikNib](https://github.com/SoftSec-KAIST/TikNib), which evaluates features function by function, study the
same question. [BinDiff](https://github.com/google/bindiff) is the tool to use for comparing two binaries in
practice. This project is a small study, written to understand the techniques.

MIT license.
