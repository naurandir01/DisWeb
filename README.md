# DisWeb

DisWeb is a digital forensic & incident response platform to analyse forensic artefacts from disk images. It uses Fox-IT **Dissect** to extract forensic artefacts, exposes the evidence file system, runs YARA / Hayabusa, tracks IOCs and builds timelines — with an audit trail and evidence-integrity verification built in.

:exclamation: The project is still in progress :exclamation:

# Capabilities

- Display the file system of a disk image (browse tree, view/attach files, hex dump, SQLite/XML/PDF/image previews);
- Use **Dissect** plugins to extract forensic artefacts (registry, event logs, browser history, USB, shellbags, SAM, tasks, MFT, …);
- Reconstruct the registry (REGF) and browse it as a tree / grid;
- Run **YARA** rules against a disk (with configurable scan size);
- Run **Hayabusa** on Windows event logs;
- Build a case timeline (SQL aggregates + Meilisearch full-text grid with server-side filters and drill-down by year/month/day/hour/minute);
- Manage **IOCs** (catalogue of IOC types) and **export / import STIX 2.1** bundles;
- Role-based access (ADMIN / ANALYST / VIEWER), user & group management;
- Append-only **audit trail** (chain of custody) and periodic **SHA-256 evidence integrity** verification;
- Live **WebSocket** notifications (task finished/failed, integrity alerts).

# Disk supported

## OS
- Windows
- Linux

## Type of disk
- vmdk, dd, E01, vdi, …
- Encrypted disks: passphrase or BitLocker recovery key (registered in the Dissect keychain at ingestion)
- acquire archive :exclamation: the file system exploration does not work

# Architecture

DisWeb runs as a set of Docker services:

| Service | Role |
|---|---|
| `disweb-backend` | Django REST API (gunicorn / WSGI) on `:5002` |
| `disweb-websocket` | Django Channels ASGI server (daphne) on `:5003`, WebSocket `/ws/events/` |
| `disweb-worker` | Celery worker — runs analysis tasks (plugins, YARA, Hayabusa, timeline, indexing) |
| `disweb-beat` | Celery Beat — periodic evidence-integrity dispatcher |
| `disweb-psql` | PostgreSQL 16 (applications data, audit trail) |
| `disweb-redis` | Cache + Channels channel layer |
| `disweb-rabbitmq` | Celery broker |
| `disweb-meilisearch` (+ UI) | Full-text search of artefacts / timeline per case |
| `disweb-frontend` | nginx serving the React build and proxying `/api/`, `/ws/`, `/meilisearch/` |

Evidence images are read directly from the case directories on the host (`$CASE_DIR`, mounted at `/mnt/cases`). A case directory layout looks like this:

    /mnt/CASES
        |-> TEST
            |-> PREV_1
                |-> prev_1.vmdk

# Installation

## Requirements
- docker & docker compose
- make

## Installation
- Get the depot: `git clone https://github.com/naurandir01/DisWeb.git`
- Create a directory that will contain the cases: `mkdir /mnt/CASES`
- Change the variables in `.env`, at minimum:
  - `CASE_DIR` — host path of the directory created above;
  - `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `FRONTEND_ORIGIN`, `ORIGINS`;
  - `INITADMIN_PASSWORD` / `INITUSER_PASSWORD` — bootstrap credentials (see below);
  - `MEILI_MASTER_KEY`;
  - Postgres / Redis / RabbitMQ settings.
- Type `make build` then `make up` (or `make all`).
- Navigate to `http://<IP/FQDN>` (port 80, served by nginx).

## First run / accounts

Bootstrap accounts are created on the first boot by the `initadmin` management command, only if the database has no accounts yet:

- `INITADMIN_USERNAME` (default `admin`) with `INITADMIN_PASSWORD` → superuser (ADMIN role);
- `user` with `INITUSER_PASSWORD` → simple account (ANALYST role).

If `INITADMIN_PASSWORD` is empty, no account is created and the command says so. Passwords were previously hardcoded (`admin`/`password`); set real values in `.env`.

After boot, accounts, roles, groups, IOC types and YARA rules are managed from the UI (Parametres / Users & Groups).

# Use CASE

![image](/docs/login.png)

## Roles

| Role | Capabilities |
|---|---|
| **ADMIN** | Everything, including users & groups, case/source/IOC deletion, case creation, integrity settings, Meilisearch reconfiguration |
| **ANALYST** | Read, plus evidence analysis: launch tasks, add/delete IOCs, run YARA, export/import STIX |
| **VIEWER** | Read-only |

Superusers are always ADMIN. Role is enforced server-side on every endpoint.

## Create a CASE

1. Go to the directory that contains the cases and create a sub directory whose name will be the case name: `mkdir /mnt/CASES/TEST`
2. Click on **Case** then **NEW CASE** and enter the name of the directory created.

![image](/docs/case.png)

![image](/docs/add_case.png)

3. To select a CASE, click on the line. The top-right corner shows `CASE: TEST`.

Deleting a case is refused (HTTP 409) while evidence is still linked to it — the response lists what must be removed first (sources, IOCs, timeline events, artefacts, registry keys, STIX exports).

## Add a source to a CASE

Copy the disk image into a sub directory of the case directory (see layout above), then go to **Sources**, click **ADD SOURCE** and select the disk from the list. For encrypted disks choose the key type (passphrase / recovery key) and value.

At ingestion DisWeb records the source type/OS, available Dissect plugins and computes a **SHA-256 baseline** of the image.

![image](/docs/add_source.png)

![image](/docs/add_source_2.png)

For encrypted disk,

![image](/docs/add_source_crypt.png)

## Generic plugins

Once a source is linked to a case, click on the plugin icon ![image](/docs/plugins_icone.png) to start analysis plugins. Each plugin runs asynchronously as a Celery task; the UI polls the task status / grid.

For **Windows**:
- **REGISTRY** — reconstruct the registry hive (work in progress);
- **HAYABUSA** — run Hayabusa on the EVDX event logs. Rules go in `./backend/external/hayabusa/rules`;
- **TIMELINE** — build a timeline from EVTX, USB, SHELLBAG, MFT, TASK, SAM and browser history (work in progress).

For **Linux**: work in progress.

## File System

Click **File System** to explore the disk image tree and view files, hex dumps and metadata.

![image](/docs/file_system.png)

## Artefacts

Click **Artefacts** to display the results from Dissect plugins. Results are indexed in Meilisearch (one index per case, `<case_name>_artefacts`) and served with server-side filtering/sorting/pagination.

![image](/docs/artefact.png)

### Registry

To see the result of the REGISTRY plugin on a source, open the **Artefacts** tab → REGF.

![image](/docs/regf.png)

:exclamation: To check whether the registry task has finished, go back to **Sources** and click the plugin icon ![image](/docs/plugins_icone.png).

## Timeline

The timeline page provides:
- an aggregated count drill-down (year → month → day → hour → minute) computed from the SQL timeline table, optionally restricted to one source;
- a Meilisearch-backed time grid with server-side filters, sorting and pagination.

![image](/docs/chronologie.png)

## IOC

![image](/docs/iocs.png)

Add an IOC with the icon at the top right.

![image](/docs/add_ioc.png)

### STIX 2.1

- **Export**: any case can be exported as a STIX 2.1 bundle (identity, evidence objects with SHA-256 provenance, IOC SCOs, YARA indicators). Every export is stored as a snapshot (`StixExport`) and audited; past exports can be listed and purged by an ADMIN.
- **Import**: a STIX bundle can be validated (dry-run) and imported into a case/source as IOCs. Import is strict: a malformed bundle is rejected wholesale, duplicate IOCs are skipped, and the report (created / duplicates / skipped) is audited. IOC types are auto-created from the bundle.

STIX ids are deterministic (`uuid5`) so re-exporting the same evidence produces identical identifiers.

## YARA

![image](/docs/yara_run.png)

YARA rules live in `./backend/external/yara` and are managed from **Parametres → YARA RULES**. A scan runs as a Celery task and results are searchable in the artefacts grid.

## PARAMETRES

### IOC TYPE

![image](/docs/ioc_type.png)

### YARA RULES

![image](/docs/yara_rules.png)

### Integrity

The admin can enable/disable periodic evidence integrity verification and set its interval (default daily). A Celery Beat dispatcher runs every 15 minutes and re-verifies the SHA-256 of every source whose last verification is older than the interval. Mismatches raise an integrity alert (logged + pushed to admins over WebSocket) and are recorded in the audit trail. A manual immediate check is available per source.

For sources ingested before integrity baselines existed, run:

    python manage.py populate_baselines [--dry-run]

Note: the baseline recorded by this command reflects the image as it is now, not at acquisition time.

### Reconfiguring Meilisearch

After a deployment or a Meilisearch data restore, force the canonical filterable/sortable settings on every case index:

    python manage.py reconfigure_meili [--dry-run]

## Audit trail

Every action that touches evidence is recorded in an append-only `AuditLog` (who, when, IP, action, target, detail): case/source create & delete, file and hexdump access, task launch, IOC/YARA changes, STIX export/import, hash verification, user/group/role changes, logout. Admins see all entries; other users see their own. Queryable from the **Audit Trail** page or `GET /api/audit/`.

## Realtime notifications

The frontend opens a single WebSocket to `/ws/events/` (JWT passed as `?token=`). Events: `task_finished`, `task_failed` (all users) and `integrity_alert` (admins only). The connection reconnects automatically; polling remains the fallback when the socket is down.

# API overview

All endpoints are under `/api/` and require a JWT (`Authorization: Bearer <access>`). Tokens are obtained from `/api/token/` and refreshed at `/api/token/refresh/`.

| Area | Endpoints |
|---|---|
| Auth / users | `/token/`, `/token/refresh/`, `/logout/`, `/users/me/`, `/users/`, `/users/<username>/`, `/users/<username>/role/`, `/groups/`, `/groups/<name>/` |
| Audit / integrity | `/audit/`, `/settings/integrity/`, `/sources/<id>/integrity/` |
| Cases | `/cases/`, `/cases/<id>/`, `/cases/<id>/sources`, `/cases/<id>/sources/add`, `/cases/<id>/meili`, `/cases/<id>/timelinemeilisearch/`, `/cases/<id>/timeline/...` |
| Sources | `/sources/`, `/sources/<id>/`, `/sources/<id>/fs/...`, `/sources/<id>/artefacts/<plugin>`, `/sources/<id>/registry/...`, `/sources/<id>/tasks`, `/sources/<id>/yara/...`, `/sources/<id>/hayabusa`, `/sources/<id>/timeline` |
| IOCs | `/iocs/`, `/iocs/<id>`, `/iocs_types/`, `/iocs_types/<id>`, `/cases/<id>/iocs` |
| STIX | `/cases/<id>/stix/`, `/stix/exports/`, `/stix/exports/<id>/`, `/stix/import/`, `/stix/validate/` |
| YARA | `/yara/`, `/yara/<id>` |
| Artefacts | `/artefacts/` |

# Project layout

    backend/
      back/        Django project settings, routing, RBAC, filter whitelisting,
                   Meilisearch engine, realtime hub, Celery app, management commands
      case/        Case model, timeline aggregates, case Meilisearch settings
      source/      Source model, dissect engine wrapper, fs/registry/plugin views
      artefact/    Artefact, Registry, Timeline models and helpers
      task/        Task model, Celery tasks, periodic integrity checks
      ioc/         IOC / IOCType models and views
      yara/        YaraRule model and rule management
      stix/        STIX 2.1 export builder and import parser
      user/        Profile, AuditLog, IntegritySetting, users/groups/audit views
      external/    hayabusa and yara binaries / rules (mounted into containers)
    frontend/      React 19 + Vite + TypeScript UI (MUI / Toolpad / DataGrid)
    database/      postgresql.conf
    docs/          documentation screenshots

# Development notes

- Configuration is environment driven (`backend/back/keyconfig.py`, `.env`). Secrets are not committed.
- All API views inherit `BaseApiView` (JWT + `IsAuthenticated`); RBAC permissions come from `back/roles.py`.
- DataGrid filter/sort is whitelisted per view through `back/filters.py`; anything outside the whitelist returns 400.
- Meilisearch index settings are centralized in `back/meili_bulk.py` (`CANONICAL_INDEX_SETTINGS`); filtered queries self-heal stale settings via `back/meilisearch_engine.py`.
- Long-running analysis runs in Celery; the Task row is created with the UUID used as the Celery task id so status updates are coherent.
- The frontend uses one intercepted axios instance (`frontend/src/components/api/api.tsx`) that injects the JWT from cookies and refreshes it on 401.

# Copyright and License

- Dissect is released as open source by Fox-IT (https://www.fox-it.com) part of NCC Group Plc (https://www.nccgroup.com).
