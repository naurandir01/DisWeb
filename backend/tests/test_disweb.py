# backend/tests/test_disweb.py
"""Unit + API tests for DisWeb core invariants.

Run: `cd backend && python manage.py test tests`
Uses the SQLite database when SECRET_KEY is the DEV default (see settings.py).
"""
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from back.filters import (
    apply_grid_filters, build_filter_kwargs, escape_filter_value, sanitize_field,
)
from back.roles import IsAdminRole, IsAdminOrAnalyst
from case.models import Case
from ioc.models import IOC, IOCType
from source.models import Source
from stix.builder import build_case_bundle
from stix.importer import StixImportError, import_bundle
from user.models import AuditLog, Profile


def _client_for(user):
    client = APIClient()
    token = RefreshToken.for_user(user).access_token
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


class FilterTests(TestCase):
    ALLOWED = {"key": "reg_key", "ts": "reg_ts", "name": "reg_value"}

    def test_whitelist_rejects_unknown_field(self):
        with self.assertRaises(ValidationError):
            sanitize_field("password", self.ALLOWED)

    def test_negated_operators_are_marked(self):
        kwargs, negated = build_filter_kwargs("key", "doesNotContain", "x", self.ALLOWED)
        self.assertEqual(kwargs, {"reg_key__contains": "x"})
        self.assertTrue(negated)
        kwargs, negated = build_filter_kwargs("key", "notEquals", "x", self.ALLOWED)
        self.assertEqual(kwargs, {"reg_key__exact": "x"})
        self.assertTrue(negated)

    def test_null_operators(self):
        kwargs, negated = build_filter_kwargs("key", "isEmpty", None, self.ALLOWED)
        self.assertEqual(kwargs, {"reg_key__isnull": True})
        self.assertTrue(negated)

    def test_is_any_of_splits_values(self):
        kwargs, _ = build_filter_kwargs("key", "isAnyOf", "a, b ,c", self.ALLOWED)
        self.assertEqual(kwargs, {"reg_key__in": ["a", "b", "c"]})

    def test_unknown_operator_rejected(self):
        with self.assertRaises(ValidationError):
            build_filter_kwargs("key", "dropTable", "x", self.ALLOWED)

    def test_escape_filter_value(self):
        self.assertEqual(escape_filter_value('a"b'), 'a\\"b')
        self.assertEqual(escape_filter_value("a'b"), "a\\'b")
        self.assertEqual(escape_filter_value("a\\b"), "a\\\\b")
        self.assertEqual(escape_filter_value(None), "")


class RoleTests(TestCase):
    def _req(self, user, method="GET"):
        from types import SimpleNamespace
        return SimpleNamespace(user=user, method=method)

    def test_admin_only_blocks_analyst_write_allows_read(self):
        user = User.objects.create_user("a", password="x")
        Profile.objects.create(user=user, role="ANALYST")
        perm = IsAdminRole()
        self.assertTrue(perm.has_permission(self._req(user, "GET"), None))
        self.assertFalse(perm.has_permission(self._req(user, "DELETE"), None))

    def test_superuser_always_admin(self):
        user = User.objects.create_superuser("su", password="x")
        self.assertTrue(IsAdminRole().has_permission(self._req(user, "DELETE"), None))

    def test_viewer_cannot_write_ioc(self):
        user = User.objects.create_user("v", password="x")
        Profile.objects.create(user=user, role="VIEWER")
        perm = IsAdminOrAnalyst()
        self.assertTrue(perm.has_permission(self._req(user, "GET"), None))
        self.assertFalse(perm.has_permission(self._req(user, "POST"), None))

    def test_user_without_profile_is_analyst(self):
        user = User.objects.create_user("noprofile", password="x")
        Profile.objects.filter(user=user).delete()
        self.assertTrue(IsAdminOrAnalyst().has_permission(self._req(user, "POST"), None))
        self.assertFalse(IsAdminRole().has_permission(self._req(user, "POST"), None))


class StixTests(TestCase):
    def setUp(self):
        self.case = Case.objects.create(case_name="TEST")
        self.source = Source.objects.create(
            source_name="disk.vmdk", source_case=self.case,
            source_type="vmdk", source_hash_sha256="a" * 64,
        )
        self.ip_type = IOCType.objects.create(ioctype_value="ipv4-addr")

    def test_bundle_shape_and_deterministic_ids(self):
        IOC.objects.create(ioc_case=self.case, ioc_src=self.source,
                           ioc_type=self.ip_type, ioc_value="1.2.3.4")
        b1 = build_case_bundle(self.case)
        b2 = build_case_bundle(self.case)
        self.assertEqual(b1["type"], "bundle")
        self.assertEqual([o["id"] for o in b1["objects"]],
                         [o["id"] for o in b2["objects"]])
        types = [o["type"] for o in b1["objects"]]
        self.assertIn("identity", types)
        self.assertIn("x-disweb-evidence", types)
        self.assertIn("ipv4-addr", types)

    def test_import_roundtrip_creates_iocs(self):
        IOC.objects.create(ioc_case=self.case, ioc_src=self.source,
                           ioc_type=self.ip_type, ioc_value="5.6.7.8")
        bundle = build_case_bundle(self.case)
        case2 = Case.objects.create(case_name="TEST2")
        source2 = Source.objects.create(source_name="d2", source_case=case2)
        report = import_bundle(bundle, case=case2, source=source2)
        self.assertGreaterEqual(report.created, 1)
        self.assertTrue(IOC.objects.filter(
            ioc_case=case2, ioc_src=source2, ioc_value="5.6.7.8").exists())

    def test_import_is_idempotent(self):
        bundle = {
            "type": "bundle", "id": "bundle--1",
            "objects": [{"type": "ipv4-addr", "spec_version": "2.1",
                         "id": "ipv4-addr--1", "value": "9.9.9.9"}],
        }
        r1 = import_bundle(bundle, case=self.case, source=self.source)
        r2 = import_bundle(bundle, case=self.case, source=self.source)
        self.assertEqual(r1.created, 1)
        self.assertEqual(r2.created, 0)
        self.assertEqual(r2.duplicates, 1)

    def test_malformed_bundle_rejected_wholesale(self):
        with self.assertRaises(StixImportError):
            import_bundle({"type": "not-a-bundle"}, case=self.case, source=self.source)
        with self.assertRaises(StixImportError):
            import_bundle({"type": "bundle", "objects": "nope"},
                          case=self.case, source=self.source)
        self.assertEqual(IOC.objects.count(), 0)

    def test_indicator_pattern_parsed(self):
        bundle = {
            "type": "bundle", "id": "bundle--2",
            "objects": [{"type": "indicator", "spec_version": "2.1",
                         "id": "indicator--1",
                         "pattern": "[domain-name:value = 'evil.example']"}],
        }
        report = import_bundle(bundle, case=self.case, source=self.source)
        self.assertEqual(report.created, 1)
        self.assertTrue(IOC.objects.filter(ioc_value="evil.example").exists())


class ApiRbacTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", password="x")
        Profile.objects.create(user=self.admin, role="ADMIN")
        self.viewer = User.objects.create_user("viewer", password="x")
        Profile.objects.create(user=self.viewer, role="VIEWER")
        self.case = Case.objects.create(case_name="TEST")

    def test_unauthenticated_rejected(self):
        resp = APIClient().get(f"/api/cases/{self.case.id_case}/")
        self.assertIn(resp.status_code, (401, 403))

    def test_case_get_ok(self):
        resp = _client_for(self.viewer).get(f"/api/cases/{self.case.id_case}/")
        self.assertEqual(resp.status_code, 200)

    def test_case_delete_requires_admin(self):
        resp = _client_for(self.viewer).delete(f"/api/cases/{self.case.id_case}/")
        self.assertEqual(resp.status_code, 403)

    def test_case_delete_blocked_when_source_linked(self):
        Source.objects.create(source_name="d", source_case=self.case)
        resp = _client_for(self.admin).delete(f"/api/cases/{self.case.id_case}/")
        self.assertEqual(resp.status_code, 409)

    def test_bad_case_uuid_returns_404(self):
        resp = _client_for(self.viewer).get("/api/cases/not-a-uuid/meili")
        self.assertEqual(resp.status_code, 404)

    def test_source_get_masks_encryption_key(self):
        src = Source.objects.create(
            source_name="d", source_case=self.case,
            source_key={"key_type": "passphrase", "value": "secret"},
        )
        resp = _client_for(self.viewer).get(f"/api/sources/{src.id_source}/")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("source_key", resp.json())

    def test_source_list_masks_encryption_key(self):
        Source.objects.create(
            source_name="d", source_case=self.case,
            source_key={"key_type": "passphrase", "value": "secret"},
        )
        resp = _client_for(self.viewer).get("/api/sources/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json())
        for row in resp.json():
            self.assertNotIn("source_key", row)

    def test_case_list_and_sources_404_on_unknown_case(self):
        unknown = "00000000-0000-0000-0000-000000000000"
        client = _client_for(self.admin)
        self.assertEqual(client.get(f"/api/cases/{unknown}/").status_code, 404)
        self.assertEqual(client.get(f"/api/cases/{unknown}/sources").status_code, 404)


class AuditTests(TestCase):
    def test_audit_appends_entry(self):
        user = User.objects.create_user("u", password="x")
        AuditLog.log(action=AuditLog.Action.CASE_CREATE, user=user, target="t")
        self.assertEqual(AuditLog.objects.count(), 1)
        self.assertEqual(AuditLog.objects.first().action, "CASE_CREATE")


class CaseSourceMaskTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", password="x")
        Profile.objects.create(user=self.admin, role="ADMIN")
        self.case = Case.objects.create(case_name="TEST")

    def test_case_sources_list_masks_encryption_key(self):
        Source.objects.create(
            source_name="d", source_case=self.case,
            source_key={"key_type": "passphrase", "value": "secret"},
        )
        resp = _client_for(self.admin).get(f"/api/cases/{self.case.id_case}/sources")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json())
        for row in resp.json():
            self.assertNotIn("source_key", row)


class TargetCacheTests(TestCase):
    def test_lru_is_bounded_and_invalidation_drops_entry(self):
        de = _dissect_engine()
        de.invalidate_target_cache()
        opened = []
        closed = []

        class FakeTarget:
            def __init__(self, n, path):
                self.n = n
                self.path = path
            def close(self):
                closed.append(self.path)

        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i in range(de._TARGET_CACHE_MAX + 2):
                p = os.path.join(d, f"img{i}.dd")
                with open(p, "wb") as f:
                    f.write(b"x")
                paths.append(p)

            def fake_open(path):
                t = FakeTarget(len(opened), path)
                opened.append(path)
                return t

            with _patch_target_open(de, fake_open):
                first = de.get_target(paths[0])
                # same path returns the SAME cached instance (no reopen)
                self.assertIs(de.get_target(paths[0]), first)
                for p in paths[1:]:
                    de.get_target(p)
                self.assertLessEqual(len(de._target_cache), de._TARGET_CACHE_MAX)

                last = paths[-1]
                de.invalidate_target_cache(last)
                self.assertNotIn((last, None, None), de._target_cache)
                self.assertIn(last, closed)
            de.invalidate_target_cache()
            self.assertEqual(len(de._target_cache), 0)


def _dissect_engine():
    """Import source.dissect_engine avoiding dissect/openssl import issues."""
    from source import dissect_engine
    return dissect_engine


class _patch_target_open:
    def __init__(self, module, fake_open):
        self.module = module
        self.fake_open = fake_open

    def __enter__(self):
        self.original = self.module.Target.open
        self.module.Target.open = staticmethod(self.fake_open)
        return self

    def __exit__(self, *exc):
        self.module.Target.open = self.original
        return False
