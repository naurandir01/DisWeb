import os

# The RotatingFileHandler in settings.LOGGING targets ./logs/disweb.log;
# the directory must exist before Django configures logging (delay=True
# defers the file open, not the directory).
os.makedirs(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs"), exist_ok=True)

from .celery import app as celery_app

__all__ = ("celery_app",)