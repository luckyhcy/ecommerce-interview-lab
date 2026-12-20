.PHONY: deps up down test api

deps:
	docker compose -f deploy/docker-compose.yml up -d mysql redis rabbitmq

up:
	docker compose -f deploy/docker-compose.yml up --build

down:
	docker compose -f deploy/docker-compose.yml down

test:
	cd backend && python -m pytest -q

api:
	cd backend && python -m uvicorn app.main:app --reload --port 8000
