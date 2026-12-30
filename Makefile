.PHONY: install ui api cli test lint format migrate migration docker demo

install:
	pip install -e ".[dev]"

ui:
	streamlit run src/job_agent/ui/app.py

api:
	uvicorn job_agent.api.app:app_factory --factory --reload --port 8000

demo:
	DEMO_MODE=true streamlit run src/job_agent/ui/app.py

test:
	pytest --cov=job_agent --cov-report=term-missing

lint:
	ruff check . && ruff format --check .

format:
	ruff check --fix . && ruff format .

migrate:
	alembic upgrade head

migration:  # make migration m="add column"
	alembic revision --autogenerate -m "$(m)"

docker:
	docker compose up --build
