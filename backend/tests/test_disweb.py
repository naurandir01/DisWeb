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


class HayabusaRulesTests(TestCase):
    def _engine(self):
        from hayabusa import engine
        return engine

    def test_inspect_counts_rule_files_only(self):
        import os, tempfile
        engine = self._engine()
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "rule_a.yml"), "w") as f:
                f.write("title: a\nrule:\n  id: a\n")
            with open(os.path.join(d, "config.txt"), "w") as f:
                f.write("not yaml")
            os.makedirs(os.path.join(d, ".git"))
            with open(os.path.join(d, ".git", "rule.yml"), "w") as f:
                f.write("rule:\n")
            info = engine.inspect_rules_dir(d)
            self.assertTrue(info["exists"])
            self.assertEqual(info["rule_count"], 1)
            self.assertEqual(info["rule_files"], ["rule_a.yml"])

    def test_inspect_missing_dir(self):
        engine = self._engine()
        info = engine.inspect_rules_dir("/nonexistent/hayabusa/rules")
        self.assertFalse(info["exists"])
        self.assertEqual(info["rule_count"], 0)

    def test_rules_endpoint_requires_admin_for_update(self):
        user = User.objects.create_user("analyst", password="x")
        Profile.objects.get_or_create(user=user, defaults={"role": "ANALYST"})
        client = _client_for(user)
        res = client.post("/api/settings/hayabusa/rules/")
        self.assertEqual(res.status_code, 403)

    def test_rules_endpoint_get_status(self):
        user = User.objects.create_user("admin", password="x")
        Profile.objects.get_or_create(user=user, defaults={"role": "ADMIN"})
        client = _client_for(user)
        res = client.get("/api/settings/hayabusa/rules/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("rule_count", res.data)

    def test_update_endpoint_audits(self):
        from unittest.mock import patch
        user = User.objects.create_user("admin2", password="x")
        Profile.objects.get_or_create(user=user, defaults={"role": "ADMIN"})
        client = _client_for(user)
        fake = {
            "ok": True, "returncode": 0, "stdout": "", "stderr": "",
            "rule_count_before": 0, "rule_count_after": 2,
        }
        with patch("hayabusa.engine.update_rules", return_value=fake):
            res = client.post("/api/settings/hayabusa/rules/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["rule_count_after"], 2)
        self.assertTrue(AuditLog.objects.filter(
            action="HAYABUSA_RULES_UPDATE").exists())


    def test_rule_detail_endpoint_with_trailing_slash(self):
        # Regression: the pattern used to be 'yara/<uuid>' without a trailing
        # slash while the frontend requests '/yara/<uuid>/' — POST then 404'd.
        user = User.objects.create_user("ruleadmin", password="x")
        Profile.objects.create(user=user, role="ADMIN")
        client = _client_for(user)
        res = client.post("/api/yara/", {
            "yararule_name": "DetailRule",
            "yararule_description": "",
            "yararule_content": "rule DetailRule { condition: false }",
        })
        rule_id = res.data["id_yararule"]
        res = client.get(f"/api/yara/{rule_id}/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("rule DetailRule", res.data["yararule_content"])


class YaraPermissionTests(TestCase):
    def test_analyst_can_create_and_viewer_cannot(self):
        analyst = User.objects.create_user("yanalyst", password="x")
        Profile.objects.create(user=analyst, role="ANALYST")
        res = _client_for(analyst).post("/api/yara/", {
            "yararule_name": "AnalystRule",
            "yararule_description": "from analyst",
            "yararule_content": "rule AnalystRule { condition: false }",
        })
        self.assertEqual(res.status_code, 201)
        viewer = User.objects.create_user("yviewer", password="x")
        Profile.objects.create(user=viewer, role="VIEWER")
        res = _client_for(viewer).post("/api/yara/", {
            "yararule_name": "ViewerRule",
            "yararule_content": "rule ViewerRule { condition: false }",
        })
        self.assertEqual(res.status_code, 403)


class HayabusaZipUploadTests(TestCase):
    def _zip(self, files):
        import io, zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        buf.seek(0)
        return buf

    def test_install_zip_replaces_target(self):
        import os, tempfile
        from hayabusa import engine
        with tempfile.TemporaryDirectory() as work:
            target = os.path.join(work, "hayabusa")
            os.makedirs(os.path.join(target, "rules"))
            with open(os.path.join(target, "old.txt"), "w") as f:
                f.write("old")
            zpath = os.path.join(work, "hayabusa.zip")
            with open(zpath, "wb") as f:
                f.write(self._zip({
                    "hayabusa-3.1.0/hayabusa": "ELF",
                    "hayabusa-3.1.0/rules/r.yml": "title: x\nrule:\n  id: x\n",
                    "hayabusa-3.1.0/rules/other.yml": "title: y\nrule:\n  id: y\n",
                }).getvalue())
            res = engine.install_zip(zpath, target)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["rule_count_after"], 2)
            self.assertFalse(os.path.exists(os.path.join(target, "old.txt")))
            self.assertTrue(os.path.isfile(os.path.join(target, "hayabusa")))
            self.assertTrue(os.path.isdir(os.path.join(target, "rules")))

    def test_install_zip_rejects_traversal(self):
        import os, tempfile
        from hayabusa import engine
        with tempfile.TemporaryDirectory() as work:
            target = os.path.join(work, "hayabusa")
            os.makedirs(os.path.join(target, "rules"))
            zpath = os.path.join(work, "bad.zip")
            with open(zpath, "wb") as f:
                f.write(self._zip({"../../evil.txt": "x"}).getvalue())
            res = engine.install_zip(zpath, target)
            self.assertFalse(res["ok"])
            self.assertIn("Unsafe path", res["error"])
            self.assertTrue(os.path.isdir(os.path.join(target, "rules")))

    def test_install_zip_rejects_non_hayabusa_archive(self):
        import os, tempfile
        from hayabusa import engine
        with tempfile.TemporaryDirectory() as work:
            target = os.path.join(work, "hayabusa")
            os.makedirs(target)
            zpath = os.path.join(work, "random.zip")
            with open(zpath, "wb") as f:
                f.write(self._zip({"docs/readme.txt": "hello"}).getvalue())
            res = engine.install_zip(zpath, target)
            self.assertFalse(res["ok"])

    def test_upload_endpoint_requires_admin(self):
        user = User.objects.create_user("viewer", password="x")
        Profile.objects.get_or_create(user=user, defaults={"role": "VIEWER"})
        client = _client_for(user)
        res = client.post("/api/settings/hayabusa/rules/", {
            "hayabusa_zip": self._zip({"hayabusa/rules/r.yml": "rule:\n"}),
        }, format="multipart")
        self.assertEqual(res.status_code, 403)

    def test_upload_endpoint_installs_and_audits(self):
        from unittest.mock import patch
        user = User.objects.create_user("admin3", password="x")
        Profile.objects.get_or_create(user=user, defaults={"role": "ADMIN"})
        client = _client_for(user)
        fake = {"ok": True, "error": "", "rule_count_before": 0,
                "rule_count_after": 3, "files": 5}
        z = self._zip({"hayabusa/rules/r.yml": "rule:\n"})
        z.name = "hayabusa.zip"
        with patch("hayabusa.engine.install_zip", return_value=fake) as patched:
            res = client.post("/api/settings/hayabusa/rules/",
                              {"hayabusa_zip": z}, format="multipart")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["rule_count_after"], 3)
        self.assertTrue(patched.called)
        entry = AuditLog.objects.filter(action="HAYABUSA_RULES_UPDATE").first()
        self.assertEqual(entry.detail["mode"], "zip")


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
