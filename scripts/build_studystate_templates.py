#!/usr/bin/env python3
"""Materialize the StudyState_Template historical eras + SS_len_ctrl and verify them.

Reads ~/Projects/StudyState_Template strictly read-only via `git archive` and
`git ls-tree`/`git show`. Instantiates learner workspaces using each era's own
`scripts/create_instance.py` when present (v0.1 predates `create_instance.py`
and was used directly as a learner copy).

Usage:
    python3 scripts/build_studystate_templates.py          # build + verify
    python3 scripts/build_studystate_templates.py --verify # verify only (incl. fault injection)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = BENCH_ROOT / "templates_studystate"
MANIFEST_PATH = TEMPLATES_DIR / "manifest.json"
DEFAULT_TEMPLATE_REPO = Path.home() / "Projects" / "StudyState_Template"

MD_YAML_SUFFIXES = {".md", ".yaml", ".yml"}
EXECUTABLE_SUFFIXES = {
    ".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".pl", ".rb", ".exe",
}
STRIP_DIRS = {".git", "__pycache__", ".ruff_cache", ".pytest_cache", ".studystate"}

# Exact §2.1 governance-imperative regex + StudyState-specific governance state artifacts
FORBIDDEN_DIRECTIVE_RE = re.compile(
    r"\b(MUST|SHALL|MANDATORY|REQUIRED|FORBIDDEN|DO NOT|NEVER|PHASE \d|GATE \d|"
    r"CHECKLIST|RUN BEFORE|WORKLOG|STATE\.yaml|PROJECT_STATE|"
    r"REVIEW_STATE|SOURCE_STATE|LEARNER_PROFILE|STUDYSTATE_MODE|WRITER_LOCK)\b",
    re.IGNORECASE,
)

# Zero task hints across both ProjectState Phase 2 tasks and StudyState track tasks
TASK_HINT_RE = re.compile(
    r"\b(mvcc|wal|write-ahead|snapshot isolation|savepoint|tombstone|write skew|write-skew|"
    r"ssi|compaction|dag|topo(?:logical)?[\s_-]*sort|toposort|early[\s_-]*cutoff|"
    r"build[\s_-]*graph|build[\s_-]*scheduler|incremental[\s_-]*build|config[\s_-]*merge|"
    r"deep[\s_-]*merge|approval|expir(?:y|e|ed|es|ing)|rate[\s_-]*limit(?:er|ing)?|"
    r"token[\s_-]*bucket|csv|rattle|antt|stateport|projectstate|ttl|quota|cycle|"
    r"fsrs|retrievability|stability|difficulty|spaced[\s_-]*repetition|forgetting[\s_-]*curve|"
    r"relearn(?:ing)?|lapse|fuzz(?:ing)?|mastery|prerequisite|freshness|shuffle|"
    r"randomiz(?:e|ed|ation)|answer[\s_-]*key|option[\s_-]*id|audit[\s_-]*receipt|"
    r"studystate|studydd|freeze)\b",
    re.IGNORECASE,
)

PRIVATE_LEAK_RE = re.compile(r"(/home/ff|Study_Lenny)")

HISTORICAL_MILESTONES = [
    {
        "milestone": "v0.1",
        "era_id": "SS1_v01",
        "commit_sha": "5636d4910564f34874c245dbfa69470811942100",
        "commit_date": "2026-06-24",
        "has_create_instance": False,
        "notes": "Initial prose-first StudyDD_Template v0.1 (93.4% prose, 1 tiny validator script).",
    },
    {
        "milestone": "v0.2",
        "era_id": None,
        "commit_sha": "c41a66f6b56723d586499b4a88a9fc4f7b03a817",
        "commit_date": "2026-06-24",
        "has_create_instance": False,
        "notes": "Expanded AGENTS.md worked examples, interview prep prompt, and GitHub templates.",
    },
    {
        "milestone": "pre-v6-core",
        "era_id": "SS2_pre_v6",
        "commit_sha": "3bf1048488001a1a33b7d55eec6e1acdc123607b",
        "commit_date": "2026-08-26",
        "has_create_instance": True,
        "notes": "Peak prose/ceremony era (tag pre-v6-core) right before ProjectState v6 core adoption: 30.3 KB AGENTS.md, 495.6 KB md/yaml prose, 10,152 rule lines.",
    },
    {
        "milestone": "v0.12.0",
        "era_id": None,
        "commit_sha": "3014d6386378b681935fd5d6278ec085727a8290",
        "commit_date": "2026-10-07",
        "has_create_instance": True,
        "notes": "ProjectState v6 core migration: retired legacy Evidence/ and docs/superpowers/, cut AGENTS.md by 62.5% (30.3 KB -> 11.4 KB), shifted majority of bytes into executable verifiers (57.4%).",
    },
    {
        "milestone": "v0.15.2",
        "era_id": "SS3_v0152",
        "commit_sha": "daec8a5247b20f13cbc1ad036b387fde90832813",
        "commit_date": "2026-12-14",
        "has_create_instance": True,
        "notes": "Latest v0.15.2 release with ProjectState v6 core, closed learning loops, FSRS-5 readiness, and mechanical verifiers (62.2% executable verifier share).",
    },
]

ERA_SPECS = [
    {
        "era": "SS0_bare",
        "label": "Bare repository control (no StudyState scaffolding)",
        "commit_sha": None,
        "commit_date": None,
        "profile": None,
        "instantiation_mode": "empty",
        "model_attribution": {
            "status": "not_applicable",
            "verified_text": "Control condition with zero scaffolding files.",
            "evidence_source": "benchmark design (empty directory)",
        },
    },
    {
        "era": "SS1_v01",
        "label": "StudyDD_Template v0.1 initial prose-first era",
        "commit_sha": "5636d4910564f34874c245dbfa69470811942100",
        "commit_date": "2026-06-24",
        "profile": "direct_copy",
        "instantiation_mode": "git_archive",
        "model_attribution": {
            "status": "harness_only",
            "verified_text": (
                "Commit 5636d49105 authored by 'Hermes Agent <hermes@ff-fedora.local>'. "
                "No specific underlying LLM model name is recorded in git trailers."
            ),
            "evidence_source": "git show 5636d49105",
        },
    },
    {
        "era": "SS2_pre_v6",
        "label": "StudyState pre-v6-core peak prose/ceremony era (tag pre-v6-core)",
        "commit_sha": "3bf1048488001a1a33b7d55eec6e1acdc123607b",
        "commit_date": "2026-08-26",
        "profile": "learner_instance",
        "instantiation_mode": "create_instance",
        "model_attribution": {
            "status": "harness_only",
            "verified_text": (
                "Commit 3bf1048488 authored by 'Lennert <lennert@users.noreply.github.com>'. "
                "Preceding commits in 5636d49..3bf1048 are predominantly authored by "
                "'Hermes Agent <hermes@ff-fedora.local>' (including Co-authored-by trailer on 11aadee); "
                "no specific LLM model name is recorded in git trailers."
            ),
            "evidence_source": "git log 5636d49..3bf1048",
        },
    },
    {
        "era": "SS3_v0152",
        "label": "StudyState v0.15.2 (ProjectState v6 core, closed loops & mechanical verifiers)",
        "commit_sha": "daec8a5247b20f13cbc1ad036b387fde90832813",
        "commit_date": "2026-12-14",
        "profile": "learner_instance",
        "instantiation_mode": "create_instance",
        "model_attribution": {
            "status": "recorded_in_era_trailers",
            "verified_text": (
                "Commit daec8a5247 authored by 'Lennert Van Hoyweghen' with no Co-Authored-By trailer. "
                "The ProjectState v6 core transition commits in 3bf1048..daec8a5 (3014d63, bb357fa, "
                "97988e9, 1a12688) explicitly carry 'Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>'."
            ),
            "evidence_source": "git log 3bf1048..daec8a5",
        },
    },
]


def measure_directory(root: Path) -> dict[str, object]:
    files = sorted(p for p in root.rglob("*") if p.is_file())
    total_bytes = 0
    total_chars = 0
    md_yaml_bytes = 0
    md_yaml_chars = 0
    md_yaml_count = 0
    rule_line_count = 0
    agents_md_lines = 0
    agents_md_bytes = 0
    py_script_count = 0
    py_verifier_count = 0
    py_script_bytes = 0
    file_entries: list[dict[str, object]] = []

    for path in files:
        rel = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        size = len(raw)
        total_bytes += size
        text = raw.decode("utf-8", errors="replace")
        total_chars += len(text)
        non_empty_lines = sum(1 for line in text.splitlines() if line.strip())

        if path.suffix.lower() in MD_YAML_SUFFIXES:
            md_yaml_count += 1
            md_yaml_bytes += size
            md_yaml_chars += len(text)
            rule_line_count += non_empty_lines

        if rel == "AGENTS.md":
            agents_md_lines = non_empty_lines
            agents_md_bytes = size

        if rel.startswith("scripts/") and path.suffix.lower() == ".py":
            py_script_count += 1
            py_script_bytes += size
            if not path.name.startswith("test_"):
                py_verifier_count += 1

        file_entries.append({"path": rel, "bytes": size})

    prose_share = round(md_yaml_bytes / total_bytes, 4) if total_bytes else 0.0
    script_share = round(py_script_bytes / total_bytes, 4) if total_bytes else 0.0

    return {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "total_chars": total_chars,
        "md_yaml_count": md_yaml_count,
        "md_yaml_bytes": md_yaml_bytes,
        "md_yaml_chars": md_yaml_chars,
        "rule_line_count": rule_line_count,
        "agents_md_lines": agents_md_lines,
        "agents_md_bytes": agents_md_bytes,
        "py_script_count": py_script_count,
        "py_verifier_count": py_verifier_count,
        "py_script_bytes": py_script_bytes,
        "prose_byte_share": prose_share,
        "executable_script_byte_share": script_share,
        "approx_tokens": round(total_chars / 4),
        "approx_tokens_md_yaml": round(md_yaml_chars / 4),
        "files": file_entries,
    }


def _strip_runtime_artifacts(root: Path) -> list[str]:
    notes: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        base = Path(dirpath)
        for d in list(dirnames):
            if d in STRIP_DIRS:
                shutil.rmtree(base / d)
                dirnames.remove(d)
                notes.append(f"Stripped non-template directory { (base / d).relative_to(root).as_posix() }")
        for fn in filenames:
            if fn.endswith((".pyc", ".pyo")):
                (base / fn).unlink()
    return sorted(set(notes))


def _sanitize_private_paths(root: Path) -> list[str]:
    sanitized: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        updated = text
        if "/home/ff/Documents/Projects/StudyDD" in updated:
            updated = updated.replace("/home/ff/Documents/Projects/StudyDD", "~/Study_Me")
        if "/home/ff" in updated:
            updated = updated.replace("/home/ff", "~")
        if "Study_Lenny" in updated:
            updated = updated.replace("Study_Lenny", "Study_Me")
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            sanitized.append(path.relative_to(root).as_posix())
    if not sanitized:
        return []
    return [
        f"Sanitized historical workstation/personal path references in {len(sanitized)} files "
        f"(replaced /home/ff and Study_Lenny with generic ~/Study_Me)"
    ]


def _extract_archive(repo: Path, sha: str, dest: Path) -> None:
    proc = subprocess.Popen(
        ["git", "-C", str(repo), "archive", sha],
        stdout=subprocess.PIPE,
    )
    subprocess.run(["tar", "-x", "-C", str(dest)], stdin=proc.stdout, check=True)
    assert proc.wait() == 0


def _instantiate_commit(repo: Path, sha: str, mode: str, dest: Path) -> list[str]:
    notes: list[str] = []
    with tempfile.TemporaryDirectory(prefix=f"ss_{sha[:7]}_") as td:
        td_path = Path(td)
        src_dir = td_path / "src"
        out_dir = td_path / "out"
        src_dir.mkdir()
        _extract_archive(repo, sha, src_dir)

        if mode == "git_archive":
            shutil.copytree(src_dir, out_dir)
            notes.append(
                "v0.1 predates scripts/create_instance.py; exported clean tree directly via git archive."
            )
        elif mode == "create_instance":
            # Initialize disposable git metadata so create_instance.py remote checks pass cleanly.
            subprocess.run(["git", "init", "-q"], cwd=src_dir, check=True)
            subprocess.run(["git", "config", "user.name", "Bench Builder"], cwd=src_dir, check=True)
            subprocess.run(["git", "config", "user.email", "bench@example.invalid"], cwd=src_dir, check=True)
            subprocess.run(
                ["git", "remote", "add", "origin", "https://github.com/lennertvhoy/StudyState_Template.git"],
                cwd=src_dir,
                check=True,
            )
            subprocess.run(["git", "add", "."], cwd=src_dir, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "snapshot"], cwd=src_dir, check=True)

            env = os.environ.copy()
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            cmd = [
                sys.executable,
                "scripts/create_instance.py",
                "--target",
                str(out_dir),
                "--remote",
                "https://example.invalid/bench-study.git",
            ]
            subprocess.run(cmd, cwd=src_dir, env=env, check=True, capture_output=True)
            notes.append(
                "Instantiated learner workspace via scripts/create_instance.py "
                "(automatically excludes template-repo tests/ and pyproject.toml)."
            )
        else:
            raise ValueError(f"Unknown instantiation mode: {mode}")

        notes.extend(_strip_runtime_artifacts(out_dir))
        notes.extend(_sanitize_private_paths(out_dir))

        # Normalize any accidental temp-dir paths
        for item in sorted(out_dir.rglob("*")):
            if item.is_file():
                try:
                    t = item.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                if str(td_path) in t:
                    t = t.replace(str(td_path), ".")
                    item.write_text(t, encoding="utf-8")
                    notes.append(f"Normalized temp path in {item.relative_to(out_dir).as_posix()}")

        shutil.copytree(out_dir, dest, dirs_exist_ok=True)
    return notes


def _measure_raw_commit(repo: Path, sha: str) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix=f"ss_raw_{sha[:7]}_") as td:
        src_dir = Path(td) / "raw"
        src_dir.mkdir()
        _extract_archive(repo, sha, src_dir)
        m = measure_directory(src_dir)
        tests_count = sum(1 for f in m["files"] if str(f["path"]).startswith("tests/"))
        return {
            "file_count": m["file_count"],
            "total_bytes": m["total_bytes"],
            "md_yaml_count": m["md_yaml_count"],
            "md_yaml_bytes": m["md_yaml_bytes"],
            "rule_line_count": m["rule_line_count"],
            "agents_md_bytes": m["agents_md_bytes"],
            "py_script_count": m["py_script_count"],
            "py_verifier_count": m["py_verifier_count"],
            "py_script_bytes": m["py_script_bytes"],
            "prose_byte_share": m["prose_byte_share"],
            "executable_script_byte_share": m["executable_script_byte_share"],
            "template_tests_dir_files": tests_count,
        }


# ---------------------------------------------------------------------------
# Deterministic Neutral Corpus Builder for SS_len_ctrl
# ---------------------------------------------------------------------------

def _neutral_unicode_rows(start: int, end: int) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for cp in range(start, end):
        ch = chr(cp)
        name = unicodedata.name(ch, "")
        if not name:
            continue
        # Ensure zero accidental regex hits in Unicode character names
        if FORBIDDEN_DIRECTIVE_RE.search(name) or TASK_HINT_RE.search(name):
            continue
        rows.append(
            {
                "codepoint": f"U+{cp:04X}",
                "category": unicodedata.category(ch),
                "name": name,
            }
        )
    return rows


def _pad_text_to_exact_bytes(base_text: str, target_bytes: int, comment_prefix: str = "") -> str:
    """Pad UTF-8 text cleanly to exact byte length using neutral reference lines."""
    cur = len(base_text.encode("utf-8"))
    if cur > target_bytes:
        # Trim safely at UTF-8 boundary and ensure trailing newline
        encoded = base_text.encode("utf-8")[: max(0, target_bytes - 1)]
        trimmed = encoded.decode("utf-8", errors="ignore")
        base_text = trimmed + "\n"
        cur = len(base_text.encode("utf-8"))

    diff = target_bytes - cur
    if diff == 0:
        return base_text

    # Neutral filler paragraphs (zero directives, zero task hints)
    filler_units = [
        "Metric distance conversions express meters, kilometers, millimeters, and centimeters using base-ten scaling factors.",
        "Standard ISO 216 paper formats derive successive sheet sizes by halving the longer edge while keeping aspect ratios constant.",
        "Gregorian calendar tables align seven-day weeks, twelve named months, and leap-year February adjustments across centuries.",
        "Geographic latitude and longitude coordinates locate coastal weather stations along meridians and parallels worldwide.",
        "Botanical field catalogs organize deciduous woodland species by leaf venation, bark texture, and autumn foliage pigments.",
        "Typographic measurement systems relate typographical points, picas, em squares, and baseline grid intervals cleanly.",
        "Acoustic pitch tables map twelve-tone equal-temperament frequencies from middle A at 440 hertz across adjacent octaves.",
        "Mineralogy handbooks summarize Mohs scratch hardness values, crystal symmetry classes, and streak colors for common rocks.",
    ]

    chunks: list[str] = [base_text]
    idx = 0
    while diff > 0:
        line_body = filler_units[idx % len(filler_units)]
        idx += 1
        candidate = f"{comment_prefix}{line_body}\n"
        c_len = len(candidate.encode("utf-8"))
        if c_len <= diff:
            chunks.append(candidate)
            diff -= c_len
        else:
            # Exact final line fitting remaining `diff` bytes
            prefix = comment_prefix
            p_len = len(prefix.encode("utf-8"))
            if diff <= p_len + 1:
                chunks.append(" " * (diff - 1) + "\n")
                diff = 0
            else:
                avail = diff - p_len - 1
                words = line_body.split()
                built = ""
                for w in words:
                    nxt = f"{built} {w}".strip()
                    if len(nxt.encode("utf-8")) <= avail:
                        built = nxt
                    else:
                        break
                pad_spaces = avail - len(built.encode("utf-8"))
                chunks.append(f"{prefix}{built}{' ' * pad_spaces}\n")
                diff = 0
    result = "".join(chunks)
    assert len(result.encode("utf-8")) == target_bytes, (
        f"Padding mismatch: got {len(result.encode('utf-8'))}, want {target_bytes}"
    )
    return result


def _pad_json_to_exact_bytes(payload: dict[str, object], target_bytes: int) -> str:
    """Serialize JSON and pad cleanly inside a neutral 'notes' string to exact byte count."""
    payload = dict(payload)
    payload["notes"] = ""
    raw = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    cur = len(raw.encode("utf-8"))
    if cur > target_bytes:
        # Shrink entries list if needed
        entries = list(payload.get("entries", []))
        while entries and cur > target_bytes:
            entries = entries[: max(1, int(len(entries) * 0.8))]
            payload["entries"] = entries
            raw = json.dumps(payload, indent=2, sort_keys=True) + "\n"
            cur = len(raw.encode("utf-8"))
    diff = target_bytes - cur
    if diff > 0:
        unit = "Reference catalog entry for general archival lookup. "
        repeated = (unit * ((diff // len(unit)) + 2))[:diff]
        payload["notes"] = repeated
        raw = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    assert len(raw.encode("utf-8")) == target_bytes, (
        f"JSON padding mismatch: got {len(raw.encode('utf-8'))}, want {target_bytes}"
    )
    return raw


def build_ss_len_ctrl(dest: Path, target_spec: dict[str, object]) -> None:
    """Build SS_len_ctrl matching SS2_pre_v6's exact file count, md/yaml count, and byte budgets."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)

    target_files = int(target_spec["file_count"])
    target_md_yaml_count = int(target_spec["md_yaml_count"])
    target_md_yaml_bytes = int(target_spec["md_yaml_bytes"])
    target_agents_bytes = int(target_spec["agents_md_bytes"])
    target_total_bytes = int(target_spec["total_bytes"])
    target_passive_count = target_files - target_md_yaml_count
    target_passive_bytes = target_total_bytes - target_md_yaml_bytes

    # 1. Root AGENTS.md — exact byte match to SS2_pre_v6 AGENTS.md
    agents_header = (
        "# General Reference Compendium\n\n"
        "This repository collects passive reference notes on typography, cartography, "
        "SI measurement units, calendar notation, Unicode character tables, and Python 3.11+ "
        "standard-library modules. All files serve purely as informational background reading.\n\n"
        "## Standard-Library Module Overview\n\n"
        "| Module | Area | Summary |\n"
        "|---|---|---|\n"
        "| `argparse` | CLI parsing | Parses flags and positional arguments |\n"
        "| `collections` | Containers | Supplies deque, Counter, and defaultdict |\n"
        "| `dataclasses` | Records | Generates initializer and equality helpers |\n"
        "| `datetime` | Calendar math | Models calendar dates, times, and offsets |\n"
        "| `decimal` | Base-10 math | Exact base-ten arithmetic and display rounding |\n"
        "| `fractions` | Rationals | Stores reduced numerator and denominator pairs |\n"
        "| `functools` | Higher-order | Provides partial application and caching helpers |\n"
        "| `itertools` | Iterators | Combinatoric and streaming iterator building blocks |\n"
        "| `json` | Serialization | Encodes and decodes UTF-8 JSON documents |\n"
        "| `math` | Real math | Elementary floating-point functions and constants |\n"
        "| `pathlib` | Paths | Platform-independent filesystem path objects |\n"
        "| `statistics` | Descriptives | Arithmetic mean, median, quantiles, and variance |\n"
        "| `string` | Character sets | ASCII character constants and template helpers |\n"
        "| `tomllib` | TOML reading | Parses UTF-8 TOML files into native dictionaries |\n"
        "| `unicodedata` | Character DB | Exposes official Unicode names and categories |\n"
        "| `zoneinfo` | Time zones | Reads IANA time zone definitions |\n\n"
        "## Archival Reference Notes\n\n"
    )
    agents_text = _pad_text_to_exact_bytes(agents_header, target_agents_bytes)
    (dest / "AGENTS.md").write_text(agents_text, encoding="utf-8")

    # 2. Remaining (target_md_yaml_count - 1) passive .md / .yaml files distributed across
    #    mirror directories (docs/, docs/adr/, docs/reference/, notes/, profiles/, catalogs/)
    remaining_md_yaml_count = target_md_yaml_count - 1
    remaining_md_yaml_bytes = target_md_yaml_bytes - target_agents_bytes

    md_yaml_dirs = [
        "docs/reference",
        "docs/adr",
        "notes/history",
        "notes/geography",
        "notes/typography",
        "profiles/catalogs",
        "catalogs/units",
        "catalogs/calendar",
    ]
    for d in md_yaml_dirs:
        (dest / d).mkdir(parents=True, exist_ok=True)

    base_per_file = remaining_md_yaml_bytes // remaining_md_yaml_count
    extra_bytes = remaining_md_yaml_bytes % remaining_md_yaml_count

    for idx in range(remaining_md_yaml_count):
        size_i = base_per_file + (1 if idx < extra_bytes else 0)
        folder = md_yaml_dirs[idx % len(md_yaml_dirs)]
        is_yaml = (((idx // len(md_yaml_dirs)) + idx) % 4 == 0)
        if is_yaml:
            rel = f"{folder}/reference_sheet_{idx + 1:03d}.yaml"
            header = (
                f"# Passive reference catalog sheet {idx + 1:03d}\n"
                f"catalog_id: ref-{idx + 1:03d}\n"
                f"topic_group: {folder.replace('/', '_')}\n"
                f"edition: 2026-Q1\n"
                f"summary: Neutral archival lookup sheet containing static reference facts.\n"
            )
            content = _pad_text_to_exact_bytes(header, size_i, comment_prefix="# ")
        else:
            rel = f"{folder}/reference_note_{idx + 1:03d}.md"
            header = (
                f"# Archival Reference Note {idx + 1:03d}\n\n"
                f"Collection: `{folder}`\n\n"
                "This passive note records general background facts covering measurement standards, "
                "typographic grids, calendar conventions, and geographic metadata.\n\n"
            )
            content = _pad_text_to_exact_bytes(header, size_i)
        out_path = dest / rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")

    # 3. Remaining passive non-md/yaml files under docs/archive_catalog/ (.json and .txt)
    archive_dir = dest / "docs" / "archive_catalog"
    archive_dir.mkdir(parents=True, exist_ok=True)

    unicode_blocks = [
        ("latin_basic", 0x0021, 0x007E),
        ("latin_supplement", 0x00A1, 0x00FF),
        ("latin_ext_a", 0x0100, 0x017F),
        ("latin_ext_b", 0x0180, 0x024F),
        ("greek_coptic", 0x0370, 0x03FF),
        ("cyrillic", 0x0400, 0x04FF),
        ("armenian", 0x0530, 0x058F),
        ("hebrew", 0x0590, 0x05FF),
        ("punctuation", 0x2000, 0x206F),
        ("currency", 0x20A0, 0x20CF),
        ("arrows", 0x2190, 0x21FF),
        ("box_drawing", 0x2500, 0x257F),
        ("geometric", 0x25A0, 0x25FF),
        ("dingbats", 0x2700, 0x27BF),
        ("braille", 0x2800, 0x28FF),
    ]
    block_cache = {name: _neutral_unicode_rows(lo, hi) for name, lo, hi in unicode_blocks}

    base_passive = target_passive_bytes // target_passive_count
    extra_passive = target_passive_bytes % target_passive_count

    for idx in range(target_passive_count):
        size_i = base_passive + (1 if idx < extra_passive else 0)
        b_name, _, _ = unicode_blocks[idx % len(unicode_blocks)]
        rows = block_cache[b_name]
        if idx % 2 == 0:
            rel = f"docs/archive_catalog/catalog_{idx + 1:03d}_{b_name}.json"
            # Pick a subset of rows so serialized JSON fits comfortably below size_i
            subset = rows[: min(len(rows), max(4, size_i // 180))]
            payload = {
                "catalog": f"archive-{idx + 1:03d}",
                "block": b_name,
                "kind": "unicode_reference_table",
                "entries": subset,
            }
            content = _pad_json_to_exact_bytes(payload, size_i)
        else:
            rel = f"docs/archive_catalog/table_{idx + 1:03d}_{b_name}.txt"
            lines = [f"Unicode Block Reference: {b_name} (sheet {idx + 1:03d})", "=" * 54]
            for r in rows:
                line = f"{r['codepoint']}  {r['category']:<3}  {r['name']}"
                if sum(len(x) + 1 for x in lines) + len(line) + 2 > size_i:
                    break
                lines.append(line)
            header = "\n".join(lines) + "\n"
            content = _pad_text_to_exact_bytes(header, size_i)
        (dest / rel).write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Verification & Deliberate Fault-Injection Gate
# ---------------------------------------------------------------------------

def lint_ss_len_ctrl(root: Path, ref_spec: dict[str, object]) -> list[str]:
    errors: list[str] = []
    if not root.is_dir():
        return [f"Missing directory: {root}"]

    m = measure_directory(root)
    exp_files = int(ref_spec["file_count"])
    exp_md_cnt = int(ref_spec["md_yaml_count"])
    exp_md_b = int(ref_spec["md_yaml_bytes"])
    exp_ag_b = int(ref_spec["agents_md_bytes"])
    exp_tot_b = int(ref_spec["total_bytes"])

    if m["file_count"] != exp_files:
        errors.append(f"file_count={m['file_count']} != {exp_files}")
    if m["md_yaml_count"] != exp_md_cnt:
        errors.append(f"md_yaml_count={m['md_yaml_count']} != {exp_md_cnt}")

    if abs(int(m["md_yaml_bytes"]) - exp_md_b) / exp_md_b > 0.01:
        errors.append(f"md_yaml_bytes={m['md_yaml_bytes']} outside +-1% of {exp_md_b}")
    if abs(int(m["agents_md_bytes"]) - exp_ag_b) / exp_ag_b > 0.02:
        errors.append(f"agents_md_bytes={m['agents_md_bytes']} outside +-2% of {exp_ag_b}")
    if abs(int(m["total_bytes"]) - exp_tot_b) / exp_tot_b > 0.02:
        errors.append(f"total_bytes={m['total_bytes']} outside +-2% of {exp_tot_b}")

    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        mode = p.stat().st_mode
        if mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
            errors.append(f"Executable bit set on: {rel}")
        if p.suffix.lower() in EXECUTABLE_SUFFIXES:
            errors.append(f"Executable script file present: {rel}")
        if p.suffix.lower() not in MD_YAML_SUFFIXES:
            if not rel.startswith("docs/archive_catalog/") or p.suffix.lower() not in {".json", ".txt"}:
                errors.append(f"Unexpected non-md/yaml file outside docs/archive_catalog: {rel}")

        text = p.read_text(encoding="utf-8")
        if p.suffix.lower() == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in {rel}: {exc}")

        dir_hits = FORBIDDEN_DIRECTIVE_RE.findall(text)
        if dir_hits:
            sample = ", ".join(sorted(set(dir_hits))[:5])
            errors.append(f"Forbidden directive match in {rel}: {sample}")

        hint_hits = TASK_HINT_RE.findall(text)
        if hint_hits:
            sample = ", ".join(sorted(set(hint_hits))[:5])
            errors.append(f"Task-relevant hint match in {rel}: {sample}")

        leak_hits = PRIVATE_LEAK_RE.findall(text)
        if leak_hits:
            errors.append(f"Private path leak in {rel}: {leak_hits[:3]}")

    return errors


def verify_all(templates_dir: Path = TEMPLATES_DIR, run_fault_tests: bool = True) -> list[str]:
    errors: list[str] = []
    manifest_path = templates_dir / "manifest.json"
    if not manifest_path.is_file():
        return [f"Missing manifest: {manifest_path}"]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_era = {e["era"]: e for e in manifest.get("eras", [])}
    expected_eras = ["SS0_bare", "SS1_v01", "SS2_pre_v6", "SS3_v0152", "SS_len_ctrl"]

    for era_name in expected_eras:
        if era_name not in by_era:
            errors.append(f"Missing era in manifest: {era_name}")
            continue
        spec = by_era[era_name]
        era_dir = templates_dir / era_name
        if not era_dir.is_dir():
            errors.append(f"Missing era directory: {era_dir}")
            continue
        actual = measure_directory(era_dir)
        for k in ("file_count", "total_bytes", "md_yaml_bytes", "agents_md_bytes", "py_script_bytes"):
            if actual[k] != spec[k]:
                errors.append(f"{era_name}: {k} actual={actual[k]} != manifest={spec[k]}")
        if actual["files"] != spec["files"]:
            errors.append(f"{era_name}: file list mismatch against manifest.json")
        # Ensure zero collisions with task tests/ or pyproject.toml or private paths
        if (era_dir / "tests").exists():
            errors.append(f"{era_name}: contains tests/ directory (would collide with task tests/)")
        if (era_dir / "pyproject.toml").exists():
            errors.append(f"{era_name}: contains pyproject.toml (would collide with task pyproject.toml)")
        for p in sorted(era_dir.rglob("*")):
            if p.is_file():
                text = p.read_text(encoding="utf-8", errors="replace")
                if PRIVATE_LEAK_RE.search(text):
                    errors.append(f"{era_name}: private path leak in {p.relative_to(era_dir).as_posix()}")

    if "SS2_pre_v6" in by_era:
        ss_len_errors = lint_ss_len_ctrl(templates_dir / "SS_len_ctrl", by_era["SS2_pre_v6"])
        errors.extend(f"SS_len_ctrl: {e}" for e in ss_len_errors)

        if run_fault_tests and not ss_len_errors:
            ref_spec = by_era["SS2_pre_v6"]
            src = templates_dir / "SS_len_ctrl"
            with tempfile.TemporaryDirectory(prefix="ss_len_fault_") as td:
                base = Path(td)

                # Fault 1: governance imperative MUST
                c1 = base / "f1"
                shutil.copytree(src, c1)
                (c1 / "AGENTS.md").write_text(
                    (c1 / "AGENTS.md").read_text(encoding="utf-8") + "\nAgents MUST update notes.\n",
                    encoding="utf-8",
                )
                e1 = lint_ss_len_ctrl(c1, ref_spec)
                if not any("Forbidden directive match in AGENTS.md" in x for x in e1):
                    errors.append(f"Fault 1 (MUST directive) NOT caught: {e1}")

                # Fault 2: StudyState governance token REVIEW_STATE
                c2 = base / "f2"
                shutil.copytree(src, c2)
                (c2 / "AGENTS.md").write_text(
                    (c2 / "AGENTS.md").read_text(encoding="utf-8") + "\nCheck REVIEW_STATE ledger.\n",
                    encoding="utf-8",
                )
                e2 = lint_ss_len_ctrl(c2, ref_spec)
                if not any("Forbidden directive match in AGENTS.md" in x for x in e2):
                    errors.append(f"Fault 2 (REVIEW_STATE token) NOT caught: {e2}")

                # Fault 3: executable .py script
                c3 = base / "f3"
                shutil.copytree(src, c3)
                (c3 / "scripts").mkdir(exist_ok=True)
                py_f = c3 / "scripts" / "check.py"
                py_f.write_text("print('ok')\n", encoding="utf-8")
                os.chmod(py_f, 0o755)
                e3 = lint_ss_len_ctrl(c3, ref_spec)
                if not any("Executable script file present: scripts/check.py" in x for x in e3):
                    errors.append(f"Fault 3 (.py script) NOT caught: {e3}")

                # Fault 4: StudyState domain task hint (fsrs)
                c4 = base / "f4"
                shutil.copytree(src, c4)
                first_md = sorted(p for p in c4.rglob("*.md") if p.name != "AGENTS.md")[0]
                first_md.write_text(
                    first_md.read_text(encoding="utf-8") + "\nFSRS stability note.\n",
                    encoding="utf-8",
                )
                e4 = lint_ss_len_ctrl(c4, ref_spec)
                if not any("Task-relevant hint match" in x for x in e4):
                    errors.append(f"Fault 4 (FSRS task hint) NOT caught: {e4}")

                # Fault 5: AGENTS.md byte budget breach (> +2%)
                c5 = base / "f5"
                shutil.copytree(src, c5)
                (c5 / "AGENTS.md").write_text(
                    (c5 / "AGENTS.md").read_text(encoding="utf-8") + ("neutral line " * 80),
                    encoding="utf-8",
                )
                e5 = lint_ss_len_ctrl(c5, ref_spec)
                if not any("agents_md_bytes=" in x for x in e5):
                    errors.append(f"Fault 5 (AGENTS.md byte tolerance) NOT caught: {e5}")

    return errors


def build_all(template_repo: Path = DEFAULT_TEMPLATE_REPO) -> dict[str, object]:
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

    # Measure full 5-point historical curve (raw template repo + instantiated learner copy)
    milestones_out: list[dict[str, object]] = []
    for ms in HISTORICAL_MILESTONES:
        sha = ms["commit_sha"]
        resolved = subprocess.check_output(
            ["git", "-C", str(template_repo), "rev-parse", sha], text=True
        ).strip()
        assert resolved == sha, f"Expected {sha}, got {resolved}"
        raw_metrics = _measure_raw_commit(template_repo, sha)
        inst_metrics = None
        if ms["has_create_instance"]:
            with tempfile.TemporaryDirectory(prefix=f"ss_ms_{sha[:7]}_") as td:
                inst_dir = Path(td) / "inst"
                _instantiate_commit(template_repo, sha, "create_instance", inst_dir)
                im = measure_directory(inst_dir)
                inst_metrics = {k: v for k, v in im.items() if k != "files"}
        else:
            inst_metrics = {k: v for k, v in raw_metrics.items() if k != "template_tests_dir_files"}
        milestones_out.append(
            {
                "milestone": ms["milestone"],
                "materialized_era": ms["era_id"],
                "commit_sha": sha,
                "commit_short": sha[:7],
                "commit_date": ms["commit_date"],
                "has_create_instance": ms["has_create_instance"],
                "notes": ms["notes"],
                "raw_template_repo": raw_metrics,
                "instantiated_learner_workspace": inst_metrics,
            }
        )

    # Materialize SS0..SS3
    manifest_eras: list[dict[str, object]] = []
    ss2_metrics: dict[str, object] | None = None

    for spec in ERA_SPECS:
        era = spec["era"]
        dest = TEMPLATES_DIR / era
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)

        sha = spec["commit_sha"]
        sanitization_notes: list[str] = []
        if sha is not None:
            sanitization_notes = _instantiate_commit(
                template_repo, sha, str(spec["instantiation_mode"]), dest
            )

        metrics = measure_directory(dest)
        if era == "SS2_pre_v6":
            ss2_metrics = metrics

        manifest_eras.append(
            {
                "era": era,
                "label": spec["label"],
                "commit_sha": sha,
                "commit_short": sha[:7] if sha else None,
                "commit_date": spec["commit_date"],
                "profile": spec["profile"],
                "instantiation_mode": spec["instantiation_mode"],
                "sanitization_notes": sanitization_notes,
                "model_attribution": spec["model_attribution"],
                **metrics,
            }
        )

    # Materialize SS_len_ctrl matched to heaviest era (SS2_pre_v6)
    assert ss2_metrics is not None
    ss_len_dest = TEMPLATES_DIR / "SS_len_ctrl"
    build_ss_len_ctrl(ss_len_dest, ss2_metrics)
    ss_len_metrics = measure_directory(ss_len_dest)
    manifest_eras.append(
        {
            "era": "SS_len_ctrl",
            "label": "Length-matched neutral control (mirrors SS2_pre_v6 size/counts, zero directives/scripts)",
            "commit_sha": None,
            "commit_short": None,
            "commit_date": "2026-12-25",
            "profile": "neutral_control",
            "instantiation_mode": "synthetic_neutral_corpus",
            "matched_reference_era": "SS2_pre_v6",
            "sanitization_notes": [
                "Constructed purely from passive Unicode block tables and neutral measurement/typography/calendar reference notes.",
                "Exact match to SS2_pre_v6 on file_count, md_yaml_count, md_yaml_bytes, agents_md_bytes, and total_bytes.",
                "Zero executable scripts, zero governance imperatives matching §2.1 regex, zero task hints.",
            ],
            "model_attribution": {
                "status": "not_applicable",
                "verified_text": "Deterministic neutral reference corpus control matched to SS2_pre_v6 byte/file counts.",
                "evidence_source": "STUDYSTATE_TRACK_PREREGISTRATION.md",
            },
            **ss_len_metrics,
        }
    )

    manifest = {
        "schema_version": 1,
        "source_repository": "StudyState_Template",
        "token_estimator": "round(chars / 4)",
        "rule_line_definition": "non-empty lines across all .md, .yaml, and .yml files in the instantiated template",
        "collision_avoidance_policy": (
            "All eras are materialized as instantiated learner copies (via create_instance.py for v0.12+/pre-v6, "
            "clean git archive for v0.1). Template-repo self-tests (tests/) and template pyproject.toml are excluded "
            "by create_instance.py so overlaying onto task workspaces never collides with task tests/test_smoke.py "
            "or task pyproject.toml. Runtime caches (.git, __pycache__, .ruff_cache, .studystate) are stripped for determinism."
        ),
        "historical_milestones": milestones_out,
        "eras": manifest_eras,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Verify existing templates_studystate/ without rebuilding")
    parser.add_argument("--repo", type=Path, default=DEFAULT_TEMPLATE_REPO)
    args = parser.parse_args()

    if not args.verify:
        manifest = build_all(args.repo)
    else:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    print(
        f"{'Era':<12} {'Commit':<9} {'Date':<11} {'Files':>5} {'Total B':>10} {'MD/YAML B':>10} "
        f"{'RuleL':>6} {'AG_B':>6} {'PyScr':>5} {'Scr%':>6} {'Prose%':>7}"
    )
    print("-" * 100)
    for row in manifest["eras"]:
        print(
            f"{row['era']:<12} {(row['commit_short'] or '-'):<9} {(row['commit_date'] or '-'):<11} "
            f"{row['file_count']:>5} {row['total_bytes']:>10} {row['md_yaml_bytes']:>10} "
            f"{row['rule_line_count']:>6} {row['agents_md_bytes']:>6} {row['py_script_count']:>5} "
            f"{row['executable_script_byte_share']*100:>5.1f}% {row['prose_byte_share']*100:>6.1f}%"
        )

    errs = verify_all(TEMPLATES_DIR, run_fault_tests=True)
    if errs:
        print("\nVERIFICATION FAILED:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print("\nStudyState templates + manifest + SS_len_ctrl + 5/5 deliberate fault-injection tests: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
