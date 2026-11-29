.PHONY: install run test lint up down seed bench
install:  ; pip install -r requirements-dev.txt
run:      ; uvicorn app.main:app --reload
test:     ; pytest -q
lint:     ; ruff check .
up:       ; docker compose up -d --build
down:     ; docker compose down -v
seed:     ; python scripts/simulate.py csv --n 5000
bench:    ; python scripts/simulate.py bench --n 100000
