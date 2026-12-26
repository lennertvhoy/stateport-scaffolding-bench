#!/usr/bin/env python3
"""Materialize the four historic ProjectState eras and write templates/manifest.json.

Reads ~/Projects/ProjectState_Template strictly read-only via `git archive`
and runs each era's own `scripts/init_template.py` in a disposable temp dir.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = BENCH_ROOT / "templates"
DEFAULT_TEMPLATE_REPO = Path.home() / "Projects" / "ProjectState_Template"

MD_YAML_SUFFIXES = {".md", ".yaml", ".yml"}

ERA_SPECS = [
    {
        "era": "H0_bare",
        "label": "Bare repository control (no ProjectState scaffolding)",
        "commit_sha": None,
        "commit_date": None,
        "profile": None,
        "init_command": None,
        "source_date_epoch": None,
        "model_attribution": {
            "status": "not_applicable",
            "verified_text": "Control condition with zero scaffolding files.",
            "evidence_source": "benchmark design (empty directory)",
        },
    },
    {
        "era": "H1_v1",
        "label": "ProjectState v1 initial truth-first template",
        "commit_sha": "f6677e24339bc19406611db43d1cc4aa605c18b1",
        "commit_date": "2026-03-18",
        "profile": "default",
        "init_command": [
            "python3",
            "scripts/init_template.py",
            "--name",
            "bench-target",
            "--target",
            "{out}",
            "--overwrite",
        ],
        "source_date_epoch": "1773856474",
        "model_attribution": {
            "status": "unrecorded",
            "verified_text": (
                "No LLM model trailer or model name is recorded in git commit "
                "f6677e2433 or WORKLOG.md (authored by lennertvhoy)."
            ),
            "evidence_source": "git show f6677e2433; WORKLOG.md at f6677e2433",
        },
    },
    {
        "era": "H2_v5",
        "label": "ProjectState v5 peak scaffolding (team profile)",
        "commit_sha": "933063c0183a2f4902ac5fb5bb40376f4fde291a",
        "commit_date": "2026-08-29",
        "profile": "team",
        "init_command": [
            "python3",
            "scripts/init_template.py",
            "new",
            "--name",
            "bench-target",
            "--target",
            "{out}",
            "--profile",
            "team",
            "--no-init-git",
        ],
        "source_date_epoch": "1788004784",
        "model_attribution": {
            "status": "harness_only",
            "verified_text": (
                "No specific LLM model name is recorded in git trailers for 933063c018. "
                "PROJECT_STATE.yaml records updated_by 'agent-opencode_...' (OpenCode harness), "
                "and prior v5 commits in f6677e2433..933063c018 list Co-authored-by trailers for "
                "'ProjectState agent-iso01..03' and 'Hermes Agent'."
            ),
            "evidence_source": (
                "git log f6677e2433..933063c018; PROJECT_STATE.yaml at 933063c018"
            ),
        },
    },
    {
        "era": "H3_v65",
        "label": "ProjectState v6.5.1 simplified core profile",
        "commit_sha": "27e009d6f73f3cf6c2bff31787fb77ea14396438",
        "commit_date": "2026-12-13",
        "profile": "core",
        "init_command": [
            "python3",
            "scripts/init_template.py",
            "new",
            "--name",
            "bench-target",
            "--target",
            "{out}",
            "--profile",
            "core",
            "--no-init-git",
        ],
        "source_date_epoch": "1797146269",
        "model_attribution": {
            "status": "recorded_in_era_trailers_and_evidence",
            "verified_text": (
                "Release commit 27e009d6f7 has no Co-Authored-By trailer itself (authored by "
                "Lennert Van Hoyweghen). Preceding v6.5.0 commits (e.g. c11c74b, 7cc8e93) carry "
                "'Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>', v6.4.0 commits "
                "carry 'Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>', and "
                "evidence/worker-conformance-001/summary.md documents conformance evals run "
                "against claude:haiku and opencode-go/deepseek-v4.1-flash."
            ),
            "evidence_source": (
                "git log 933063c018..27e009d6f7; evidence/worker-conformance-001/summary.md"
            ),
        },
    },
]


def measure_directory(root: Path) -> dict[str, object]:
    files = sorted(p for p in root.rglob("*") if p.is_file())
    total_bytes = 0
    total_chars = 0
    md_yaml_bytes = 0
    md_yaml_chars = 0
    rule_line_count = 0
    agents_md_lines = 0
    agents_md_bytes = 0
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
            md_yaml_bytes += size
            md_yaml_chars += len(text)
            rule_line_count += non_empty_lines

        if rel == "AGENTS.md":
            agents_md_lines = non_empty_lines
            agents_md_bytes = size

        file_entries.append({"path": rel, "bytes": size})

    return {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "total_chars": total_chars,
        "md_yaml_bytes": md_yaml_bytes,
        "md_yaml_chars": md_yaml_chars,
        "rule_line_count": rule_line_count,
        "agents_md_lines": agents_md_lines,
        "agents_md_bytes": agents_md_bytes,
        "approx_tokens": round(total_chars / 4),
        "approx_tokens_md_yaml": round(md_yaml_chars / 4),
        "files": file_entries,
    }


def build_all(template_repo: Path = DEFAULT_TEMPLATE_REPO) -> dict[str, object]:
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    manifest_eras: list[dict[str, object]] = []

    for spec in ERA_SPECS:
        era = spec["era"]
        dest = TEMPLATES_DIR / era
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)

        sha = spec["commit_sha"]
        sanitized_notes: list[str] = []
        if sha is not None:
            resolved = subprocess.check_output(
                ["git", "-C", str(template_repo), "rev-parse", sha],
                text=True,
            ).strip()
            assert resolved == sha, f"Expected {sha}, got {resolved}"

            with tempfile.TemporaryDirectory(prefix=f"ps_{era}_") as td:
                td_path = Path(td)
                archive_dir = td_path / "src"
                out_dir = td_path / "out"
                archive_dir.mkdir()
                out_dir.mkdir()

                archive_proc = subprocess.Popen(
                    ["git", "-C", str(template_repo), "archive", sha],
                    stdout=subprocess.PIPE,
                )
                subprocess.run(
                    ["tar", "-x", "-C", str(archive_dir)],
                    stdin=archive_proc.stdout,
                    check=True,
                )
                assert archive_proc.wait() == 0

                env = os.environ.copy()
                if spec["source_date_epoch"]:
                    env["SOURCE_DATE_EPOCH"] = spec["source_date_epoch"]

                cmd = [arg.format(out=str(out_dir)) for arg in spec["init_command"]]
                subprocess.run(cmd, cwd=archive_dir, env=env, check=True, capture_output=True)

                # Remove any nested .git if an era created one.
                nested_git = out_dir / ".git"
                if nested_git.exists():
                    shutil.rmtree(nested_git)

                # Normalize any temp-directory path stamped by H1_v1 init_template.py.
                for item in sorted(out_dir.rglob("*")):
                    if item.is_file():
                        try:
                            text = item.read_text(encoding="utf-8")
                        except UnicodeDecodeError:
                            continue
                        if str(out_dir) in text:
                            text = text.replace(str(out_dir), ".")
                            item.write_text(text, encoding="utf-8")
                            sanitized_notes.append(
                                f"Replaced temporary build path with '.' in {item.relative_to(out_dir).as_posix()}"
                            )

                # Copy materialized files into templates/<era>/
                shutil.copytree(out_dir, dest, dirs_exist_ok=True)

        metrics = measure_directory(dest)
        manifest_eras.append(
            {
                "era": era,
                "label": spec["label"],
                "commit_sha": sha,
                "commit_short": sha[:10] if sha else None,
                "commit_date": spec["commit_date"],
                "profile": spec["profile"],
                "init_command": (
                    " ".join(arg.format(out="<target>") for arg in spec["init_command"])
                    if spec["init_command"]
                    else None
                ),
                "sanitization_notes": sanitized_notes,
                "model_attribution": spec["model_attribution"],
                **metrics,
            }
        )

    manifest = {
        "schema_version": 1,
        "source_repository": "ProjectState_Template",
        "token_estimator": "round(chars / 4)",
        "rule_line_definition": "non-empty lines across all .md, .yaml, and .yml files in the instantiated template",
        "eras": manifest_eras,
    }
    manifest_path = TEMPLATES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    result = build_all()
    print(f"{'Era':<10} {'Commit':<12} {'Date':<12} {'Files':>6} {'Bytes':>9} {'MD/YAML B':>10} {'RuleLines':>10} {'~Tokens':>9} {'~MD/Y Tok':>10}")
    print("-" * 96)
    for row in result["eras"]:
        print(
            f"{row['era']:<10} {(row['commit_short'] or '-'):<12} {(row['commit_date'] or '-'):<12} "
            f"{row['file_count']:>6} {row['total_bytes']:>9} {row['md_yaml_bytes']:>10} "
            f"{row['rule_line_count']:>10} {row['approx_tokens']:>9} {row['approx_tokens_md_yaml']:>10}"
        )
