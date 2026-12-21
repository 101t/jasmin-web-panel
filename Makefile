# Variables definitions
# -----------------------------------------------------------------------------

TIMEOUT ?= 60

# Determine the OS platform (Windows or Linux)
ifeq ($(OS),Windows_NT)
	SHELL := cmd.exe
	RM := del /Q
	EXE := .exe
else
	SHELL := /bin/bash
	RM := rm -rf
	EXE :=
endif


# Target section and Global definitions
# -----------------------------------------------------------------------------
.PHONY: help up down logs ps run_docker generate_dot_env clean test test_integration docs install run run_gunicorn run_celery make_migrations migrate samples

.DEFAULT_GOAL := help

help: ## Show the main commands
	@awk -F':.*## ' '/^[a-z_]+:.*## / {printf "  make %-18s %s\n", $$1, $$2}' Makefile

# Full gateway: web panel, Celery, PostgreSQL, Redis, RabbitMQ, Jasmin and the submit-log consumer.
up: .env ## Set up and start the full SMS gateway (Docker)
	docker compose build jasmin-web
	docker compose up -d --wait
	@echo "Panel:  http://$$(docker compose port jasmin-web 8000 | sed 's/0.0.0.0/localhost/')"
	@echo "Login:  admin / secret on a new database (change it right away)"

down: ## Stop the gateway (data is kept)
	docker compose down

logs: ## Follow the gateway logs
	docker compose logs -f --tail=100

ps: ## Show the status of the services
	docker compose ps

# No prerequisites, so an existing .env is never overwritten.
.env:
	@python3 -c "import re, secrets; s = open('sample.env').read(); open('.env', 'w').write(re.sub(r'(?m)^(SECRET_KEY|FIELD_ENCRYPTION_KEY)=.*', lambda m: m[1] + '=' + secrets.token_urlsafe(50), s))"
	@echo "Created .env with new secret keys"

test: ## Run the unit tests
	PYTHONPATH=. python -m pytest tests -vv --show-capture=all

# Runs the jcli tests against a disposable Jasmin gateway in Docker.
test_integration:
	docker compose -f tests/integration/docker-compose.yml up -d --wait
	JASMIN_INTEGRATION=1 TELNET_PORT=18990 JASMIN_HTTP_PORT=11401 PYTHONPATH=. python -m pytest tests/integration -v; \
	status=$$?; docker compose -f tests/integration/docker-compose.yml down -v; exit $$status

docs:
	mkdocs serve

install: ## Install a local virtualenv for development
	@echo "Installing dependencies"
	python3 -m venv env/
	env/bin/pip install --upgrade pip wheel uv
	env/bin/uv pip install --python env/bin/python -r pyproject.toml --extra dev --extra docs
	@echo "Now run: source env/bin/activate"

run: ## Run the development server
	PYTHONPATH=. python manage.py runserver 0.0.0.0:8000

run_gunicorn:
	PYTHONPATH=. gunicorn -b 0.0.0.0:8000 config.wsgi:application

run_celery:
	PYTHONPATH=. celery -A config worker --beat -s /tmp/celerybeat-schedule --max-tasks-per-child 1 -l info

run_docker: up

generate_dot_env: .env

make_migrations:
	PYTHONPATH=. python manage.py makemigrations

migrate:
	PYTHONPATH=. python manage.py migrate

samples:
	PYTHONPATH=. python manage.py samples

clean:
	$(RM) *.pyc
	$(RM) -r __pycache__
	$(RM) Thumbs.db
	$(RM) *~
	$(RM) .cache
	$(RM) build
	$(RM) dist
	$(RM) *.egg-info
	$(RM) htmlcov
	$(RM) .tox/
	$(RM) -r docs/_build
