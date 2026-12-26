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
from back.meilisearch_engine import MeiliSearchClient, query_documents, get_index, index_uid
from back.meili_bulk import BASE_SORTABLE_ATTRIBUTES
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
        case_name = (request.POST.get("case_name") or "").strip()
        # SECURITY: case_name is joined into filesystem paths
        # (CASE_DIRECTORY/<case_name> in CaseSourceNotLink) and into Meili
        # index names ("<case_name>_artefacts"). Reject separators, traversal
        # and control characters outright instead of escaping later.
        if (
            not case_name
            or "/" in case_name
            or "\\" in case_name
            or ".." in case_name
            or any(c in case_name for c in "\x00\r\n\t")
        ):
            return self.bad_request(
                "Invalid case name: separators, '..' and control characters "
                "are not allowed"
            )
        case = Case(
            case_name=case_name,
            case_description=(request.POST.get("case_description") or "").strip() or None,
        )
        case.save()
        audit_from_request(
            AuditLog.Action.CASE_CREATE, request,
            target=str(case.id_case),
            detail={"name": case.case_name},
        )
        meili_client = MeiliSearchClient.client
        # ARCH (single source of truth): index name built ONLY by index_uid
        uid = index_uid(case)
        meili_client.create_index(uid, {"primaryKey": "id"})
        artefacts_index = meili_client.index(uid)
        artefacts_index.update_settings({
            # FIX (sortable "*"): Meilisearch does not support "*" in
            # sortableAttributes — use the explicit base list; the indexing
            # tasks grow it with each plugin's fields (update_sortable_attributes).
            "sortableAttributes": BASE_SORTABLE_ATTRIBUTES,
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
        # PERF: three sequential COUNT queries collapsed into one aggregate
        # round-trip (this view runs before every destructive action).
        # DISTINCT counts because Source JOINS fan out child rows.
        counts = (
            Source.objects.filter(source_case=case)
            .aggregate(
                sources=Count("id_source"),
                timelines=Count("timeline", distinct=True),
                artefacts=Count("artefact", distinct=True),
            )
        )
        blockers["sources"] = counts["sources"]
        blockers["timeline events"] = counts["timelines"]
        blockers["artefacts"] = counts["artefacts"]
        blockers["iocs"] = IOC.objects.filter(ioc_case=case).count()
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
        index_uid_ = index_uid(case)
        try:
            case.delete()
            # Only now is the evidence irreversibly gone — remove the
            # search index. Best-effort BUT verified and logged: a silent
            # failure leaves an orphan index full of deleted evidence.
            try:
                meili_client.delete_index(index_uid_)
            except Exception:
                import logging
                logging.getLogger(__name__).exception(
                    "Meilisearch: failed to delete index '%s' after case "
                    "deletion (orphan index remains)", index_uid_,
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
        artefacts_index = get_index(case)
        stats = artefacts_index.get_stats()
        try:
            settings = artefacts_index.get_settings()
        except Exception:
            settings = {}
        return Response({
            "index_uid": index_uid(case),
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
        # DEFENSE IN DEPTH: even with names sanitized at creation, resolve and
        # confine — a case_name imported/edited by another path must never be
        # able to escape CASE_DIRECTORY via ../ or symlinks.
        real_case_path = os.path.realpath(case_path)
        if not real_case_path.startswith(os.path.realpath(CASE_DIRECTORY) + os.sep):
            return self.bad_request("Case directory is outside the evidence volume")
        case_path = real_case_path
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

def _timerange_bounds(timerange):
    """Convert a YYYY / YYYY-MM / YYYY-MM-DD[T HH[: MM]] filter into
    [start, end) aware-UTC bounds on timeline_ts.

    PERF: the former per-component lookups (timeline_ts__year=__month=__day=…)
    compile to EXTRACT(...) predicates that PostgreSQL cannot match against
    the timeline_ts index; a half-open range uses it directly. Returns None
    when the string is not a recognised timerange (caller keeps the queryset
    unfiltered, same behaviour as before).

    TZ: bounds are produced as AWARE UTC datetimes so they stay correct even
    if TIME_ZONE stops being UTC — the buckets built with DB-side Extract()
    also operate on stored (UTC) timestamps.
    """
    from datetime import datetime as dt, timedelta, timezone as tz

    def fmt(start, delta):
        e = start + delta
        return (start.replace(tzinfo=tz.utc).isoformat(),
                e.replace(tzinfo=tz.utc).isoformat())
    m = re.match(r"^(\d{4})$", timerange)
    if m:
        y = int(m.group(1))
        try:
            start = dt(y, 1, 1)
            end = dt(y + 1, 1, 1)
        except ValueError:
            return None
        return (start.replace(tzinfo=tz.utc).isoformat(),
                end.replace(tzinfo=tz.utc).isoformat())
    m = re.match(r"^(\d{4})-(\d{2})$", timerange)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if not 1 <= mo <= 12:
            return None
        ny, nmo = (y + 1, 1) if mo == 12 else (y, mo + 1)
        try:
            start = dt(y, mo, 1)
        except ValueError:
            return None
        return fmt(start, dt(ny, nmo, 1) - start)
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", timerange)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            start = dt(y, mo, d)
        except ValueError:
            return None
        return fmt(start, timedelta(days=1))
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2})$", timerange)
    if m:
        y, mo, d, h = map(int, m.groups())
        if h > 23:
            return None
        try:
            start = dt(y, mo, d, h)
        except ValueError:
            return None
        return fmt(start, timedelta(hours=1))
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$", timerange)
    if m:
        y, mo, d, h, mi = map(int, m.groups())
        try:
            start = dt(y, mo, d, h, mi)
        except ValueError:
            return None
        return fmt(start, timedelta(minutes=1))
    return None


def _next_day(y, mo, d):
    import datetime as _dt
    nd = _dt.date(y, mo, d) + _dt.timedelta(days=1)
    return nd.year, nd.month, nd.day


def _apply_timerange(queryset, timerange):
    """Filter by a YYYY/YYYY-MM/YYYY-MM-DD[T HH[:MM]] window on timeline_ts.

    PERF: implemented as a half-open ts range (>= start AND < end) so the
    timeline_ts index is actually used — the per-component lookups compiled
    to EXTRACT(...) predicates that PostgreSQL could not match to any index.
    Same accepted grammar as before; unrecognised input leaves the queryset
    untouched (previous behaviour).
    """
    bounds = _timerange_bounds(timerange)
    if bounds is None:
        return queryset
    lo, hi = bounds
    return queryset.filter(timeline_ts__gte=lo, timeline_ts__lt=hi)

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
    # queryset (case + optional ?source=...) — they only add the date-part
    # restriction of the current drill-down level, expressed as a HALF-OPEN
    # RANGE on timeline_ts (index-friendly; the former __year/__month/…
    # lookups compiled to EXTRACT predicates PostgreSQL could not index).
    def get_event_by_year(self, qs, year):
        lo, hi = _timerange_bounds(year)
        return self._grouped(qs.filter(timeline_ts__gte=lo, timeline_ts__lt=hi),
                             ExtractMonth, f"{year}-")

    def get_event_by_month(self, qs, year, month):
        lo, hi = _timerange_bounds(f"{year}-{month}")
        return self._grouped(qs.filter(timeline_ts__gte=lo, timeline_ts__lt=hi),
                             ExtractDay, f"{year}-{month}-")

    def get_event_by_day(self, qs, year, month, day):
        lo, hi = _timerange_bounds(f"{year}-{month}-{day}")
        return self._grouped(qs.filter(timeline_ts__gte=lo, timeline_ts__lt=hi),
                             ExtractHour, f"{year}-{month}-{day}T")

    def get_event_by_hour(self, qs, year, month, day, hour):
        lo, hi = _timerange_bounds(f"{year}-{month}-{day}T{hour}")
        return self._grouped(qs.filter(timeline_ts__gte=lo, timeline_ts__lt=hi),
                             ExtractMinute, f"{year}-{month}-{day}T{hour}:")

    def get_event_by_minute(self, qs, year, month, day, hour, minute):
        lo, hi = _timerange_bounds(f"{year}-{month}-{day}T{hour}:{minute}")
        return self._grouped(qs.filter(timeline_ts__gte=lo, timeline_ts__lt=hi),
                             ExtractSecond, f"{year}-{month}-{day}T{hour}:{minute}:")


class CaseTimelineView(BaseApiView):
    def get(self, request, id_case):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()
        filter_param = request.query_params.get("filter")
        try:
            offset = max(0, int(request.query_params.get("offset", "0")))
            limit = min(max(1, int(request.query_params.get("limit", "100"))), 1000)
        except ValueError:
            return self.bad_request("offset/limit must be integers")
        sort = request.query_params.get("sort", "")

        params = { "filter": filter_param, "offset": offset, "limit": limit }
        if sort:
            params["sort"] = [sort]

        # Self-healing wrapper (query_documents, the codebase standard):
        # repairs stale filterableAttributes (invalid_document_filter)
        # transparently instead of surfacing a 400. The former direct
        # index.get_documents() skipped that repair.
        query = query_documents(case, params)
        return Response({
            "total": query.total,
            "hits": [vars(res) for res in query.results],
        })


# Feature (timeline aggregation): the drill-down chart used to be fed by the
# SQL Timeline table, which nothing populated (the dead source_timeline
# path), so it permanently showed "No timeline data". The events themselves
# live in Meilisearch (<case>_artefacts, documents carrying a `ts` field),
# so the aggregation runs THERE — same response contract ({ts, count}),
# same drill-down prefixes ('2024', '2024-03', '2024-03-15', ...T09,
# ...T09:05), but over the real indexed events (A/B/C/M filesystem stamps,
# regf, and every artefact emitting a normalized ts).
def _meili_ts_agg(case, filter_parts):
    """Aggregate Meilisearch docs carrying `ts` into {ts: prefix-ish buckets}.

    Meilisearch cannot GROUP BY a date part, so we approximate the drill-down
    with facet-like range filters: for each candidate bucket of the requested
    granularity, issue a count query restricted to [bucket_start, next_bucket).
    Buckets are derived from the min/max ts in the filtered set.
    Returns [{ts, count}] sorted by ts, same shape as the SQL Timeline view.
    """
    index = get_index(case)
    flt = " AND ".join(f"({p})" for p in filter_parts if p)

    from datetime import datetime, timedelta

    # 1. Bounds of the data (ts is an RFC3339/ISO string; comparison filters
    #    are enabled by the canonical settings).
    lo = index.search("", {"filter": flt, "limit": 1, "sort": ["ts:asc"],
                           "attributesToRetrieve": ["ts"]})
    hi = index.search("", {"filter": flt, "limit": 1, "sort": ["ts:desc"],
                           "attributesToRetrieve": ["ts"]})
    lo_hits = lo.get("hits") if isinstance(lo, dict) else getattr(lo, "hits", [])
    hi_hits = hi.get("hits") if isinstance(hi, dict) else getattr(hi, "hits", [])
    if not lo_hits or not hi_hits:
        return []
    lo_ts = (lo_hits[0] or {}).get("ts", "")
    hi_ts = (hi_hits[0] or {}).get("ts", "")

    def parse(ts):
        ts = str(ts).replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(ts)
        except ValueError:
            try:
                return datetime.fromisoformat(ts.split(".")[0])
            except ValueError:
                return None

    lo_dt, hi_dt = parse(lo_ts), parse(hi_ts)
    # Skip garbage bounds (ts=0, unparsable): if the min bound is not a real
    # date (indexed legacy docs carry ts:0), re-query for the first PARSABLE
    # timestamp instead of returning nothing.
    if lo_dt is None:
        page = index.search("", {"filter": flt, "limit": 100,
                                 "sort": ["ts:asc"], "attributesToRetrieve": ["ts"]})
        hits = page.get("hits") if isinstance(page, dict) else getattr(page, "hits", [])
        for h in hits:
            lo_dt = parse((h or {}).get("ts", ""))
            if lo_dt is not None:
                break
    if lo_dt is None or hi_dt is None:
        return []

    # 2. Granularity: pick the bucket unit so the chart stays readable.
    span = (hi_dt - lo_dt).total_seconds()
    if span <= 0:
        # All events share the same instant — single bucket, second precision.
        return [{"ts": lo_dt.strftime("%Y-%m-%dT%H:%M:%S"), "count": None}]
    if span < 60 * 60 * 24:            # < 1 day -> hourly buckets
        step, fmt = timedelta(hours=1), "%Y-%m-%dT%H"
    elif span < 60 * 60 * 24 * 62:     # < ~2 months -> daily buckets
        step, fmt = timedelta(days=1), "%Y-%m-%d"
    elif span < 60 * 60 * 24 * 365 * 3:  # < ~3 years -> monthly buckets
        step, fmt = "month", "%Y-%m"
    else:                               # otherwise -> yearly buckets
        step, fmt = "year", "%Y"

    def next_bucket(cur, step):
        if step == "month":
            if cur.month == 12:
                return cur.replace(year=cur.year + 1, month=1)
            return cur.replace(month=cur.month + 1)
        if step == "year":
            return cur.replace(year=cur.year + 1)
        return cur + step

    def start_of_bucket(dt, step):
        if step == "month":
            return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if step == "year":
            return dt.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        if step == timedelta(days=1):
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        if step == timedelta(hours=1):
            return dt.replace(minute=0, second=0, microsecond=0)
        return dt.replace(second=0, microsecond=0)

    # 3. Count per bucket. Guard the bucket count (charts don't render
    #    thousands of bars): if the chosen unit produces too many buckets,
    #    coarsen it.
    MAX_BUCKETS = 120
    while True:
        buckets = []
        cur = start_of_bucket(lo_dt, step)
        while cur <= hi_dt and len(buckets) < MAX_BUCKETS * 4:
            buckets.append(cur)
            cur = next_bucket(cur, step)
        if len(buckets) <= MAX_BUCKETS or step == "year":
            break
        step = {timedelta(hours=1): timedelta(days=1),
                timedelta(days=1): "month",
                "month": "year"}[step]

    events = []
    for b in buckets:
        b_end = next_bucket(b, step)
        bucket_filter = f'{flt} AND ts >= "{b.isoformat()}" AND ts < "{b_end.isoformat()}"' if flt \
            else f'ts >= "{b.isoformat()}" AND ts < "{b_end.isoformat()}"'
        res = index.search("", {"filter": bucket_filter, "limit": 0})
        count = res.get("estimatedTotalHits", 0) if isinstance(res, dict) else getattr(res, "estimatedTotalHits", 0)
        if count:
            events.append({"ts": b.strftime(fmt), "count": count})
    return events


class CaseTimelineAggView(BaseApiView):
    """New drill-down chart endpoint backed by Meilisearch aggregation.

    GET /cases/<id>/timeline/timestampagg/[<period>]
    Optional ?source=<uuid> restricts to one evidence source.
    Responds [{ts, count}] — same contract the chart already consumes.
    """
    def get(self, request, id_case, timestamp=None):
        try:
            case = Case.objects.get(id_case=id_case)
        except (Case.DoesNotExist, ValueError):
            return self.not_found()

        filter_parts = [f"case = '{case.id_case}'", "ts EXISTS"]
        source = request.query_params.get("source", "")
        if source:
            # Whitelist-check the uuid to keep the filter expression safe
            try:
                import uuid as uuid_mod
                uuid_mod.UUID(source)
            except ValueError:
                return self.bad_request("invalid source filter")
            filter_parts.append(f"source = '{source}'")

        period = timestamp or ""
        # Drill-down prefix: restrict to buckets sharing this prefix
        m = re.match(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?(?:T(\d{2}))?(?::(\d{2}))?$", period)
        if m:
            y, mo, d, h, mi = m.groups()
            lo = f"{y}-{mo or '01'}-{d or '01'}T{h or '00'}:{mi or '00'}:00"
            # end = inclusive next unit (year/month/day/hour/minute)
            if mi:
                import datetime as dt_mod
                b = dt_mod.datetime.fromisoformat(lo.replace("Z", "+00:00"))
                b_end = b + dt_mod.timedelta(minutes=1)
            elif h:
                b_end = lo[:13] + "T%02d:00:00" % (int(h) + 1)
            elif d:
                import datetime as dt_mod
                b = dt_mod.datetime(int(y), int(mo), int(d))
                b_end = b + dt_mod.timedelta(days=1)
            elif mo:
                b_end = f"{y}-{int(mo) + 1:02d}-01T00:00:00" if int(mo) < 12 else f"{int(y) + 1}-01-01T00:00:00"
            else:
                b_end = f"{int(y) + 1}-01-01T00:00:00"
            filter_parts.append(f'ts >= "{lo}"')
            filter_parts.append(f'ts < "{b_end}"')

        return Response(_meili_ts_agg(case, filter_parts))
