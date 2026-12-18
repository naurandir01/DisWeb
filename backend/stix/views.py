# backend/stix/views.py
import json

from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework import status

from back.apibase import BaseApiView
from back.roles import IsAdminOrAnalyst, IsAdminRole
from case.models import Case
from source.models import Source
from user.models import AuditLog, audit_from_request
from .builder import build_case_bundle
from .importer import import_bundle, StixImportError
from .models import StixExport


class CaseStixExportView(BaseApiView):
    """Export a case as a downloadable STIX 2.1 bundle.

    GET /api/cases/<id_case>/stix/
    Every export is persisted (StixExport) and audited.
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminOrAnalyst]

    def get(self, request, id_case):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found("Case not found")

        bundle = build_case_bundle(case)

        # Persist the snapshot (evidence of what left the platform)
        export = StixExport.objects.create(
            export_case=case,
            created_by=request.user if request.user.is_authenticated else None,
            object_count=len(bundle["objects"]),
            payload=bundle,
        )

        audit_from_request(
            AuditLog.Action.STIX_EXPORT, request,
            target=f"stix-export={export.id_export};case={case.id_case}",
            detail={"objects": len(bundle["objects"])},
        )

        response = HttpResponse(
            content=__import__("json").dumps(bundle, indent=2),
            content_type="application/json",
        )
        safe_name = (case.case_name or "case").replace(" ", "_")
        response["Content-Disposition"] = (
            f'attachment; filename="{safe_name}_stix2.json"'
        )
        return response


class StixExportsView(BaseApiView):
    """List past exports (traceability).

    GET:  list exports (any authenticated user)
    DELETE /api/stix/exports/<id_export>/: purge one export snapshot —
          ADMIN only, audited. Needed when exports (which PROTECT the case)
          are the last blockers of a case deletion.
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminRole]

    def get(self, request):
        return Response(list(
            StixExport.objects.select_related("export_case").values(
                "id_export", "export_case__case_name", "object_count",
                "created_at", "created_by__username",
            )
        ))

    def delete(self, request, id_export=None):
        if not id_export:
            return self.bad_request("Export id is required")
        try:
            export = StixExport.objects.select_related("export_case").get(
                id_export=id_export
            )
        except (StixExport.DoesNotExist, ValueError):
            return self.not_found("Export not found")

        audit_from_request(
            AuditLog.Action.STIX_EXPORT_DELETE, request,
            target=f"stix-export={export.id_export};case={export.export_case_id}",
            detail={
                "purged_by_admin": True,
                "object_count": export.object_count,
                "created_at": str(export.created_at),
            },
        )
        export.delete()
        return Response({"detail": f"STIX export {id_export} purged"})


class StixImportView(BaseApiView):
    """Import a STIX 2.1 bundle as IoCs into a case/source.

    POST /api/stix/import/
    Body (application/json):
        {
          "id_case": "<uuid>",
          "id_source": "<uuid>",
          "bundle": { ... raw STIX bundle ... }
        }

    Strict validation: malformed bundle -> 400, nothing imported.
    RBAC: ANALYST+ (VIEWER read-only). Audited with the import report.
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminOrAnalyst]

    def post(self, request):
        body = request.data if hasattr(request, "data") else {}
        if not isinstance(body, dict):
            return self.bad_request("JSON body expected")

        id_case = body.get("id_case")
        id_source = body.get("id_source")
        bundle = body.get("bundle")
        if not id_case or not id_source or not isinstance(bundle, dict):
            return self.bad_request("id_case, id_source and bundle are required")

        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found("Case not found")
        try:
            source = Source.objects.get(id_source=id_source, source_case=case)
        except (Source.DoesNotExist, ValueError):
            return self.not_found("Source not found in this case")

        try:
            report = import_bundle(bundle, case=case, source=source)
        except StixImportError as exc:
            return self.bad_request(f"Invalid STIX bundle: {exc}")

        audit_from_request(
            AuditLog.Action.STIX_IMPORT, request,
            target=f"case={case.id_case};source={source.id_source}",
            detail=report.as_dict(),
        )
        return Response({"detail": "STIX bundle imported", "report": report.as_dict()})


class StixValidateView(BaseApiView):
    """Dry-run validation of a bundle (no writes).

    POST /api/stix/validate/  — same payload as import, minus persistence.
    Useful for the frontend 'preview import' step.
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminOrAnalyst]

    def post(self, request):
        body = request.data if hasattr(request, "data") else {}
        bundle = body.get("bundle") if isinstance(body, dict) else None
        if not isinstance(bundle, dict):
            return self.bad_request("bundle is required")

        from .importer import _parse_pattern, _SCO_TO_IOCTYPE, _HASH_PROPS
        if bundle.get("type") != "bundle" or not isinstance(bundle.get("objects"), list):
            return self.bad_request("Not a STIX bundle")

        stats = {"objects": len(bundle["objects"]), "importable": 0, "other": 0}
        for obj in bundle["objects"]:
            otype = obj.get("type") if isinstance(obj, dict) else None
            if otype in _SCO_TO_IOCTYPE and obj.get("value"):
                stats["importable"] += 1
            elif otype == "file" and isinstance(obj.get("hashes"), dict) and \
                    any(p.upper() in _HASH_PROPS for p in obj["hashes"]):
                stats["importable"] += 1
            elif otype == "indicator" and _parse_pattern(obj.get("pattern")):
                stats["importable"] += 1
            else:
                stats["other"] += 1
        return Response(stats)
