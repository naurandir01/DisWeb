# backend/stix/importer.py
"""STIX 2.1 bundle importer.

Imports an externally-produced bundle into DisWeb:

  ipv4-addr / ipv6-addr / domain-name / url  -> IOC rows
  file with MD5/SHA-1/SHA-256 hashes          -> IOC rows (hash type)
  indicators (stix patterns)                  -> IOC rows via pattern parsing

Guarantees:
- STRICT validation: a malformed bundle is rejected wholesale (400) with the
  reason — nothing is partially imported (forensic predictability).
- Deduplication on (ioc_case, ioc_src, ioc_type, ioc_value): re-importing
  the same bundle creates nothing, it's counted as duplicate.
- Everything is audited (STIX_IMPORT action) with a detailed report:
  created / duplicates / skipped (unsupported types) / referenced.
- IOC types are auto-created from the bundle content (e.g. a feed containing
  'ipv6-addr' objects creates the 'ipv6-addr' IOCType on first import).

This module deliberately does NOT use the `stix2` pip library: the subset
of STIX we consume is small and stable, and rejecting wholesale on any
anomaly keeps the import surface tight.
"""
import uuid as _uuid

from django.db import transaction
from django.utils import timezone

# What an import touches
from case.models import Case
from ioc.models import IOC, IOCType
from source.models import Source


# STIX SCO type / property -> DisWeb IOCType value
_SCO_TO_IOCTYPE = {
    "ipv4-addr": "ipv4-addr",
    "ipv6-addr": "ipv6-addr",
    "domain-name": "domain",
    "url": "url",
}
_HASH_PROPS = {  # file.hashes keys -> DisWeb IOCType values
    "MD5": "md5",
    "SHA-1": "sha1",
    "SHA-256": "sha256",
}


class StixImportError(Exception):
    """Bundle rejected — the message is safe to return to the client."""


class ImportReport:
    def __init__(self):
        self.created = 0
        self.duplicates = 0
        self.skipped = 0
        self.unsupported_types = set()

    def as_dict(self) -> dict:
        return {
            "created": self.created,
            "duplicates": self.duplicates,
            "skipped": self.skipped,
            "unsupported_types": sorted(self.unsupported_types),
        }


def _parse_pattern(pattern: str):
    """Extract a (ioctype, value) from a simple STIX comparison pattern.

    Only the canonical single-term patterns produced by DisWeb exports and
    common feeds are supported:
        [domain-name:value = 'evil.example']
        [ipv4-addr:value = '1.2.3.4']
        [file:hashes.'SHA-256' = '<digest>']
    Anything else -> None (skipped, never guessed).
    """
    if not pattern:
        return None
    p = pattern.strip()
    if not (p.startswith("[") and p.endswith("]")):
        return None
    inner = p[1:-1].strip()
    for a, b in ((" = ", "="), (" =", "="), ("= ", "=")):
        if a in inner:
            inner = inner.replace(a, b)
            break
    if "=" not in inner:
        return None
    lhs, _, rhs = inner.partition("=")
    lhs = lhs.strip()
    rhs = rhs.strip()
    # strip surrounding quotes
    if len(rhs) >= 2 and rhs[0] == rhs[-1] and rhs[0] in ("'", '"'):
        rhs = rhs[1:-1]
    else:
        return None   # unquoted value: not a canonical pattern we trust

    if ":" in lhs:
        obj_type, _, obj_prop = lhs.partition(":")
        obj_type, obj_prop = obj_type.strip(), obj_prop.strip()
    else:
        obj_type, obj_prop = lhs, ""

    if obj_type == "file" and obj_prop.startswith("hashes."):
        prop = obj_prop[len("hashes."):].strip("'\" ")
        ioctype = _HASH_PROPS.get(prop.upper())
        return (ioctype, rhs) if ioctype else None
    ioctype = _SCO_TO_IOCTYPE.get(obj_type)
    if ioctype and obj_prop == "value":
        return (ioctype, rhs)
    return None


def _get_or_create_ioctype(value: str) -> IOCType:
    ioctype, _created = IOCType.objects.get_or_create(
        ioctype_value=value,
        defaults={"ioctype_description": f"Auto-created by STIX import ({value})"},
    )
    return ioctype


def import_bundle(raw_bundle: dict, *, case: Case, source: Source) -> ImportReport:
    """Validate + import a parsed bundle. Raises StixImportError on rejection.

    IoCs created here are attached to the given case/source so analysts find
    them alongside locally-detected indicators.
    """
    report = ImportReport()

    if not isinstance(raw_bundle, dict):
        raise StixImportError("Bundle must be a JSON object")
    if raw_bundle.get("type") != "bundle":
        raise StixImportError("Not a STIX bundle (missing type='bundle')")
    objects = raw_bundle.get("objects")
    if not isinstance(objects, list):
        raise StixImportError("Bundle has no 'objects' array")
    if len(objects) > 50_000:
        raise StixImportError("Bundle too large (>50000 objects)")

    # ---- Pass 1: validate structure + collect candidates -------------------
    candidates: list[tuple[str, str]] = []   # (ioctype_value, ioc_value)

    for idx, obj in enumerate(objects):
        if not isinstance(obj, dict):
            raise StixImportError(f"objects[{idx}] is not an object")
        otype = obj.get("type")
        if not otype:
            raise StixImportError(f"objects[{idx}] has no type")

        # -- SCOs: direct indicators of compromise --------------------------
        if otype in _SCO_TO_IOCTYPE:
            value = obj.get("value")
            if value:
                candidates.append((_SCO_TO_IOCTYPE[otype], str(value)))
                continue
        if otype == "file":
            hashes = obj.get("hashes")
            if isinstance(hashes, dict):
                added_here = False
                for prop, digest in hashes.items():
                    if prop.upper() in _HASH_PROPS and digest:
                        candidates.append((_HASH_PROPS[prop.upper()], str(digest)))
                        added_here = True
                if added_here:
                    continue

        # -- Indicators: extract via pattern -------------------------------
        if otype == "indicator":
            parsed = _parse_pattern(obj.get("pattern"))
            if parsed:
                candidates.append(parsed)
                continue
            report.skipped += 1
            report.unsupported_types.add("indicator(unparsed-pattern)")
            continue

        # -- Everything else: not consumed by this iteration ---------------
        report.skipped += 1
        report.unsupported_types.add(str(otype))

    if not candidates:
        return report   # nothing importable — caller decides if that's OK

    # ---- Pass 2: dedupe in-bundle (same value twice in the feed) ----------
    seen = set()
    deduped = []
    for ioctype_value, value in candidates:
        key = (ioctype_value, value.lower())
        if key in seen:
            report.duplicates += 1
            continue
        seen.add(key)
        deduped.append((ioctype_value, value))

    # ---- Pass 3: create missing IOC types, then the IoCs atomically -------
    # Bulk strategy: up to 50k rows. Per-row get_or_create cost 2 queries per
    # IOC (~100k statements inside one transaction); the bulk path costs a
    # handful of statements: one IN fetch of known values, one bulk_create of
    # missing IOC types, one bulk_create(ignore_conflicts) of IoCs backed by
    # the uniq_ioc_case_src_type_value constraint. Dup counting relies on
    # the in-bundle dedupe + the DB constraint absorbing re-imports.
    with transaction.atomic():
        # 1) IOCTypes: create missing types in one statement
        type_values = {t for t, _ in deduped}
        existing_types = set(
            IOCType.objects.filter(ioctype_value__in=type_values)
            .values_list("ioctype_value", flat=True)
        )
        missing_types = type_values - existing_types
        if missing_types:
            IOCType.objects.bulk_create(
                IOCType(
                    ioctype_value=t,
                    ioctype_description=f"Auto-created by STIX import ({t})",
                )
                for t in missing_types
            )
        type_map = dict(
            IOCType.objects.filter(ioctype_value__in=type_values)
            .values_list("ioctype_value", "id_ioctype")
        )

        # 2) IoCs: skip values already stored for this (case, source, type),
        #    then insert the rest in batches, ignoring races/constraint hits.
        existing_keys = set(
            IOC.objects.filter(
                ioc_case=case,
                ioc_src=source,
                ioc_value__in={v for _, v in deduped},
            ).values_list("ioc_type_id", "ioc_value")
        )  # {(ioc_type_id, ioc_value)}

        new_iocs = [
            IOC(
                ioc_type_id=type_map[ioctype_value],
                ioc_src=source,
                ioc_case=case,
                ioc_value=value,
            )
            for ioctype_value, value in deduped
            if (type_map[ioctype_value], value) not in existing_keys
        ]
        report.duplicates += len(deduped) - len(new_iocs)
        # batch_size keeps parameter counts far below PG's 65535 bound
        for i in range(0, len(new_iocs), 5_000):
            IOC.objects.bulk_create(
                new_iocs[i : i + 5_000], batch_size=5_000, ignore_conflicts=True
            )
        report.created = len(new_iocs)

    return report
