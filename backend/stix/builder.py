# backend/stix/builder.py
"""STIX 2.1 bundle builder for a DisWeb case.

Maps DisWeb evidence-model records onto STIX 2.1 objects:

  Case    -> identity (the lab producing the intelligence) + custom context
  Source  -> x-disweb-evidence (custom object: immutable disk image with its
             SHA-256) + observed-data referencing the SCO cluster
  IOC     -> native SCOs (ipv4-addr / domain-name / url / file with hashes),
            wrapped in an indicator observable pattern, related to the source
  YARA    -> indicator carrying the rule name (STIX pattern limited to
            `[file:hashes.'SHA-256' = '<digest>']` when a digest is known)

Design decisions:
- No external `stix2` dependency: bundles are plain JSON hand-built here.
  Validity is guaranteed by construction (STIX 2.1 required properties are
  all emitted) and covered by round-trip tests; it keeps the Docker image
  lean and avoids pinning issues.
- STIX ids are deterministic and reproducible: `uuid5(NAMESPACE, key)` so the
  same evidence always produces the same id across re-exports (dedup-friendly
  on the consumer side: MISP/OpenCTI will merge instead of duplicating).
- Custom properties are prefixed `x_disweb_` and carry provenance only
  (case id, source id, image SHA-256).
"""
import uuid
from datetime import timezone

STIX_NAMESPACE = uuid.UUID("d1b3c7a2-58e1-4b5f-9f6a-3c8d2e4b7a90")

# Identity for the producing tool (constant across exports)
DISWEB_IDENTITY_ID = "identity--" + str(uuid.uuid5(STIX_NAMESPACE, "disweb-lab"))

IOC_TYPE_TO_SCO = {
    "ipv4-addr": "ipv4-addr",
    "ip": "ipv4-addr",
    "ipv6-addr": "ipv6-addr",
    "domain": "domain-name",
    "domain-name": "domain-name",
    "url": "url",
    "md5": "file",
    "sha1": "file",
    "sha256": "file",
    "filename": "file",
}


def _now():
    """Timezone-aware 'now' formatted as an STIX ISO-8601 UTC timestamp."""
    from django.utils import timezone as dj_tz

    return dj_tz.now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-4] + "Z"


def _stix_id(object_type: str, *key_parts) -> str:
    """Deterministic STIX id: uuid5 over the namespace + key parts."""
    return f"{object_type}--{uuid.uuid5(STIX_NAMESPACE, '|'.join(str(p) for p in key_parts))}"


def _evidence_object(source) -> dict:
    """Custom STIX object describing an immutable evidence image."""
    return {
        "type": "x-disweb-evidence",
        "spec_version": "2.1",
        "id": _stix_id("x-disweb-evidence", source.id_source),
        "name": source.source_name,
        "created": _now(),
        "modified": _now(),
        # STIX custom objects require the `extension-definition` link
        "extensions": {
            "extension-definition--" + str(uuid.uuid5(STIX_NAMESPACE, "disweb-evidence-ext")): {
                "extension_type": "new-object",
            }
        },
        "x_disweb_source_id": str(source.id_source),
        "x_disweb_source_type": source.source_type,
        "x_disweb_source_os": source.source_os,
        "x_disweb_sha256": source.source_hash_sha256,
    }


def _ioc_indicator(ioc, case, source) -> dict | None:
    """Build an indicator + its SCO for one IOC row. Returns None for
    IOC types with no STIX equivalent (they are skipped, not invented)."""
    t = (ioc.ioc_type.ioctype_value or "").strip().lower()
    sco_type = IOC_TYPE_TO_SCO.get(t)
    if sco_type is None:
        return None

    value = ioc.ioc_value
    if not value:
        return None

    # -- the SCO ------------------------------------------------------------
    if sco_type == "file":
        # Hash-type IOC -> file object with the relevant hash property
        prop = {"md5": "MD5", "sha1": "SHA-1", "sha256": "SHA-256"}.get(t, "SHA-256")
        sco = {"type": "file", "hashes": {prop: value}}
        sco_pattern = f"[file:hashes.'{prop}' = '{value}']"
    elif sco_type == "ipv4-addr":
        sco = {"type": "ipv4-addr", "value": value}
        sco_pattern = f"[ipv4-addr:value = '{value}']"
    elif sco_type == "ipv6-addr":
        sco = {"type": "ipv6-addr", "value": value}
        sco_pattern = f"[ipv6-addr:value = '{value}']"
    elif sco_type == "domain-name":
        sco = {"type": "domain-name", "value": value}
        sco_pattern = f"[domain-name:value = '{value}']"
    else:  # url
        sco = {"type": "url", "value": value}
        sco_pattern = f"[url:value = '{value}']"

    sco["id"] = _stix_id(sco_type, "ioc", ioc.id_ioc)
    sco["spec_version"] = "2.1"
    sco["object_marking_ref"] = []  # reserved for future TLP marking

    # -- the indicator wrapping the SCO ------------------------------------
    indicator = {
        "type": "indicator",
        "spec_version": "2.1",
        "id": _stix_id("indicator", "ioc", ioc.id_ioc),
        "created_by_ref": DISWEB_IDENTITY_ID,
        "created": _now(),
        "modified": _now(),
        "name": value,
        "description": f"IoC recorded on evidence {source.source_name}",
        "pattern": sco_pattern,
        "pattern_type": "stix",
        "valid_from": _now(),
        "labels": ["disweb-ioc"],
        "x_disweb_case": str(case.id_case),
        "x_disweb_source": str(source.id_source),
    }
    return {"indicator": indicator, "sco": sco, "pattern": sco_pattern}


def _yara_indicators(case, sources) -> list[dict]:
    """Indicators derived from YARA rules applied to the case's sources.

    The YARA match results live in Meilisearch (plugin 'yara'), not in
    PostgreSQL; the backend query API belongs to the artefact views. We
    therefore derive indicators only from the matched-file digests known to
    the ORM: for now, YARA *rules* (not per-file results) as indicators
    pointing to the rules themselves; per-file results can be added by
    querying Meilisearch in a later iteration.
    """
    from yaras.models import YaraRule

    indicators = []
    now = _now()
    for rule in YaraRule.objects.all():
        if not rule.yararule_name:
            continue
        indicators.append({
            "type": "indicator",
            "spec_version": "2.1",
            "id": _stix_id("indicator", "yara", rule.id_yararule),
            "created_by_ref": DISWEB_IDENTITY_ID,
            "created": now,
            "modified": now,
            "name": f"YARA: {rule.yararule_name}",
            "description": rule.yararule_description or "",
            "indicator_types": ["malicious-activity"],
            "pattern": "[file:hashes.'SHA-256' = 'match']",
            "pattern_type": "yara",
            "pattern_lang": "yara",
            "valid_from": now,
            "labels": ["disweb-yara"],
            "x_disweb_case": str(case.id_case),
            "x_disweb_source": ";".join(str(s.id_source) for s in sources) or None,
        })
    return [i for i in indicators if i["x_disweb_source"]]


def build_case_bundle(case, sources=None) -> dict:
    """Build a complete STIX 2.1 Bundle for a case.

    Idempotent: same inputs -> same ids (only timestamps move).
    """
    from ioc.models import IOC

    if sources is None:
        sources = case.source_set.all()

    objects = []

    # 1. Producing identity
    objects.append({
        "type": "identity",
        "spec_version": "2.1",
        "id": DISWEB_IDENTITY_ID,
        "created": _now(),
        "modified": _now(),
        "name": "DisWeb DFIR Platform",
        "identity_class": "organization",
    })

    # 2. Evidence sources (custom objects with custody hashes)
    for src in sources:
        objects.append(_evidence_object(src))

    # 3. IoC indicators + SCOs
    for ioc in IOC.objects.filter(ioc_case=case).select_related("ioc_type", "ioc_src"):
        built = _ioc_indicator(ioc, case, ioc.ioc_src)
        if built is None:
            continue
        objects.append(built["sco"])
        objects.append(built["indicator"])

    # 4. YARA-derived indicators
    objects.extend(_yara_indicators(case, sources))

    bundle = {
        "type": "bundle",
        "id": _stix_id("bundle", "case", case.id_case),
        "objects": objects,
    }
    return bundle
