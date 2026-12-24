"""CAPA (Mandiant) static-analysis integration.

Layout (mirrors hayabusa):
    backend/external/capa/capa      standalone capa binary (not in git)
    backend/external/capa/rules/    capa-rules checkout (admin-updatable)

The engine exposes:
    status()        -> dict for the admin panel (binary present, rule count,
                       versions of binary and ruleset)
    install_zip()   -> replace the whole external/capa tree from a release
                       zip (binary + rules)
    run_analysis()  -> invoke the binary on a PE extracted from evidence
"""

import json
import os
import shutil
import subprocess
import tempfile
import zipfile

CAPA_BINARY = "/backend/external/capa/capa"
CAPA_DIR = os.path.realpath("/backend/external/capa")
CAPA_RULES_DIR = os.path.join(CAPA_DIR, "rules")

# capa release zip (binary + rules): allow up to 200 MB (the -web variant
# with rules is ~150 MB). Django caps uploads at 100 MB in settings — the
# rules-only zip fits; the full zip is normally installed at image build.
MAX_ZIP_SIZE = 200 * 1024 * 1024
# Guard against zip bombs.
MAX_UNZIPPED_SIZE = 1024 * 1024 * 1024

# Sanity limits for a single analysis (protect the worker).
MAX_SAMPLE_SIZE = 64 * 1024 * 1024        # refuse PEs larger than 64 MB
SUBPROCESS_TIMEOUT = 20 * 60              # capa can be slow; hard ceiling


def status() -> dict:
    """Admin-panel state: binary presence, rule count, versions."""
    info = {
        "binary_exists": os.path.isfile(CAPA_BINARY) and os.access(CAPA_BINARY, os.X_OK),
        "rules_exists": os.path.isdir(CAPA_RULES_DIR),
        "rule_count": 0,
        "version": None,
        "rules_version": None,
    }
    if info["rules_exists"]:
        info["rule_count"] = sum(
            1
            for root, dirs, files in os.walk(CAPA_RULES_DIR)
            if ".git" not in root
            for name in files
            if name.endswith((".yml", ".yaml"))
        )
        marker = os.path.join(CAPA_DIR, "rules.version")
        if os.path.isfile(marker):
            try:
                with open(marker, "r", encoding="utf-8") as f:
                    info["rules_version"] = f.read().strip() or None
            except OSError:
                pass
    if info["binary_exists"]:
        try:
            out = subprocess.check_output(
                [CAPA_BINARY, "--version"], shell=False, timeout=30,
            ).decode("utf-8", "ignore").strip()
            # First line like "capa 10.0.0" / "capa-v10.0.0"
            for token in out.replace(":", " ").split():
                if token[0:1].isdigit():
                    info["version"] = token
                    break
        except Exception:
            pass
    return info


def install_zip(zip_path: str) -> dict:
    """Replace backend/external/capa with the contents of a release zip.

    Defense (same rules as hayabusa.install_zip):
      - extraction happens in a temp dir FIRST; the live tree is replaced
        atomically-ish only if the whole extraction succeeds
      - absolute paths, '..' segments and symlink members are refused
      - total uncompressed size is capped
    """
    before = status()
    tmp_extract = tempfile.mkdtemp(prefix="capa_install_")
    try:
        total = 0
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.infolist():
                name = member.filename
                if name.startswith("/") or ".." in name.split("/"):
                    raise ValueError(f"unsafe path in archive: {name!r}")
                target = os.path.realpath(os.path.join(tmp_extract, name))
                if not target.startswith(tmp_extract + os.sep):
                    raise ValueError(f"path escapes extraction dir: {name!r}")
                if member.is_symlink() or os.path.islink(target):
                    raise ValueError(f"symlink member refused: {name!r}")
                total += member.file_size
                if total > MAX_UNZIPPED_SIZE:
                    raise ValueError("archive expands beyond the allowed size")
            zf.extractall(tmp_extract)

        # unwrap a single top-level dir (typical release layout)
        entries = os.listdir(tmp_extract)
        src_root = tmp_extract
        if len(entries) == 1 and os.path.isdir(os.path.join(tmp_extract, entries[0])):
            src_root = os.path.join(tmp_extract, entries[0])

        # the binary must be executable
        bin_candidate = os.path.join(src_root, "capa")
        if not os.path.isfile(bin_candidate):
            # look one level deeper (capa-vX/capa)
            for root, _d, files in os.walk(src_root):
                if "capa" in files:
                    bin_candidate = os.path.join(root, "capa")
                    src_root = root
                    break
        if os.path.isfile(bin_candidate):
            os.chmod(bin_candidate, 0o755)
        else:
            raise ValueError("no 'capa' binary found in the archive")

        # swap
        old = CAPA_DIR + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(CAPA_DIR):
            os.rename(CAPA_DIR, old)
        shutil.copytree(src_root, CAPA_DIR, symlinks=False)
        shutil.rmtree(old, ignore_errors=True)
        after = status()
        return {
            "ok": True,
            "mode": "zip",
            "version": after.get("version"),
            "rules_version": after.get("rules_version"),
            "rule_count_before": before.get("rule_count", 0),
            "rule_count_after": after.get("rule_count", 0),
        }
    finally:
        shutil.rmtree(tmp_extract, ignore_errors=True)


def save_rules_version(version: str) -> None:
    with open(os.path.join(CAPA_DIR, "rules.version"), "w", encoding="utf-8") as f:
        f.write(version)


def run_analysis(pe_stream) -> dict:
    """Run capa on an already-opened binary stream.

    `pe_stream` is a file-like object (from DissectEngine.get_file()).
    Returns the parsed capa JSON document. Raises on failure; the caller
    (Celery task) converts that into a FAILED task.
    """
    tmp_dir = tempfile.mkdtemp(prefix="capa_")
    try:
        sample_path = os.path.join(tmp_dir, "sample.bin")
        size = 0
        with open(sample_path, "wb") as f:
            while True:
                chunk = pe_stream.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_SAMPLE_SIZE:
                    raise ValueError(
                        f"sample larger than {MAX_SAMPLE_SIZE // (1024 * 1024)} MB")
                f.write(chunk)
        if size == 0:
            raise ValueError("empty sample")

        out_path = os.path.join(tmp_dir, "capa.json")
        # NOTE: standalone capa v10 has no `-o/--output` flag: it prints the
        # JSON document to stdout even in -q mode. Capture stdout instead.
        cmd = [CAPA_BINARY, "-q", "-j", "--rules", CAPA_RULES_DIR, sample_path]
        proc = subprocess.run(cmd, shell=False, capture_output=True,
                              timeout=SUBPROCESS_TIMEOUT)
        if proc.returncode != 0:
            detail = proc.stderr.decode("utf-8", "ignore")[-2000:]
            raise RuntimeError(f"capa exited with {proc.returncode}: {detail}")
        stdout = proc.stdout.decode("utf-8", "ignore")
        # Defensive: some builds prepend non-JSON chatter; locate the object.
        start = stdout.find("{")
        if start < 0:
            raise RuntimeError("capa produced no JSON output")
        return json.loads(stdout[start:])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
