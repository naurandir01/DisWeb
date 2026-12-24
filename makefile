THIS_FILE := $(lastword $(MAKEFILE_LIST))
# Load CASE_DIR etc. from .env for host-side targets (backup/restore).
# Compose-format lines ("VAR = x") are normalized.
ifneq (,$(wildcard .env))
CASE_DIR := $(shell grep -E '^CASE_DIR' .env | head -1 | cut -d= -f2 | tr -d "'\" ")
endif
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

# BACKUP/RESTORE: one tar.gz under ./backups/<timestamp>/ containing the
# Postgres dump, a Meilisearch snapshot, and the evidence files ($CASE_DIR).
# Restore replays everything into the named volumes + case dir.
BACKUP_ROOT := ./backups
BACKUP_TARGET := $(BACKUP_ROOT)/$(shell date +%Y%m%d-%H%M%S)

.PHONY: backup
backup:
	@mkdir -p $(BACKUP_TARGET)
	@# Pull the needed vars straight out of .env (it uses docker-compose
	@# spacing like "VAR = x" which is NOT valid shell, so no `source`).
	@PGUSER=$$(grep -E '^POSTGRES_USER' .env | head -1 | cut -d= -f2 | tr -d "'\" ") ; \
	PGDB=$$(grep -E '^POSTGRES_DB' .env | head -1 | cut -d= -f2 | tr -d "'\" ") ; \
	MEILIKEY=$$(grep -E '^MEILI_MASTER_KEY' .env | head -1 | cut -d= -f2 | tr -d "'\" ") ; \
	echo "== Dumping Postgres..." ; \
	docker compose exec -T disweb-psql pg_dump -U "$$PGUSER" -d "$$PGDB" -Fc > $(BACKUP_TARGET)/postgres.dump ; \
	echo "== Snapshotting Meilisearch..." ; \
	docker compose exec -T disweb-meilisearch curl -s -X POST "http://localhost:7700/snapshots" -H "Authorization: Bearer $$MEILIKEY" > $(BACKUP_TARGET)/meili_snapshot.json ; \
	grep -q '"taskUid"' $(BACKUP_TARGET)/meili_snapshot.json || { echo "ERROR: Meili snapshot request failed (check meili_snapshot.json)"; exit 1; } ; \
	echo "== Archiving evidence ($(CASE_DIR))..." ; \
	if [ -d "$(CASE_DIR)" ] && [ -n "$$(ls -A $(CASE_DIR) 2>/dev/null)" ]; then \
		tar czf $(BACKUP_TARGET)/cases.tar.gz -C $(CASE_DIR) . ; \
	else \
		echo "SKIP: $(CASE_DIR) is empty or missing — no evidence archive written."; \
	fi
	@echo "Backup done: $(BACKUP_TARGET)"

.PHONY: restore
restore:
	@test -n "$(B)" || { echo "Usage: make restore B=./backups/<timestamp>"; exit 1; }
	@test -f "$(B)/postgres.dump" || { echo "No postgres.dump in $(B)"; exit 1; }
	@echo "== Restoring Postgres..."
	@PGUSER=$$(grep -E '^POSTGRES_USER' .env | head -1 | cut -d= -f2 | tr -d "'\" ") ; \
	PGDB=$$(grep -E '^POSTGRES_DB' .env | head -1 | cut -d= -f2 | tr -d "'\" ") ; \
	docker compose exec -T disweb-psql pg_restore -U "$$PGUSER" -d "$$PGDB" --clean --if-exists < $(B)/postgres.dump
	@if [ -f "$(B)/cases.tar.gz" ]; then \
		echo "== Restoring evidence ($(CASE_DIR))..."; \
		tar xzf $(B)/cases.tar.gz -C $(CASE_DIR); \
	else echo "== No cases.tar.gz, evidence untouched."; fi
	@echo "Postgres+evidence restored from $(B)."
	@echo "Meili: a snapshot must be restored manually (engine restarts with --import-snapshot); see the snapshot file name in $(B)/meili_snapshot.json. Indexes otherwise self-heal by re-running analyses."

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
	@echo "  backup      - Backup: Postgres dump + Meili snapshot + evidence files (./backups/<ts>)"
	@echo "  restore B=… - Restore from a backup dir made by 'backup'"
	@echo "  front       - Build the frontend and start"
	@echo "  back        - Build the backend and start"
	@echo "  test        - Run the backend test suite (docker, SQLite)"
	@echo "  help        - Show this help message"
