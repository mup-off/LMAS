"""Fill in last_login from the audit log.

Token sign-ins did not update last_login before UPDATE_LAST_LOGIN was enabled, but every sign-in
was recorded in the audit log, so the most recent LOGIN entry is the real last sign-in.
"""
from django.db import migrations
from django.db.models import Max


def backfill(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    AuditLog = apps.get_model("system", "AuditLog")
    latest = AuditLog.objects.filter(action="LOGIN", user__isnull=False).values("user").annotate(last=Max("created_at"))
    for row in latest:
        user = User.objects.get(pk=row["user"])
        if user.last_login is None or row["last"] > user.last_login:
            User.objects.filter(pk=user.pk).update(last_login=row["last"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_five_roles"),
        ("system", "0001_initial"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
