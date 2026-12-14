.PHONY: up down restart logs status health baseline variant scenarios

up:
	docker compose up -d

down:
	docker compose down

restart:
	docker compose restart

logs:
	docker compose logs -f --tail=100

status:
	docker compose ps

health:
	curl -fsS http://localhost:8000/health

baseline:
	curl -fsS -X POST http://localhost:8000/admin/config \
		-H 'Content-Type: application/json' -d '{"mode":"baseline"}'

variant:
	curl -fsS -X POST http://localhost:8000/admin/config \
		-H 'Content-Type: application/json' -d '{"mode":"variant","split":50}'

scenarios:
	python3 pruebas-carga/runner.py --list
