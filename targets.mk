.PHONY: all help venv venv-bootstrap resolve-requirements update-requirements setup resolve requirements update release install installation unit integration tests test run e2e instructions install-browser check-browser-handoff

all: tests ## Run the offline test suites by default

help: ## List available project commands
	@awk '/^[a-zA-Z0-9_-]+:.*## / { target=$$1; sub(/:.*/, "", target); description=$$0; sub(/^.*## /, "", description); printf "%-16s %s\n", target, description }' targets.mk

venv: ## Create or check the Python 3.12 virtual environment
	@if [ ! -x "$(VENV_PYTHON)" ]; then \
		$(PYTHON) -c 'import sys; assert sys.version_info[:2] == (3, 12), "Use Python 3.12"' && \
		$(PYTHON) -m venv "$(VENV)"; \
	fi
	@"$(VENV_PYTHON)" -c 'import sys; assert sys.version_info[:2] == (3, 12), "The virtual environment must use Python 3.12"'

venv-bootstrap: venv

setup: install ## Create the virtual environment and install project dependencies

resolve-requirements: venv ## Sync the locked requirements into the virtual environment
	@$(UV) pip sync --python "$(VENV_PYTHON)" requirements.txt >&2

update-requirements: resolve-requirements ## Alias for resolve-requirements

resolve: venv ## Resolve dependencies from pyproject.toml and write uv.lock and requirements.txt
	$(UV) lock --python "$(VENV_PYTHON)"
	$(UV) export --format requirements.txt --output-file requirements.txt

requirements: venv ## Export the current lockfile to requirements.txt
	$(UV) export --format requirements.txt --output-file requirements.txt

update: venv ## Upgrade allowed dependencies, refresh requirements.txt, and sync the environment
	$(UV) lock --upgrade --python "$(VENV_PYTHON)"
	$(UV) export --format requirements.txt --output-file requirements.txt
	$(UV) pip sync --python "$(VENV_PYTHON)" requirements.txt

release: venv ## Choose a version bump and commit the release files locally
	@"$(VENV_PYTHON)" scripts/prepare_release.py $(UV)

install: resolve-requirements ## Install runtime and development dependencies

installation: install ## Alias for install

unit: resolve-requirements ## Run offline unit tests for the Python library API
	"$(VENV_PYTHON)" -m pytest tests/unit

integration: resolve-requirements ## Verify MCP stdio startup, tool registration, and local tool calls
	"$(VENV_PYTHON)" -m pytest tests/integration

tests: unit integration ## Run unit and integration tests (no live Blind requests)

test: tests ## Alias for tests

# Native Make launch is the desktop installation. The Docker image invokes
# Python directly and remains noninteractive unless explicitly configured.
JOB_INSIGHTS_BROWSER_AUTH ?= 1
JOB_INSIGHTS_BROWSER_CHANNEL ?= chrome
export JOB_INSIGHTS_BROWSER_CHANNEL

install-browser: resolve-requirements ## Check installed Chrome or provision explicitly selected Chromium
	@case "$(JOB_INSIGHTS_BROWSER_CHANNEL)" in \
	  chrome) "$(VENV_PYTHON)" -m client.browser_auth --check-browser >&2 ;; \
	  chromium) "$(VENV_PYTHON)" -m playwright install chromium >&2 ;; \
	  *) printf '%s\n' 'JOB_INSIGHTS_BROWSER_CHANNEL must be chrome or chromium.' >&2; exit 1 ;; \
	esac

check-browser-handoff: install-browser ## Test the headed local Chrome prompt offline (no website or credentials)
	@JOB_INSIGHTS_BROWSER_AUTH=1 "$(VENV_PYTHON)" -m client.browser_auth --check-handoff

run: export JOB_INSIGHTS_BROWSER_AUTH := $(JOB_INSIGHTS_BROWSER_AUTH)
run: $(if $(filter 1,$(JOB_INSIGHTS_BROWSER_AUTH)),install-browser,resolve-requirements) ## Start local MCP stdio (browser handoff on by default; client launches this)
	@"$(VENV_PYTHON)" -m server.server

e2e: resolve-requirements ## Run live end-to-end checks against public Blind pages
	"$(VENV_PYTHON)" test_client.py

instructions: ## Print the project README and usage instructions
	cat README.md
