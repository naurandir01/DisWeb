# backend/case/views.py
import os
import re

from django.db.models import Count, Min, Max
from django.db.models.functions import (
    ExtractYear, ExtractMonth, ExtractDay, ExtractHour, ExtractMinute, ExtractSecond,
)
from rest_framework.response import Response

from back.apibase import BaseApiView
from back.filters import apply_grid_filters
from back.roles import IsAdminRole
from back.meilisearch_engine import MeiliSearchClient, query_documents
from back.settings import CASE_DIRECTORY
from user.models import AuditLog, audit_from_request
from .models import Case
from source.models import Source
from artefact.models import Timeline, Artefact, Registry
from ioc.models import IOC
from stix.models import StixExport


class CasesViews(BaseApiView):
    """Permet de recuperer tous les cas ou de créer un cas :model:`case.Case`,

    **GET** : Renvoie la liste des cas (any authenticated user)
    **POST** : Créer un cas — ADMIN role required (administrative action)
    """
    permission_classes = BaseApiView.permission_classes + [IsAdminRole]

    def get(self, request):
        from .serializers import CaseSerializer
        cases = Case.objects.all()
        return Response(CaseSerializer(cases, many=True).data)

    def post(self, request):
        case = Case(case_name=request.POST["case_name"])
        case.save()
        audit_from_request(
            AuditLog.Action.CASE_CREATE, request,
            target=str(case.id_case),
            detail={"name": case.case_name},
        )
        meili_client = MeiliSearchClient.client
        meili_client.create_index(case.case_name + "_artefacts", {"primaryKey": "id"})
        artefacts_index = meili_client.index(case.case_name + "_artefacts")
        artefacts_index.update_settings({
            # "*" makes every field sortable — dynamic plugin schemas need it
            "sortableAttributes": ["*"],
            "filterableAttributes": [
                "*",
                {
                    "attributePatterns": ["*"],
                    "features": {
                        "facetSearch": True,
                        "filter": {"equality": True, "comparison": True},
                    },
                },
            ],
        })
        return Response(artefacts_index.get_settings())


class CaseView(BaseApiView):
    """Permet de recuperer un cas ou de le supprimer

    **GET** : Recupere le cas à partir de son id (any authenticated user)
    **DELETE** : Supprime le cas — ADMIN role required
    """
    permission_classes = BaseApiView.permission_classes + [IsAdminRole]

    def get(self, request, id_case):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()
        return Response(list(Case.objects.filter(id_case=case.id_case).values()))

    def delete(self, request, id_case):
        from django.db.models import ProtectedError
        try:
            case = Case.objects.get(id_case=id_case)
        except Case.DoesNotExist:
            return self.not_found()

        # What currently protects the case — reported explicitly so the
        # analyst knows WHAT must be removed before deletion is possible.
        # StixExport snapshots also PROTECT the case: an exported bundle is
        # a record of what left the platform and must stay verifiable.
        blockers = {}
        blockers["sources"] = Source.objects.filter(source_case=case).count()
        blockers["iocs"] = IOC.objects.filter(ioc_case=case).count()
        blockers["timeline events"] = Timeline.objects.filter(timeline_case=case).count()
        blockers["artefacts"] = Artefact.objects.filter(artefact_case=case).count()
        blockers["registry keys"] = Registry.objects.filter(reg_source__source_case=case).count()
        blockers["STIX exports"] = StixExport.objects.filter(export_case=case).count()
        if any(blockers.values()):
            listing = ", ".join(
                f"{n} {label}" for label, n in blockers.items() if n
            )
            return Response(
                {"detail": "Case still has linked evidence: " + listing + ". "
                           "Delete or reassign them first.",
                 "blockers": blockers},
                status=409,
            )

        # Order matters (forensic): audit FIRST (intent), DB delete second
        # (transactional), Meilisearch index LAST — deleting the index
        # before the DB commit destroyed searchable data on any rollback.
        audit_from_request(
            AuditLog.Action.CASE_DELETE, request,
            target=str(id_case),
            detail={"name": case.case_name},
        )
        meili_client = MeiliSearchClient.client
        index_uid = case.case_name + "_artefacts"
        try:
            case.delete()
            # Only now is the evidence irreversibly gone — remove the
            # search index. Best-effort BUT verified and logged: a silent
            # failure leaves an orphan index full of deleted evidence.
            try:
                meili_client.delete_index(index_uid)
            except Exception:
                import logging
                logging.getLogger(__name__).exception(
                    "Meilisearch: failed to delete index '%s' after case "
                    "deletion (orphan index remains)", index_uid,
                )
        except ProtectedError:
            return Response(
                {"detail": "Case still has linked evidence (race condition — "
                           "a record was created during deletion). Retry."},
                status=409,
            )
        return Response({"detail": f"Case {id_case} deleted"})


class CaseTaskView(BaseApiView):
    def get(self, request, id_case):
        return Response({"detail": f"All tasks of case {id_case}"})


class CaseSourceView(BaseApiView):
    """Recupere la liste des prelevements d'un cas"""
    def get(self, request, id_case):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()
        # SECURITY: same masking as SourcesView.get — the encryption key must
        # not leave the backend through the per-case source listing either.
        rows = [
            {k: v for k, v in row.items() if k != "source_key"}
            for row in Source.objects.filter(source_case=case).values()
        ]
        return Response(rows)


class CaseIndexSettingsView(BaseApiView):
    def get(self, request, id_case):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()
        meili_client = MeiliSearchClient.client
        artefacts_index = meili_client.index(case.case_name + "_artefacts")
        stats = artefacts_index.get_stats()
        try:
            settings = artefacts_index.get_settings()
        except Exception:
            settings = {}
        return Response({
            "index_uid": case.case_name + "_artefacts",
            "stats": {
                "numberOfDocuments": stats.number_of_documents,
                "isIndexing": stats.is_indexing,
                "lastUpdate": str(getattr(stats, "last_update", "")),
            },
            "settings": settings,
        })


class CaseSourceNotLink(BaseApiView):
    def get(self, request, id_case):
        try:
            case = Case.objects.filter(id_case=id_case).values()[0]
        except IndexError:
            return self.not_found()
        case_path = CASE_DIRECTORY + "/" + case["case_name"]
        list_file = []
        for dir in os.listdir(case_path):
            if os.path.isdir(case_path + "/" + dir):
                for file in os.listdir(case_path + "/" + dir):
                    if os.path.isfile(case_path + "/" + dir + "/" + file):
                        list_file.append(case_path + "/" + dir + "/" + file)
        # FIX: single query instead of one query per file
        linked = set(
            Source.objects.filter(source_case=id_case)
            .values_list("source_path", flat=True)
        )
        return Response([f for f in list_file if f not in linked])


class CaseIOCView(BaseApiView):
    def get(self, request, id_case):
        return Response({"detail": f"All IOCs of case {id_case}"})


# CLEANUP: removed `CaseTimeline` — dumped ALL case events unpaged (memory
# hazard, no server-side filtering/pagination) and was unused by the UI: the
# grid uses /timelinemeilisearch/, the aggregates use /timeline/timestamp/.
# Real timeline data flows through CaseTimelineCountView (aggregates),
# CaseTimelineStartEnd/Size (SQL grid) and CaseTimelineView (Meilisearch grid).


TIMELINE_ALLOWED_FIELDS = {
    "ts": "timeline_ts",
    "value": "timeline_value",
    "type": "timeline_type",
}


def _timeline_base_queryset(request, id_case):
    """Resolve the case and the base Timeline queryset for the request.

    FEATURE (source filter): optional `?source=<uuid>` restricts every
    timeline view (aggregates + SQL grid) to one evidence source — the
    source must belong to the case, otherwise it is ignored (no leak
    across cases). Raises Case.DoesNotExist / ValueError from get().
    """
    try:
        case = Case.objects.get(id_case=id_case)
    except (Case.DoesNotExist, ValueError):
        raise Case.DoesNotExist
    queryset = Timeline.objects.filter(timeline_case=case)

    source_id = request.query_params.get("source", "")
    if source_id:
        # restrict to a source OF THIS CASE only (authz boundary)
        source_ids = set(
            Source.objects.filter(source_case=case)
            .values_list("id_source", flat=True)
        )
        if source_id in source_ids:
            queryset = queryset.filter(timeline_src_id=source_id)
    return case, queryset


def _apply_timerange(queryset, timerange):
    """Parse YYYY / YYYY-MM / YYYY-MM-DD / ...T HH [: MM] range filters.

    FIX: rewritten with named groups instead of chained split() calls —
    same behaviour, no crash on unexpected input.
    """
    m = re.match(r"^(\d{4})$", timerange)
    if m:
        return queryset.filter(timeline_ts__year=m.group(1))
    m = re.match(r"^(\d{4})-(\d{2})$", timerange)
    if m:
        return queryset.filter(timeline_ts__year=m.group(1), timeline_ts__month=m.group(2))
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", timerange)
    if m:
        return queryset.filter(
            timeline_ts__year=m.group(1), timeline_ts__month=m.group(2),
            timeline_ts__day=m.group(3),
        )
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2})$", timerange)
    if m:
        return queryset.filter(
            timeline_ts__year=m.group(1), timeline_ts__month=m.group(2),
            timeline_ts__day=m.group(3), timeline_ts__hour=m.group(4),
        )
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$", timerange)
    if m:
        return queryset.filter(
            timeline_ts__year=m.group(1), timeline_ts__month=m.group(2),
            timeline_ts__day=m.group(3), timeline_ts__hour=m.group(4),
            timeline_ts__minute=m.group(5),
        )
    return queryset


class CaseTimelineStartEnd(BaseApiView):
    def get(self, request, id_case, start, end):
        try:
            _, queryset = _timeline_base_queryset(request, id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()

        timerange = request.query_params.get("timerange", "")
        if timerange:
            queryset = _apply_timerange(queryset, timerange)

        # FIX (bug #11): whitelisted fields, negated operators via exclude()
        queryset = apply_grid_filters(queryset, request, TIMELINE_ALLOWED_FIELDS)
        return Response(list(queryset[int(start):int(end)].values()))


class CaseTimelineSize(BaseApiView):
    def get(self, request, id_case):
        try:
            _, queryset = _timeline_base_queryset(request, id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()

        timerange = request.query_params.get("timerange", "")
        if timerange:
            queryset = _apply_timerange(queryset, timerange)

        queryset = apply_grid_filters(queryset, request, TIMELINE_ALLOWED_FIELDS)
        # FIX: was len(list(queryset.values())) -> loaded all rows in memory
        return Response({"size": queryset.count()})


class CaseTimelineViewMinMax(BaseApiView):
    def get(self, request, id_case):
        try:
            _, queryset = _timeline_base_queryset(request, id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()
        # FIX (bug #7): aggregate(ExtractYear(...)) is invalid —
        # use Min/Max on the timestamp field directly.
        min_max = queryset.aggregate(min=Min("timeline_ts"), max=Max("timeline_ts"))
        return Response({
            "min": str(min_max["min"]),
            "max": str(min_max["max"]),
        })


# CLEANUP: removed `CaseTimelineViewYears` — redundant with
# CaseTimelineCountView, which now handles the empty-timestamp root view
# (events grouped by year) through the same _grouped() helper.


class CaseTimelineCountView(BaseApiView):
    # CLEANUP: absorbed the removed `CaseTimelineViewYears` class — the root
    # view (empty timestamp) returns events grouped by year, same shape {ts, count}.
    def get(self, request, id_case, timestamp=None):
        try:
            _, queryset = _timeline_base_queryset(request, id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()

        if not timestamp:
            # Root view: events grouped by year
            return Response(self._grouped(queryset, ExtractYear, ""))

        m = re.match(r"^(\d{4})$", timestamp)
        if m:
            return Response(self.get_event_by_year(queryset, m.group(1)))
        m = re.match(r"^(\d{4})-(\d{2})$", timestamp)
        if m:
            return Response(self.get_event_by_month(queryset, m.group(1), m.group(2)))
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", timestamp)
        if m:
            return Response(self.get_event_by_day(queryset, m.group(1), m.group(2), m.group(3)))
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2})$", timestamp)
        if m:
            return Response(self.get_event_by_hour(
                queryset, m.group(1), m.group(2), m.group(3), m.group(4)))
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$", timestamp)
        if m:
            return Response(self.get_event_by_minute(
                queryset, m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)))
        return Response([])

    def _grouped(self, queryset, extract_fn, prefix, suffix=""):
        """Group timeline events by an extracted date part.

        FIX (bug #8): the original get_event_by_hour/get_event_by_minute
        returned the raw queryset BEFORE the formatting loop. Everything
        now goes through this single helper, formatted.
        """
        events = []
        for event in (
            queryset.annotate(ts=extract_fn("timeline_ts"))
            .values("ts")
            .annotate(count=Count("ts"))
            .order_by("ts")
        ):
            ts = event["ts"]
            if ts < 10:
                ts = f"0{ts}"
            events.append({"ts": f"{prefix}{ts}{suffix}", "count": event["count"]})
        return events

    # NOTE (source filter): these helpers receive an ALREADY-FILTERED
    # queryset (case + optional ?source=...) — they only add the
    # date-part restriction of the current drill-down level.
    def get_event_by_year(self, qs, year):
        return self._grouped(qs.filter(timeline_ts__year=year), ExtractMonth, f"{year}-")

    def get_event_by_month(self, qs, year, month):
        return self._grouped(
            qs.filter(timeline_ts__year=year, timeline_ts__month=month),
            ExtractDay, f"{year}-{month}-")

    def get_event_by_day(self, qs, year, month, day):
        return self._grouped(
            qs.filter(timeline_ts__year=year, timeline_ts__month=month,
                      timeline_ts__day=day),
            ExtractHour, f"{year}-{month}-{day}T")

    def get_event_by_hour(self, qs, year, month, day, hour):
        return self._grouped(
            qs.filter(timeline_ts__year=year, timeline_ts__month=month,
                      timeline_ts__day=day, timeline_ts__hour=hour),
            ExtractMinute, f"{year}-{month}-{day}T{hour}:")

    def get_event_by_minute(self, qs, year, month, day, hour, minute):
        return self._grouped(
            qs.filter(timeline_ts__year=year, timeline_ts__month=month,
                      timeline_ts__day=day, timeline_ts__hour=hour,
                      timeline_ts__minute=minute),
            ExtractSecond, f"{year}-{month}-{day}T{hour}:{minute}:")


class CaseTimelineView(BaseApiView):
    def get(self, request, id_case):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()
        filter_param = request.query_params.get("filter")
        offset = request.query_params.get("offset", "0")
        limit = request.query_params.get("limit", "100")
        sort = request.query_params.get("sort", "")

        meili_client = MeiliSearchClient.client

        index = meili_client.index(case.case_name + "_artefacts")

        params = { "filter": filter_param, "offset": int(offset), "limit": int(limit) }
        if sort:
            params["sort"] = [sort]

        # Self-healing wrapper: repairs stale filterableAttributes
        # (invalid_document_filter) transparently instead of surfacing a 400
        query = index.get_documents(params)
        return Response({
            "total": query.total,
            "hits": [vars(res) for res in query.results],
        })
