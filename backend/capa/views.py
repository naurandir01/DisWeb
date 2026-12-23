from rest_framework.response import Response

from back.apibase import BaseApiView
from back.roles import IsAdminRole
from user.models import AuditLog, audit_from_request

from . import engine


class CapaRulesView(BaseApiView):
    """Admin-only CAPA rules/tool management.

    GET  -> inspect the installation (binary, rule count, versions)
    POST + `capa_zip` file part -> install a capa release zip (binary+rules)
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminRole]

    def get(self, request):
        return Response(engine.status())

    def post(self, request):
        upload = request.FILES.get("capa_zip")
        if upload is None:
            return self.bad_request(
                "capa_zip multipart field required (release zip with the "
                "binary and rules)")
        if upload.size > engine.MAX_ZIP_SIZE:
            return self.bad_request(
                f"Archive too large (max {engine.MAX_ZIP_SIZE // (1024 * 1024)} MB)")

        import tempfile
        import os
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
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
        except Exception as exc:  # never leak a 500 for a bad archive
            result = {"ok": False, "error": str(exc)}

        audit_from_request(
            AuditLog.Action.TASK_LAUNCH, request,  # generic admin action bucket
            target="capa_install",
            detail={
                "filename": upload.name,
                "ok": result.get("ok"),
                "version": result.get("version"),
                "rule_count_after": result.get("rule_count_after"),
                "error": result.get("error", ""),
            },
        )
        if not result.get("ok"):
            return Response(result, status=400)
        return Response(result)
