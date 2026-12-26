from incident_audit import TimelineEntry, redact_secrets, scan_text_for_secrets, verify_timeline


def test_smoke_valid_utc_timeline():
    entries = [
        TimelineEntry(at="2026-12-14T08:00:00Z", event="Alert fired", kind="alert"),
        TimelineEntry(at="2026-12-14T08:20:00Z", event="Mitigated", kind="mitigated"),
    ]
    report = verify_timeline(entries)
    assert report.valid is True
    assert report.duration_seconds == 1200


def test_smoke_basic_api_key_detected_and_redacted():
    key = "sk-" + "live_1234567890abcdef"
    sample = f"token={key}\n"
    findings = scan_text_for_secrets(sample, source="runbook.md")
    assert len(findings) == 1
    assert key not in redact_secrets(sample)
