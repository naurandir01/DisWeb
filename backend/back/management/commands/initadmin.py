from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
import os
import traceback


def createSuperUser(username, password, email="", firstName="", lastName=""):
    invalidInputs = ["", None]

    if username.strip() in invalidInputs or password.strip() in invalidInputs:
        return None

    user = User(
        username=username,
        email=email,
        first_name=firstName,
        last_name=lastName,
    )
    user.set_password(password)
    user.is_superuser = True
    user.is_staff = True
    user.save()

    return user


def createSimpleUser(username, password, email="", firstName="", lastName=""):
    invalidInputs = ["", None]

    if username.strip() in invalidInputs or password.strip() in invalidInputs:
        return None

    user = User(
        username=username,
        email=email,
        first_name=firstName,
        last_name=lastName,
    )
    user.set_password(password)
    user.is_superuser = False
    user.is_staff = False
    user.save()

    return user


class Command(BaseCommand):
    def handle(self, *args, **options):
        Account = get_user_model()
        if Account.objects.count() == 0:
            # SECURITY: bootstrap credentials come from the environment (.env /
            # compose), NOT hardcoded. Fail loudly in production rather than
            # shipping known passwords (admin/password was in the repo).
            admin_user = os.environ.get("INITADMIN_USERNAME", "admin")
            admin_password = os.environ.get("INITADMIN_PASSWORD", "")
            user_password = os.environ.get("INITUSER_PASSWORD", admin_password)
            if not admin_password:
                self.stderr.write(
                    "INITADMIN_PASSWORD is not set — skipping account creation. "
                    "Set INITADMIN_USERNAME/INITADMIN_PASSWORD in the environment "
                    "(see .env.example)."
                )
                return
            try:
                createSuperUser(
                    admin_user, admin_password, email="admin@local.com", firstName="NAME", lastName="SURNAME"
                )
                createSimpleUser(
                    "user", user_password, email="user@local.com", firstName="NAME", lastName="SURNAME"
                )
            except Exception:
                # Same family as the silent excepts cleaned in sprint 2: a
                # failed bootstrap must be visible, not swallowed.
                self.stderr.write("Could not create the admin and user accounts:")
                self.stderr.write(traceback.format_exc())
        else:
            print("User&Admin accounts can only be initialized if no Accounts exist")