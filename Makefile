UV := uv run --locked --all-extras
IMAGEM := cerne-corpus
EXPERIMENTO := $(CURDIR)/experimento
CORPUS := $(EXPERIMENTO)/corpus

.PHONY: test lint imagem corpus verificar ajuste experimento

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
	$(UV) python experimento/construir.py baixar
	mkdir -p $(CORPUS)/binarios $(CORPUS)/gabarito
	docker run --rm --network none --read-only --tmpfs /tmp --cpus 3 \
		--memory 4g --memory-swap 4g --pids-limit 256 \
		--cap-drop ALL --security-opt no-new-privileges --user $$(id -u):$$(id -g) \
		--volume $(EXPERIMENTO):/experimento:ro \
		--volume $(CORPUS)/binarios:/experimento/corpus/binarios \
		--volume $(CORPUS)/gabarito:/experimento/corpus/gabarito \
		$(IMAGEM) python3 -B /experimento/construir.py compilar
	$(MAKE) verificar

verificar:
	$(UV) python experimento/verificar.py

ajuste:
	$(UV) python experimento/medir.py ajuste

# Usa os limiares congelados pela etiqueta; `make ajuste` só os recalcula.
experimento:
	$(UV) python experimento/medir.py teste
	$(UV) python experimento/analisar.py
