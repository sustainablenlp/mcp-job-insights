PYTHON ?= python3.12
UV ?= uv
VENV ?= .venv
VENV_PYTHON ?= $(VENV)/bin/python

.DEFAULT_GOAL := all

include targets.mk
