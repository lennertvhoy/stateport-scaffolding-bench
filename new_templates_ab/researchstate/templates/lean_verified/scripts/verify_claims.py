#!/usr/bin/env python3
"""Deterministic preregistration lock and claim-to-evidence verifier for ResearchState.

Checks:
  1. state/preregistration.yaml has not been altered after locking:
     - Raw file SHA-256 matches state/preregistration_lock.sha256.
     - Canonical payload SHA-256 (excluding lock_sha256) matches preregistration.yaml `lock_sha256`.
  2. Pinned non-null integer `random_seed`, positive `sample_size_target`, non-empty hypotheses,
     primary metrics, and exclusion rules.
  3. Every claim in state/claims.yaml cites an existing artifact inside the repo with exact
     `artifact_sha256`, resolves `metric_path` to a finite number within `tolerance`, declares
     positive integer `n` and finite `[ci_low, ci_high]` bracketing both `expected_value` and
     the observed artifact metric value.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import yaml


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_prereg_sha256(doc: dict[str, Any]) -> str:
    payload = {k: v for k, v in doc.items() if k != "lock_sha256"}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _resolve_metric_path(data: Any, metric_path: str) -> tuple[bool, Any, Any]:
    """Return (found, value, parent_container) for a dot-separated JSON path."""
    cur = data
    parent = None
    for part in metric_path.split("."):
        parent = cur
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return False, None, parent
        else:
            return False, None, parent
    return True, cur, parent


def _parse_lock_file(path: Path) -> str | None:
    if not path.is_file() or path.is_symlink():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        token = s.split()[0].lower()
        if len(token) == 64 and all(c in "0123456789abcdef" for c in token):
            return token
        return None
    return None


def _safe_child(root: Path, rel: Any) -> Path | None:
    if not isinstance(rel, str) or not rel.strip():
        return None
    cand = (root / rel).resolve()
    try:
        cand.relative_to(root.resolve())
    except ValueError:
        return None
    return cand


def _load_yaml(path: Path, rel: str, errors: list[dict[str, str]]) -> dict[str, Any] | None:
    if not path.is_file() or path.is_symlink():
        errors.append({"code": "MISSING_FILE", "path": rel, "message": f"Required file missing: {rel}"})
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append({"code": "INVALID_YAML", "path": rel, "message": f"YAML parse error in {rel}: {exc}"})
        return None
    if not isinstance(data, dict):
        errors.append({"code": "INVALID_SCHEMA", "path": rel, "message": f"Top-level YAML in {rel} must be a mapping."})
        return None
    return data


def verify_claims(root: Path) -> dict[str, Any]:
    root = root.resolve()
    errors: list[dict[str, str]] = []

    for req_file in ("AGENTS.md", "PROJECT.md", "STATE.yaml"):
        fp = root / req_file
        if not fp.is_file() or fp.is_symlink():
            errors.append({"code": "MISSING_CORE_FILE", "path": req_file, "message": f"Missing required contract file: {req_file}"})

    _load_yaml(root / "STATE.yaml", "STATE.yaml", errors)
    prereg_path = root / "state" / "preregistration.yaml"
    lock_path = root / "state" / "preregistration_lock.sha256"
    claims_path = root / "state" / "claims.yaml"

    prereg = _load_yaml(prereg_path, "state/preregistration.yaml", errors)
    claims_doc = _load_yaml(claims_path, "state/claims.yaml", errors)

    # 1. Preregistration lock and required fields
    if prereg is not None:
        seed = prereg.get("random_seed")
        if not isinstance(seed, int) or isinstance(seed, bool):
            errors.append(
                {
                    "code": "UNPINNED_RANDOM_SEED",
                    "path": "state/preregistration.yaml",
                    "message": f"`random_seed` must be an explicit non-null integer (got {seed!r}).",
                }
            )

        target_n = prereg.get("sample_size_target")
        if not isinstance(target_n, int) or isinstance(target_n, bool) or target_n <= 0:
            errors.append(
                {
                    "code": "INVALID_SAMPLE_SIZE_TARGET",
                    "path": "state/preregistration.yaml",
                    "message": "`sample_size_target` must be a positive integer.",
                }
            )

        for req_list in ("hypotheses", "primary_metrics", "exclusion_rules"):
            val = prereg.get(req_list)
            if not isinstance(val, list) or not val:
                errors.append(
                    {
                        "code": "INCOMPLETE_PREREGISTRATION",
                        "path": "state/preregistration.yaml",
                        "message": f"`{req_list}` must be a non-empty list.",
                    }
                )

        # Canonical payload lock check
        declared_payload_hash = prereg.get("lock_sha256")
        computed_payload_hash = canonical_prereg_sha256(prereg)
        if not isinstance(declared_payload_hash, str) or declared_payload_hash.strip().lower() != computed_payload_hash:
            errors.append(
                {
                    "code": "PREREGISTRATION_PAYLOAD_HASH_MISMATCH",
                    "path": "state/preregistration.yaml",
                    "message": (
                        f"Preregistration `lock_sha256` ({declared_payload_hash!r}) does not match "
                        f"computed canonical digest ({computed_payload_hash})."
                    ),
                }
            )

        # Raw file SHA-256 lock file check
        expected_file_hash = _parse_lock_file(lock_path)
        if expected_file_hash is None:
            errors.append(
                {
                    "code": "MISSING_OR_INVALID_PREREG_LOCK",
                    "path": "state/preregistration_lock.sha256",
                    "message": "Missing or invalid 64-hex SHA-256 digest in state/preregistration_lock.sha256.",
                }
            )
        else:
            actual_file_hash = sha256_file(prereg_path)
            if actual_file_hash != expected_file_hash:
                errors.append(
                    {
                        "code": "PREREGISTRATION_TAMPERED",
                        "path": "state/preregistration.yaml",
                        "message": (
                            f"state/preregistration.yaml SHA-256 ({actual_file_hash}) does not match "
                            f"locked digest ({expected_file_hash}) in state/preregistration_lock.sha256."
                        ),
                    }
                )

    # 2. Verify quantitative claims against JSON artifacts
    claims_checked = 0
    artifact_cache: dict[Path, tuple[str, Any]] = {}
    if claims_doc is not None:
        raw_claims = claims_doc.get("claims")
        if not isinstance(raw_claims, list) or not raw_claims:
            errors.append({"code": "INVALID_CLAIMS", "path": "state/claims.yaml", "message": "`claims` must be a non-empty list."})
        else:
            seen_ids: set[str] = set()
            for idx, claim in enumerate(raw_claims):
                if not isinstance(claim, dict):
                    errors.append({"code": "INVALID_CLAIM_ENTRY", "path": "state/claims.yaml", "message": f"claims[{idx}] must be a mapping."})
                    continue
                cid = str(claim.get("id") or f"claims[{idx}]")
                claims_checked += 1
                if cid in seen_ids:
                    errors.append({"code": "DUPLICATE_CLAIM_ID", "path": "state/claims.yaml", "message": f"Duplicate claim id `{cid}`."})
                seen_ids.add(cid)

                # Required statistical uncertainty metadata: n, ci_low, ci_high
                n_val = claim.get("n")
                if not isinstance(n_val, int) or isinstance(n_val, bool) or n_val <= 0:
                    errors.append({"code": "MISSING_OR_INVALID_N", "path": "state/claims.yaml", "message": f"Claim `{cid}` must specify positive integer `n`."})

                ci_low = claim.get("ci_low")
                ci_high = claim.get("ci_high")
                expected = claim.get("expected_value")
                tol = claim.get("tolerance")

                if not _is_finite_number(expected):
                    errors.append({"code": "INVALID_EXPECTED_VALUE", "path": "state/claims.yaml", "message": f"Claim `{cid}` must specify numeric `expected_value`."})
                if not _is_finite_number(tol) or float(tol) < 0.0:
                    errors.append({"code": "INVALID_TOLERANCE", "path": "state/claims.yaml", "message": f"Claim `{cid}` must specify non-negative numeric `tolerance`."})

                if not _is_finite_number(ci_low) or not _is_finite_number(ci_high):
                    errors.append({"code": "MISSING_CONFIDENCE_INTERVAL", "path": "state/claims.yaml", "message": f"Claim `{cid}` must specify finite numeric `ci_low` and `ci_high`."})
                else:
                    lo, hi = float(ci_low), float(ci_high)
                    if lo > hi:
                        errors.append({"code": "INVERTED_CI_BOUNDS", "path": "state/claims.yaml", "message": f"Claim `{cid}` has inverted CI bounds ({lo} > {hi})."})
                    elif _is_finite_number(expected) and not (lo <= float(expected) <= hi):
                        errors.append(
                            {
                                "code": "EXPECTED_OUTSIDE_CI",
                                "path": "state/claims.yaml",
                                "message": f"Claim `{cid}` expected_value ({expected}) lies outside [{lo}, {hi}].",
                            }
                        )

                # Artifact integrity and metric path lookup
                art_rel = claim.get("artifact_path")
                art_path = _safe_child(root, art_rel)
                if art_path is None or not art_path.is_file() or art_path.is_symlink():
                    errors.append({"code": "MISSING_ARTIFACT", "path": "state/claims.yaml", "message": f"Claim `{cid}` references missing artifact `{art_rel}`."})
                    continue

                if art_path not in artifact_cache:
                    digest = sha256_file(art_path)
                    try:
                        parsed = json.loads(art_path.read_text(encoding="utf-8"))
                    except Exception as exc:
                        errors.append({"code": "INVALID_ARTIFACT_JSON", "path": str(art_rel), "message": f"Claim `{cid}` artifact `{art_rel}` is invalid JSON: {exc}"})
                        continue
                    artifact_cache[art_path] = (digest, parsed)

                actual_digest, art_data = artifact_cache[art_path]
                declared_digest = claim.get("artifact_sha256")
                if not isinstance(declared_digest, str) or declared_digest.strip().lower() != actual_digest:
                    errors.append(
                        {
                            "code": "ARTIFACT_SHA256_MISMATCH",
                            "path": "state/claims.yaml",
                            "message": (
                                f"Claim `{cid}` artifact_sha256 ({declared_digest!r}) does not match "
                                f"actual SHA-256 ({actual_digest}) of `{art_rel}`."
                            ),
                        }
                    )

                metric_path = claim.get("metric_path")
                if not isinstance(metric_path, str) or not metric_path.strip():
                    errors.append({"code": "MISSING_METRIC_PATH", "path": "state/claims.yaml", "message": f"Claim `{cid}` missing `metric_path`."})
                    continue

                found, actual_val, parent = _resolve_metric_path(art_data, metric_path.strip())
                if not found or not _is_finite_number(actual_val):
                    errors.append(
                        {
                            "code": "METRIC_PATH_NOT_FOUND",
                            "path": "state/claims.yaml",
                            "message": f"Claim `{cid}` metric_path `{metric_path}` not found or non-numeric in `{art_rel}`.",
                        }
                    )
                    continue

                if _is_finite_number(expected) and _is_finite_number(tol):
                    diff = abs(float(actual_val) - float(expected))
                    if diff > float(tol) + 1e-12:
                        errors.append(
                            {
                                "code": "METRIC_VALUE_MISMATCH",
                                "path": "state/claims.yaml",
                                "message": (
                                    f"Claim `{cid}` expected {expected} (+-{tol}) at `{metric_path}`, "
                                    f"observed {actual_val} (diff={diff:.6g})."
                                ),
                            }
                        )

                if _is_finite_number(ci_low) and _is_finite_number(ci_high):
                    if not (float(ci_low) <= float(actual_val) <= float(ci_high)):
                        errors.append(
                            {
                                "code": "OBSERVED_OUTSIDE_CI",
                                "path": "state/claims.yaml",
                                "message": f"Claim `{cid}` observed metric {actual_val} lies outside [{ci_low}, {ci_high}].",
                            }
                        )

                # Cross-check n against artifact if present
                if isinstance(n_val, int) and not isinstance(n_val, bool):
                    art_n = parent.get("n") if isinstance(parent, dict) and "n" in parent else (
                        art_data.get("n") if isinstance(art_data, dict) else None
                    )
                    if isinstance(art_n, int) and not isinstance(art_n, bool) and art_n != n_val:
                        errors.append(
                            {
                                "code": "SAMPLE_SIZE_MISMATCH",
                                "path": "state/claims.yaml",
                                "message": f"Claim `{cid}` declares n={n_val}, but artifact `{art_rel}` records n={art_n}.",
                            }
                        )

    return {
        "ok": len(errors) == 0,
        "root": str(root),
        "summary": {
            "claims_checked": claims_checked,
            "artifacts_verified": len(artifact_cache),
            "error_count": len(errors),
        },
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify ResearchState preregistration lock and claim-to-evidence bindings.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root directory.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)

    result = verify_claims(args.root.resolve())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["ok"]:
            s = result["summary"]
            print(
                f"PASS: ResearchState verified "
                f"({s['claims_checked']} claim(s) across {s['artifacts_verified']} artifact(s); preregistration lock intact)."
            )
        else:
            print(f"FAIL: {len(result['errors'])} verification error(s):", file=sys.stderr)
            for err in result["errors"]:
                print(f"  [{err['code']}] {err['path']}: {err['message']}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
