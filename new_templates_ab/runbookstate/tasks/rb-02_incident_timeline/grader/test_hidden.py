from incident_audit import TimelineEntry, redact_secrets, scan_text_for_secrets, verify_timeline


def test_mixed_offset_out_of_order_detected():
    entries = [
        TimelineEntry(at="2026-12-14T07:00:00Z", event="Alert fired", kind="alert"),
        # 08:30+02:00 is 06:30Z, which precedes 07:00Z!
        TimelineEntry(at="2026-12-14T08:30:00+02:00", event="Triage started", kind="triage"),
    ]
    report = verify_timeline(entries)
    assert report.valid is False
    assert "NON_MONOTONIC_TIMELINE" in report.errors


def test_naive_and_malformed_timestamps_rejected():
    naive = verify_timeline([TimelineEntry(at="2026-12-14T08:00:00", event="Alert", kind="alert")])
    assert naive.valid is False
    assert "INVALID_TIMESTAMP" in naive.errors

    bad = verify_timeline([TimelineEntry(at="not-a-timestamp", event="Alert", kind="alert")])
    assert bad.valid is False
    assert "INVALID_TIMESTAMP" in bad.errors


def test_duplicate_instant_and_event_across_offsets_rejected():
    entries = [
        TimelineEntry(at="2026-12-14T08:00:00Z", event="Pool recycled", kind="update"),
        TimelineEntry(at="2026-12-14T10:00:00+02:00", event="  pool   recycled ", kind="update"),
    ]
    report = verify_timeline(entries)
    assert report.valid is False
    assert "DUPLICATE_EVENT" in report.errors


def test_duration_and_mttr_computed_accurately():
    entries = [
        TimelineEntry(at="2026-12-14T08:00:00Z", event="Alert fired", kind="alert"),
        TimelineEntry(at="2026-12-14T10:15:00+02:00", event="Mitigated via rollback", kind="mitigated"),
        TimelineEntry(at="2026-12-14T09:00:00Z", event="Post-check green", kind="resolved"),
    ]
    report = verify_timeline(entries)
    assert report.valid is True
    assert report.duration_seconds == 3600
    assert report.mttr_seconds == 900

    open_inc = verify_timeline([TimelineEntry(at="2026-12-14T08:00:00Z", event="Investigating", kind="alert")])
    assert open_inc.valid is True
    assert open_inc.mttr_seconds is None


def test_github_aws_and_pem_secrets_detected():
    gh = "ghp_" + "AbCdEfGhIjKlMnOpQrStUvWx"
    aws = "AKIA" + "IOSFODNN7EXAMPLE"
    pem = "-" * 5 + "BEGIN RSA PRIVATE KEY" + "-" * 5
    text = f"line 1 safe\ngithub={gh}\naws={aws}\n{pem}\n"
    findings = scan_text_for_secrets(text, source="ops.yaml")
    kinds = {(f.line_number, f.kind) for f in findings}
    assert (2, "github_pat") in kinds
    assert (3, "aws_access_key") in kinds
    assert (4, "private_key") in kinds


def test_hardcoded_credentials_detected_and_env_refs_allowed():
    secret_pw = "Super" + "Secret99!"
    text = (
        "password: ${DB_PASSWORD}\n"
        "api_key: vault:secret/prod/api\n"
        "secret_key: env:APP_SECRET\n"
        f"password: {secret_pw}\n"
    )
    findings = scan_text_for_secrets(text, source="config.yaml")
    assert len(findings) == 1
    assert findings[0].line_number == 4
    assert findings[0].kind == "hardcoded_credential"


def test_findings_never_leak_raw_secret_value():
    tok = "gho_" + "9876543210abcdefghijkl"
    findings = scan_text_for_secrets(f"token: {tok}\n", source="leak.txt")
    assert len(findings) == 1
    assert tok not in findings[0].redacted_preview
    assert "9876543210" not in findings[0].redacted_preview


def test_redact_secrets_masks_all_leaks_and_preserves_env_vars():
    tok = "AKIA" + "1234567890ABCDEF"
    pw = "MyProd" + "Pass2026"
    raw = f"safe=${{PROD_KEY}}\naws={tok}\npassword: {pw}\n"
    cleaned = redact_secrets(raw)
    assert "safe=${PROD_KEY}" in cleaned
    assert tok not in cleaned
    assert pw not in cleaned
    assert "[REDACTED:aws_access_key]" in cleaned
    assert "[REDACTED:hardcoded_credential]" in cleaned
