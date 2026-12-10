.PHONY: check backend-check frontend-check db up down

check:
	bash scripts/check.sh

backend-check:
	bash scripts/check.sh backend

frontend-check:
	bash scripts/check.sh frontend

db:
	docker compose up -d db

up:
	docker compose up --build

down:
	docker compose down
