# backend/back/keyconfig.py
"""Environment-driven configuration (no secrets committed).

Dev defaults point at the docker-compose service names so a local
`docker compose up` works out of the box; production MUST set real
values in .env (which overrides everything).
"""
import os


class Database:
    NAME = os.getenv("POSTGRES_DB", "disweb")
    USER = os.getenv("POSTGRES_USER", "admin")
    PASSWORD = os.getenv("POSTGRES_PASSWORD", "admin")
    HOST = os.getenv("POSTGRES_URL", "disweb-psql")
    PORT = os.getenv("POSTGRES_PORT", "5432")


class CaseDirectory:
    PATH = os.getenv("CASE_DIR", "/mnt/cases")


class CeleryWorker:
    # FIX: default hostname was 'pafdd-rabbitmq' (stale); the compose
    # service is 'disweb-rabbitmq'
    CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "amqp://guest:guest@disweb-rabbitmq:5672//")


class Redis:
    # FIX: default was a hardcoded LAN IP (192.168.1.51)
    HOST = os.getenv("REDIS_HOST", "disweb-redis")
    PORT = os.getenv("REDIS_PORT", "6379")


class CSRF:
    # FIX: aligned with the real frontend origin (was http://0.0.0.0:3000)
    ORIGINS = os.getenv("ORIGINS", "http://localhost")


class MeiliSearch:
    # FIX: underscore hostname (compose service uses a hyphen); master key
    # no longer has a hardcoded fallback — an unset key must be LOUD in
    # dev too, since Meilisearch refuses to start in prod mode without it.
    MEILI_HOST = os.getenv("MEILI_HOST", "http://disweb-meilisearch:7700")
    MEILI_MASTER_KEY = os.getenv("MEILI_MASTER_KEY")  # None if unset
