from rest_framework.response import Response

from back.apibase import BaseApiView
from back.roles import IsAdminRole
from user.models import AuditLog, audit_from_request

from . import engine


class HayabusaRulesView(BaseApiView):
    """Admin-only Hayabusa rules management.

    GET  -> inspect the rules directory (existence, rule count, version)
    POST -> pull the latest hayabusa-rules repo (via `hayabusa update-rules`)
    POST + `hayabusa_zip` file part -> install a manual Hayabusa release zip
            (replaces the contents of backend/external/hayabusa)
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminRole]

    def get(self, request):
        return Response(engine.status())

    def post(self, request):
        # Manual upload of a Hayabusa release archive: it replaces the whole
        # external/hayabusa tree (binary + config + rules), not just rules.
        upload = request.FILES.get("hayabusa_zip")
        if upload is not None:
            return self._post_zip(request, upload)
        # The pull is synchronous (same contract as the hayabusa run): the
        # frontend gets the before/after counts and the git output so the
        # admin sees exactly what changed or why it failed.
        result = engine.update_rules()
        audit_from_request(
            AuditLog.Action.HAYABUSA_RULES_UPDATE, request,
            target="hayabusa_rules",
            detail={
                "ok": result["ok"],
                "before": result["rule_count_before"],
                "after": result["rule_count_after"],
            },
        )
        status_code = 200 if result["ok"] else 502
        return Response(result, status=status_code)

    def _post_zip(self, request, upload):
        if upload.size > engine.MAX_ZIP_SIZE:
            return self.bad_request(
                f"Archive too large (max {engine.MAX_ZIP_SIZE // (1024 * 1024)} MB)"
            )
        # Django stores big uploads in a TemporaryUploadedFile; use its path
        # directly rather than copying it into memory.
        import tempfile
        tmp_path = None
        try:
            try:
                if hasattr(upload, "temporary_file_path"):
                    zip_path = upload.temporary_file_path()
                else:
                    fd, tmp_path = tempfile.mkstemp(suffix=".zip")
                    with open(fd, "wb") as f:
                        for chunk in upload.chunks():
                            f.write(chunk)
                    zip_path = tmp_path

                result = engine.install_zip(zip_path)
            finally:
                if tmp_path:
                    import os
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
        except Exception as exc:  # never leak a 500 for a bad archive
            result = {"ok": False, "error": str(exc),
                      "rule_count_before": 0, "rule_count_after": 0, "files": 0}

        audit_from_request(
            AuditLog.Action.HAYABUSA_RULES_UPDATE, request,
            target="hayabusa_rules",
            detail={
                "mode": "zip",
                "filename": upload.name,
                "ok": result["ok"],
                "before": result["rule_count_before"],
                "after": result["rule_count_after"],
                "error": result.get("error", ""),
            },
        )
        if not result["ok"]:
            return Response(result, status=400)
        return Response(result)
