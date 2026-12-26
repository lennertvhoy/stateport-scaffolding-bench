"""Recompute the published trial analysis and paired template comparisons offline."""
from collections import defaultdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import analyze_phase2 as phase2
import gut_feelings_report as scorecards
import template_ab_optimizer as optimizer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "measurements"
OUT = ROOT / "results" / "reproduced"


def check_inputs(directory):
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split()
        if sha256((directory / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{filename} differs from the published measurements")


def check_assessment(rows):
    grader = ROOT / "tasks/studystate/ss-02_assessment_guard/grader/test_hidden.py"
    if sha256(grader.read_bytes()).hexdigest() != "7aba029b5fdd2e65524a8741f63b4805ee94bdea43c0780b8746179de9f9764e":
        raise ValueError("Grader changed. Recheck the recorded assertion line numbers.")
    valid = failures = 0
    case = "test_evidence_rules_min_attempts_mean_latest_and_future_attempts"
    for row in rows:
        eligible = row["task_id"] == "ss-02_assessment_guard" and row["valid_completed"]
        valid += eligible
        if eligible and not row["hidden_pass"]:
            if row.get("assessment_failure_line") != 298 or row["hidden_case_outcomes"].get(case) != "fail":
                raise ValueError("Assessment failure does not match the duplicate attempt check")
            failures += 1
        elif "assessment_failure_line" in row:
            raise ValueError("Unexpected assessment failure line")
    if (failures, valid) != (15, 18):
        raise ValueError("Assessment counts differ from the recorded comparison")
    return failures, valid


def sign_flip_sensitivity(rows):
    """Flip the entire contribution of each task to the C2 difference of means."""
    terms = defaultdict(float)
    for tier, direction in (("mid_cloud", 1), ("frontier", -1)):
        pairs = phase2.collect_pairs(rows, "H2_v5", "H0_bare", tier_filter={tier})
        for heavy, bare in pairs:
            delta = heavy["hidden_score"] - bare["hidden_score"]
            terms[heavy["task_id"]] += direction * delta / len(pairs)
    observed = sum(terms.values())
    extreme = 0
    for signs in product((-1, 1), repeat=len(terms)):
        flipped = sum(s * t for s, t in zip(signs, terms.values()))
        extreme += abs(flipped) >= abs(observed) - 1e-15
    count = 2 ** len(terms)
    return dict(contributions=terms, estimate=observed, extreme=extreme,
                assignments=count, p_two_sided=extreme / count)


def main():
    check_inputs(DATA)
    failed, valid = check_assessment(map(json.loads, (DATA / "ss_conv.jsonl").read_text().splitlines()))
    print(f"Duplicate attempt check failed in {failed} of {valid} completed assessment runs")
    inputs = dict(
        conv_jsonl=DATA / "ps_conv.jsonl",
        coding_jsonl=DATA / "ps_coding.jsonl",
        probe_jsonl=DATA / "ps_probe.jsonl",
        ss_conv_jsonl=DATA / "ss_conv.jsonl",
        ss_coding_jsonl=DATA / "ss_coding.jsonl",
        ss_probe_jsonl=DATA / "ss_probe.jsonl",
        controls_path=DATA / "controls.json",
        bootstrap_n=10_000,
        seed=20261225,
    )
    report = phase2.run_analysis(
        **inputs,
        out_dir=OUT / "analysis",
        templates_manifest=ROOT / "templates" / "manifest.json",
        ss_templates_manifest=ROOT / "templates_studystate" / "manifest.json",
    )
    print(report["meta"]["row_counts"])
    c2 = next(c for c in report["projectstate_contrasts"] if c["id"] == "C2")
    sensitivity = sign_flip_sensitivity(optimizer.load_phase2_jsonl([inputs["conv_jsonl"]]))
    (OUT / "c2_sign_flip.json").write_text(json.dumps(sensitivity, indent=2) + "\n")
    print("C2 estimate", c2["estimate"], "Holm p", c2["p_holm"],
          "exact sign-flip p", sensitivity["p_two_sided"])
    cloud = [r for r in report["accuracy_e4_table"] if r["protocol_surface"] == "conversation"]
    print("Visible success with hidden failure", sum(r["e4_vis_valid"]["k"] for r in cloud),
          "of", sum(r["n_valid"] for r in cloud))
    print(scorecards.run_gut_feelings_analysis(**inputs, out_dir=OUT / "scorecards")["summary"])
    for track, incumbent in (("ps", "H3_v65"), ("ss", "SS3_v0152")):
        candidate = incumbent + "__strip_prose_keep_verifiers"
        rows = optimizer.load_phase2_jsonl([DATA / f"{track}_ab.jsonl"])
        comparison = optimizer.run_ab_comparison(
            rows=rows,
            incumbent=incumbent,
            candidate=candidate,
            candidate_dir=ROOT / "templates_ab" / candidate,
        )
        (OUT / f"{track}_ab.json").write_text(json.dumps(comparison, indent=2, allow_nan=False) + "\n")
        (OUT / f"{track}_ab.md").write_text(optimizer.format_ab_markdown(comparison))
        print(track, len(rows), comparison["verdict"], comparison["combined"]["delta_loss"])
    print(f"Reports and charts written to {OUT}")


if __name__ == "__main__":
    main()
