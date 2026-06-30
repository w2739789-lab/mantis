.PHONY: setup test preflight docker-up docker-logs

setup:
	./scripts/setup_linux.sh

test:
	. .venv/bin/activate && python -m pytest -q

preflight:
	./scripts/linux_preflight.sh

competitiveness:
	./scripts/competitiveness_checklist.sh

backlog:
	python scripts/generate_research_backlog.py --text

docker-up:
	docker compose up -d --build

docker-logs:
	docker compose logs -f mantis-miner mantis-data-worker
