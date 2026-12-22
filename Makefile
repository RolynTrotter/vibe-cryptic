# Thin wrappers so the plugin's nested paths don't have to be typed out.
PLUGIN := plugins/cryptic-setter
PUZZLE ?= $(PLUGIN)/fixtures/first-light-good.json
OUT    ?= dist/puzzle.html
OUT_FILL ?= dist/filled.json
OUT_GRID ?= dist/grid.json
STYLE  ?= barred
SIZE   ?= $(if $(filter blocked,$(STYLE)),11,12)

.PHONY: check validate build body bundle grid fill wordlist release-check clean

## Run the calibration tests: good fixture clean, every planted defect caught.
check:
	python3 $(PLUGIN)/scripts/test_fixtures.py

## Validate every fixture.
validate:
	python3 $(PLUGIN)/scripts/validate.py $(PLUGIN)/fixtures/first-light-good.json \
	                                      $(PLUGIN)/fixtures/behind-bars-good.json
	python3 $(PLUGIN)/scripts/validate.py --expect-fail $(PLUGIN)/fixtures/first-light-bad.json

## Draw a grid: make grid SIZE=12 STYLE=barred
grid:
	python3 $(PLUGIN)/scripts/grid.py --size $(SIZE) --style $(STYLE) -o $(OUT_GRID)

## Fill a grid: make fill GRID=path/to/grid.json
fill:
	python3 $(PLUGIN)/scripts/fill.py $(GRID) -o $(OUT_FILL)

## Rebuild the word list from its public-domain sources (needs network).
wordlist:
	python3 tools/build_wordlist.py

## Build a standalone page: make build PUZZLE=path/to/puzzle.json
build:
	python3 $(PLUGIN)/scripts/build_ui.py $(PUZZLE) -o $(OUT)

## Build a body for publishing as an Artifact.
body:
	python3 $(PLUGIN)/scripts/build_ui.py $(PUZZLE) --artifact-body -o dist/puzzle-body.html

## Package the skill for chat: dist/cryptic-setter-<version>.skill.
bundle:
	python3 tools/build_skill_bundle.py

## Everything a release runs, in the order the release workflow runs it.
release-check: check validate bundle

clean:
	rm -rf dist
