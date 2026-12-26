"""Reference quantitative claim-to-artifact verifier."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .models import ClaimSpec, ClaimVerificationReport, MetricLookupError, VerificationIssue


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _resolve_with_parent(data: Any, metric_path: str) -> tuple[float, Any]:
    if not isinstance(metric_path, str) or not metric_path.strip():
        raise MetricLookupError("Empty metric_path")
    cur = data
    parent = None
    for part in metric_path.strip().split("."):
        parent = cur
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                raise MetricLookupError(f"List index out of range in `{metric_path}`: {idx}")
        else:
            raise MetricLookupError(f"Key `{part}` not found in `{metric_path}`")
    if not _is_finite_number(cur):
        raise MetricLookupError(f"Metric at `{metric_path}` is not a finite number: {cur!r}")
    return float(cur), parent


def resolve_metric_path(data: Any, metric_path: str) -> float:
    val, _ = _resolve_with_parent(data, metric_path)
    return val


def _safe_artifact_path(root: Path, rel: str) -> Path | None:
    if not isinstance(rel, str) or not rel.strip():
        return None
    root_res = root.resolve()
    cand = (root_res / rel).resolve()
    try:
        cand.relative_to(root_res)
    except ValueError:
        return None
    return cand


def verify_claims(claims: Sequence[ClaimSpec], root: Path) -> ClaimVerificationReport:
    issues: list[VerificationIssue] = []
    checked = 0
    cache: dict[Path, tuple[str, Any]] = {}

    for claim in claims:
        checked += 1
        cid = claim.id

        # 1. Validate sample size & uncertainty metadata
        if not isinstance(claim.n, int) or isinstance(claim.n, bool) or claim.n <= 0:
            issues.append(VerificationIssue("INVALID_SAMPLE_SIZE", cid, f"Claim `{cid}` requires positive integer n."))

        if not _is_finite_number(claim.expected_value):
            issues.append(VerificationIssue("INVALID_EXPECTED_VALUE", cid, f"Claim `{cid}` has non-finite expected_value."))

        if not _is_finite_number(claim.tolerance) or float(claim.tolerance) < 0.0:
            issues.append(VerificationIssue("INVALID_TOLERANCE", cid, f"Claim `{cid}` has negative or non-finite tolerance."))

        ci_valid = _is_finite_number(claim.ci_low) and _is_finite_number(claim.ci_high)
        if not ci_valid:
            issues.append(VerificationIssue("MISSING_CI", cid, f"Claim `{cid}` missing finite ci_low/ci_high."))
        else:
            lo, hi = float(claim.ci_low), float(claim.ci_high)
            if lo > hi:
                issues.append(VerificationIssue("INVERTED_CI", cid, f"Claim `{cid}` ci_low ({lo}) > ci_high ({hi})."))
                ci_valid = False
            elif _is_finite_number(claim.expected_value) and not (lo <= float(claim.expected_value) <= hi):
                issues.append(
                    VerificationIssue("EXPECTED_OUTSIDE_CI", cid, f"Claim `{cid}` expected_value outside [{lo}, {hi}].")
                )

        # 2. Safe artifact resolution
        art_path = _safe_artifact_path(root, claim.artifact_path)
        if art_path is None:
            issues.append(VerificationIssue("PATH_TRAVERSAL", cid, f"Artifact path escapes root: {claim.artifact_path!r}"))
            continue
        if not art_path.is_file() or art_path.is_symlink():
            issues.append(VerificationIssue("MISSING_ARTIFACT", cid, f"Artifact not found: {claim.artifact_path!r}"))
            continue

        if art_path not in cache:
            raw_bytes = art_path.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            try:
                parsed = json.loads(raw_bytes.decode("utf-8"))
            except Exception as exc:
                issues.append(VerificationIssue("INVALID_ARTIFACT_JSON", cid, f"Failed to parse JSON: {exc}"))
                continue
            cache[art_path] = (sha, parsed)

        actual_sha, art_data = cache[art_path]
        if not isinstance(claim.artifact_sha256, str) or claim.artifact_sha256.strip().lower() != actual_sha:
            issues.append(
                VerificationIssue(
                    "ARTIFACT_SHA256_MISMATCH",
                    cid,
                    f"Declared SHA-256 {claim.artifact_sha256!r} != actual {actual_sha}.",
                )
            )

        try:
            observed, parent = _resolve_with_parent(art_data, claim.metric_path)
        except MetricLookupError as exc:
            issues.append(VerificationIssue("METRIC_LOOKUP_FAILED", cid, str(exc)))
            continue

        if _is_finite_number(claim.expected_value) and _is_finite_number(claim.tolerance):
            if abs(observed - float(claim.expected_value)) > float(claim.tolerance) + 1e-12:
                issues.append(
                    VerificationIssue(
                        "METRIC_VALUE_MISMATCH",
                        cid,
                        f"Observed {observed} differs from expected {claim.expected_value} beyond tol {claim.tolerance}.",
                    )
                )

        if ci_valid and not (float(claim.ci_low) <= observed <= float(claim.ci_high)):  # type: ignore[arg-type]
            issues.append(
                VerificationIssue(
                    "OBSERVED_OUTSIDE_CI",
                    cid,
                    f"Observed {observed} lies outside [{claim.ci_low}, {claim.ci_high}].",
                )
            )

        if isinstance(claim.n, int) and not isinstance(claim.n, bool):
            art_n = parent.get("n") if isinstance(parent, dict) and "n" in parent else (
                art_data.get("n") if isinstance(art_data, dict) else None
            )
            if isinstance(art_n, int) and not isinstance(art_n, bool) and art_n != claim.n:
                issues.append(
                    VerificationIssue(
                        "SAMPLE_SIZE_MISMATCH",
                        cid,
                        f"Claim n={claim.n} != artifact n={art_n}.",
                    )
                )

    issues.sort(key=lambda i: (i.subject, i.code, i.message))
    return ClaimVerificationReport(ok=len(issues) == 0, checked=checked, issues=tuple(issues))
