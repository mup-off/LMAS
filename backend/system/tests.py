from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from alerts.models import Alert

from .models import AuditLog, SystemSettings


class RoleFeatureTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("adm", password="pass12345!", role=User.Role.ADMIN)
        self.manager = User.objects.create_user("man", password="pass12345!", role=User.Role.MANAGER)
        self.keeper = User.objects.create_user("kee", password="pass12345!", role=User.Role.STOREKEEPER)
        self.dispatcher = User.objects.create_user("dis", password="pass12345!", role=User.Role.DISPATCHER)

    def test_only_admin_changes_settings(self):
        url = reverse("system-settings")
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.patch(url, {"z_class_a": 2.33}).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(url, {"z_class_a": 2.33}).status_code, 200)
        self.assertEqual(SystemSettings.get().z_for("A"), 2.33)
        log = AuditLog.objects.get(action="UPDATE", object_type="system.SystemSettings")
        self.assertEqual(log.changes["z_class_a"], {"from": 2.05, "to": 2.33})

    def test_admin_is_staff(self):
        self.assertTrue(self.admin.is_staff)
        self.assertFalse(self.manager.is_staff)

    def test_delete_user_deactivates(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(reverse("user-detail", args=[self.keeper.pk])).status_code, 200)
        self.keeper.refresh_from_db()
        self.assertFalse(self.keeper.is_active)
        self.assertTrue(AuditLog.objects.filter(action="DEACTIVATE").exists())
        self.assertEqual(self.client.delete(reverse("user-detail", args=[self.admin.pk])).status_code, 400)

    def test_admin_cannot_change_own_role(self):
        self.client.force_authenticate(self.admin)
        r = self.client.patch(reverse("user-detail", args=[self.admin.pk]), {"role": "MANAGER"})
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(reverse("user-detail", args=[self.admin.pk]), {"phone": "0788000000"})
        self.assertEqual(r.status_code, 200)
        r = self.client.patch(reverse("user-detail", args=[self.keeper.pk]), {"role": "PROCUREMENT"})
        self.assertEqual(r.data["role"], "PROCUREMENT")

    def test_audit_log_is_admin_only(self):
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(reverse("auditlog-list")).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(reverse("auditlog-list")).status_code, 200)

    def test_login_is_audited(self):
        r = self.client.post(reverse("token_obtain_pair"), {"username": "man", "password": "pass12345!"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="LOGIN", user=self.manager).exists())
        self.manager.refresh_from_db()
        self.assertIsNotNone(self.manager.last_login)  # shown as "Last sign-in" on the Users page
        r = self.client.post(reverse("token_obtain_pair"), {"username": "man", "password": "wrong-password"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(AuditLog.objects.filter(action="LOGIN", user=self.manager).count(), 1)

    def test_alerts_are_for_admin_and_manager_only(self):
        Alert.objects.create(tier="CRITICAL", kind="STOCKOUT_RISK", message="a", dedup_key="1")
        Alert.objects.create(tier="ADVISORY", kind="EXPIRING_LOT", message="b", dedup_key="2")
        Alert.objects.create(tier="WARNING", kind="SHIPMENT_LATE", message="c", dedup_key="3")
        codes = {}
        for user in (self.admin, self.manager, self.keeper, self.dispatcher):
            self.client.force_authenticate(user)
            r = self.client.get(reverse("alert-list"))
            codes[user.role] = r.data["count"] if r.status_code == 200 else r.status_code
        self.assertEqual(codes, {"ADMIN": 3, "MANAGER": 3, "STOREKEEPER": 403, "DISPATCHER": 403})

    def test_only_manager_resolves_alerts(self):
        alert = Alert.objects.create(tier="ADVISORY", kind="EXPIRING_LOT", message="b", dedup_key="2")
        self.client.force_authenticate(self.keeper)
        self.assertEqual(self.client.post(reverse("alert-acknowledge", args=[alert.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("alert-resolve", args=[alert.pk])).status_code, 403)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(reverse("alert-resolve", args=[alert.pk])).status_code, 200)

    def test_ai_endpoints_are_for_managers(self):
        self.client.force_authenticate(self.keeper)
        self.assertEqual(self.client.get(reverse("ai-overview")).status_code, 403)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(reverse("ai-overview")).status_code, 200)
