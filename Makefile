.PHONY: dev test benchmark build

dev:
	bash run.sh

test:
	.venv/bin/python -m pytest backend/tests -v || .venv/Scripts/python.exe -m pytest backend/tests -v

benchmark:
	.venv/bin/python scripts/benchmark.py || .venv/Scripts/python.exe scripts/benchmark.py

build:
	cd frontend && npm run build
