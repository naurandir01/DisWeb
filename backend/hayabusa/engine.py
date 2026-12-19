"""Hayabusa rules directory layout and validation helpers."""

import os
import re
import shutil
import subprocess
import tempfile
import zipfile

HAYABUSA_BINARY = "/backend/external/hayabusa/hayabusa"
HAYABUSA_DIR = os.path.realpath("/backend/external/hayabusa")
HAYABUSA_RULES_DIR = os.path.join(HAYABUSA_DIR, "rules")

# A rule file is a Hayabusa YAML rule. Non-rule files (config, logs) are
# ignored in the counts below.
RULE_EXTENSIONS = (".yml", ".yaml")

# Guard against path traversal / weird names from a rule file.
RULE_NAME_RE = re.compile(r"^[a-zA-Z0-9_.\-]{1,200}$")

# The Hayabusa release zip (~15 MB, or the -full variant with the rules) is
# uploaded through a Django multipart request: allow up to 100 MB.
MAX_ZIP_SIZE = 100 * 1024 * 1024
# Guard against zip bombs: refuse archives that would expand too far.
MAX_UNZIPPED_SIZE = 512 * 1024 * 1024


def validate_rule_name(name: str) -> str:
    """Return `name` if it is safe, or None."""
    if not name or not RULE_NAME_RE.fullmatch(name):
        return None
    if ".." in name or name.startswith("."):
        return None
    return name


def _looks_like_hayabusa_rule(path: str) -> bool:
    """A Hayabusa rule is a YAML file with a `rule:` mapping or `title:`.

    Official hayabusa-rules files are Sigma-style YAML: top-level `title:`,
    `id:`, `detection:` (the `rule:`/`title:` wrapper appears only in the
    older format). Some files in the directory are config/support files
    (geoip mapping, profiles...) with neither key: those are not counted as
    detection rules. Only the first 4 KB are read, so the check is cheap on
    the ~5k rule repo.
    """
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(4096)
    except OSError:
        return False
    for line in head.splitlines():
        line = line.strip()
        if line.startswith("rule:") or line.startswith("title:"):
            return True
    return False


def inspect_rules_dir(rules_dir: str = HAYABUSA_RULES_DIR) -> dict:
    """Return `exists`, `rule_count`, `file_count` and `rule_files` for a dir."""
    if not os.path.isdir(rules_dir):
        return {
            "exists": False,
            "rule_count": 0,
            "file_count": 0,
            "rule_files": [],
        }

    file_count = 0
    rule_count = 0
    rule_files = []
    for root, _dirs, files in os.walk(rules_dir):
        # The rules repo has its own .git: never count metadata as rules.
        _dirs[:] = [d for d in _dirs if d != ".git"]
        for name in files:
            file_count += 1
            if not name.lower().endswith(RULE_EXTENSIONS):
                continue
            path = os.path.join(root, name)
            if _looks_like_hayabusa_rule(path):
                rule_count += 1
                rel = os.path.relpath(path, rules_dir)
                rule_files.append(rel)

    rule_files.sort()
    return {
        "exists": True,
        "rule_count": rule_count,
        "file_count": file_count,
        "rule_files": rule_files[:50],
    }


def _git_head(rules_dir: str) -> str:
    """Short HEAD sha of the rules repo, or '' if it is not a git checkout."""
    try:
        out = subprocess.run(
            ["git", "-C", rules_dir, "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def hayabusa_version() -> str:
    """Return the Hayabusa version banner, or an empty string."""
    try:
        out = subprocess.run(
            [HAYABUSA_BINARY, "help"],
            capture_output=True, text=True, timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    for line in out.splitlines():
        if line.strip():
            return line.strip()
    return ""


def status(rules_dir: str = HAYABUSA_RULES_DIR) -> dict:
    """Everything the admin panel needs for the 'check' view."""
    info = inspect_rules_dir(rules_dir)
    return {
        **info,
        "git_head": _git_head(rules_dir),
        "version": hayabusa_version(),
        "rules_dir": rules_dir,
    }


def update_rules(rules_dir: str = HAYABUSA_RULES_DIR) -> dict:
    """Run `hayabusa update-rules` in a blocking fashion.

    Returns `{ok, returncode, stdout, stderr, rule_count_before,
    rule_count_after}`. Never raises: the view turns a non-zero returncode
    into a 502 with the git output so the admin can see why it failed.
    """
    before = inspect_rules_dir(rules_dir)["rule_count"]
    try:
        proc = subprocess.run(
            [HAYABUSA_BINARY, "update-rules", "-r", rules_dir],
            capture_output=True, text=True, timeout=60 * 30,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": "update-rules timed out",
                "rule_count_before": before, "rule_count_after": before}
    except OSError as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc),
                "rule_count_before": before, "rule_count_after": before}
    after = inspect_rules_dir(rules_dir)["rule_count"]
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "")[-2000:],
        "stderr": (proc.stderr or "")[-2000:],
        "rule_count_before": before,
        "rule_count_after": after,
    }


def _zip_member_safe(info: zipfile.ZipInfo) -> bool:
    """Reject absolute paths, `..` traversal and symlinks in a zip member."""
    name = info.filename
    if name.startswith(("/", "\\")) or ":" in name:
        return False
    parts = name.replace("\\", "/").split("/")
    if any(p == ".." for p in parts):
        return False
    # Unix file mode is stored in the high 16 bits; reject symlinks (S_IFLNK).
    mode = info.external_attr >> 16
    if (mode & 0o170000) == 0o120000:
        return False
    return True


def _find_root(extract_dir: str) -> str:
    """Return the real hayabusa root inside the extracted zip.

    The official release archive usually has a top-level `hayabusa-<ver>/`
    folder; the admin may also zip the contents directly. A root is the
    directory holding `hayabusa(.exe)` or a `rules/` directory.
    """
    entries = [os.path.join(extract_dir, e) for e in os.listdir(extract_dir)]
    entries = [e for e in entries if not os.path.basename(e).startswith("__MACOSX")]
    candidates = [e for e in entries if os.path.isdir(e)]
    # Unwrap a single top-level directory (the usual release layout).
    while len(candidates) == 1 and len(entries) == 1:
        root = candidates[0]
        if (os.path.isfile(os.path.join(root, "hayabusa"))
                or os.path.isdir(os.path.join(root, "rules"))):
            return root
        sub = [os.path.join(root, e) for e in os.listdir(root)
               if not e.startswith("__MACOSX")]
        sub_dirs = [e for e in sub if os.path.isdir(e)]
        if len(sub) == 1 and sub_dirs:
            candidates = sub_dirs
            entries = sub
            continue
        break
    if os.path.isfile(os.path.join(extract_dir, "hayabusa")) \
            or os.path.isdir(os.path.join(extract_dir, "rules")):
        return extract_dir
    # Fallback: first directory containing `hayabusa` or `rules`.
    for e in entries:
        if os.path.isdir(e) and (
                os.path.isfile(os.path.join(e, "hayabusa"))
                or os.path.isdir(os.path.join(e, "rules"))):
            return e
    return extract_dir


def _replace_dir_contents(src: str, dst: str) -> None:
    """Replace the *contents* of `dst` with `src`, preserving `dst` itself.

    `dst` is a mount point / a directory already in place; replacing the
    directory node with rename() would fail across filesystems, so the
    children are swapped one by one.
    """
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(dst):
        path = os.path.join(dst, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.unlink(path)
    for name in os.listdir(src):
        s = os.path.join(src, name)
        d = os.path.join(dst, name)
        if os.path.isdir(s) and not os.path.islink(s):
            shutil.copytree(s, d, symlinks=True)
        else:
            shutil.copy2(s, d)


def install_zip(zip_path: str, target_dir: str = HAYABUSA_DIR) -> dict:
    """Replace `target_dir` contents with the hayabusa tree from `zip_path`.

    The zip is validated and extracted to a private temp dir first; the live
    directory is only touched once the whole archive is known good, so a
    corrupt upload never wipes a working Hayabusa install.

    Returns `{ok, error, rule_count_before, rule_count_after, files}`.
    """
    before_info = inspect_rules_dir(os.path.join(target_dir, "rules"))
    before = before_info["rule_count"]
    target_real = os.path.realpath(target_dir)

    if not zipfile.is_zipfile(zip_path):
        return {"ok": False, "error": "Not a valid zip archive",
                "rule_count_before": before, "rule_count_after": before, "files": 0}

    tmp_dir = tempfile.mkdtemp(prefix="hayabusa_zip_")
    try:
        try:
            with zipfile.ZipFile(zip_path) as zf:
                members = zf.infolist()
                if not members:
                    return {"ok": False, "error": "Zip archive is empty",
                            "rule_count_before": before, "rule_count_after": before, "files": 0}
                if sum(m.file_size for m in members) > MAX_UNZIPPED_SIZE:
                    return {"ok": False, "error": "Zip archive expands too large",
                            "rule_count_before": before, "rule_count_after": before, "files": 0}
                for m in members:
                    if not _zip_member_safe(m):
                        return {"ok": False,
                                "error": f"Unsafe path in zip archive: {m.filename}",
                                "rule_count_before": before, "rule_count_after": before,
                                "files": 0}
                zf.extractall(tmp_dir)
        except (zipfile.BadZipFile, OSError) as exc:
            return {"ok": False, "error": f"Invalid zip archive: {exc}",
                    "rule_count_before": before, "rule_count_after": before, "files": 0}

        root = _find_root(tmp_dir)
        if not (os.path.isfile(os.path.join(root, "hayabusa"))
                or os.path.isdir(os.path.join(root, "rules"))):
            return {"ok": False,
                    "error": "The archive does not look like a Hayabusa release "
                             "(no hayabusa binary or rules/ directory found)",
                    "rule_count_before": before, "rule_count_after": before, "files": 0}

        # The binary must stay executable after the swap.
        bini = os.path.join(root, "hayabusa")
        if os.path.isfile(bini):
            os.chmod(bini, 0o755)

        if os.path.realpath(root) == target_real:
            return {"ok": False, "error": "Refusing to install into the upload dir",
                    "rule_count_before": before, "rule_count_after": before, "files": 0}

        files = sum(len(f) for _r, _d, f in os.walk(root))
        _replace_dir_contents(root, target_dir)
        after = inspect_rules_dir(os.path.join(target_dir, "rules"))["rule_count"]
        return {"ok": True, "error": "", "rule_count_before": before,
                "rule_count_after": after, "files": files}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
