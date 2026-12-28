.PHONY: help update

help:
	@echo "make update  Pull the current branch and reinstall Seshat with uv"

update:
	git pull --ff-only
	uv tool install --force --refresh-package seshat .
