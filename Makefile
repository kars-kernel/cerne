UV := uv run --locked --all-extras
IMAGEM := cerne-corpus
EXPERIMENTO := $(CURDIR)/experimento
CORPUS := $(EXPERIMENTO)/corpus
# Para um corpus parcial: make corpus RECORTE="--projetos sds --variantes gcc-O2 gcc-O2-repetida"
RECORTE :=
CPUS := 3

.PHONY: test lint imagem corpus verificar ajuste experimento exploratorio

test:
	$(UV) pytest

lint:
	$(UV) ruff check .
	$(UV) ruff format --check .
	$(UV) mypy

imagem:
	docker build --tag $(IMAGEM) $(EXPERIMENTO)

# O contêiner compila código de terceiros: sem rede, sem privilégios, com os fontes somente
# para leitura e com teto de memória e de processos.
corpus: imagem
	$(UV) python experimento/construir.py baixar $(RECORTE)
	mkdir -p $(CORPUS)/binarios $(CORPUS)/gabarito
	docker run --rm --network none --read-only --tmpfs /tmp --cpus $(CPUS) \
		--memory 4g --memory-swap 4g --pids-limit 256 \
		--cap-drop ALL --security-opt no-new-privileges --user $$(id -u):$$(id -g) \
		--volume $(EXPERIMENTO):/experimento:ro \
		--volume $(CORPUS)/binarios:/experimento/corpus/binarios \
		--volume $(CORPUS)/gabarito:/experimento/corpus/gabarito \
		$(IMAGEM) python3 -B /experimento/construir.py compilar $(RECORTE)
	$(MAKE) verificar

verificar:
	$(UV) python experimento/verificar.py $(RECORTE)

ajuste:
	$(UV) python experimento/medir.py ajuste

# Usa os limiares congelados pela etiqueta; `make ajuste` só os recalcula.
experimento:
	$(UV) python experimento/medir.py teste
	$(UV) python experimento/analisar.py

# Contas feitas depois de ver os resultados; só lê os CSVs.
exploratorio:
	$(UV) python experimento/exploratorio.py
