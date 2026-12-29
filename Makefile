.PHONY: help test update

help:
	@echo "make test    Run all pytest cases in parallel"
	@echo "make update  Pull the current branch and reinstall Seshat with uv"

test:
	uv run --locked pytest -q -n 8 --max-worker-restart=0 tests

update:
	git pull --ff-only
	uv tool install --force --refresh-package seshat .
