THIS_FILE := $(lastword $(MAKEFILE_LIST))
.PHONY: all
all : build up

.PHONY: build
build:
	docker compose -f docker-compose.yml build

.PHONY: build-back
build-back:
	docker compose build disweb-backend

.PHONY: build-front
build-front:
	docker compose build disweb-frontend

.PHONY: up
up:
	docker compose -f docker-compose.yml up -d

.PHONY: down
down:
	docker compose -f docker-compose.yml down

.PHONY: clean
clean:
	docker compose -f docker-compose.yml down -v --remove-orphans
	@echo "Containers stopped and volumes deleted (DB, Meili indexes, evidence uploads)."

.PHONY: front
front: build-front up


.PHONY: back
back: build-back up

.PHONY: test
test:
	docker run --rm --entrypoint python -v "$$(pwd)/backend":/backend -w /backend \
		-e DJANGO_SECRET_KEY=DEV_SECRET -e DJANGO_SETTINGS_MODULE=back.settings \
		-e DJANGO_TESTS_RUNNING=1 \
		disweb_backend:v1.3.0 -m django test tests --verbosity 1

.PHONY: help
help:
	@echo "Available commands:"
	@echo "  all         - Build and start the project"
	@echo "  build       - Build the project"
	@echo "  build-back  - Build the backend"
	@echo "  build-front - Build the frontend"
	@echo "  up          - Start the project"
	@echo "  down        - Stop the project"
	@echo "  clean       - Stop containers AND delete volumes (destructive: DB, Meili, uploads)"
	@echo "  front       - Build the frontend and start"
	@echo "  back        - Build the backend and start"
	@echo "  test        - Run the backend test suite (docker, SQLite)"
	@echo "  help        - Show this help message"
