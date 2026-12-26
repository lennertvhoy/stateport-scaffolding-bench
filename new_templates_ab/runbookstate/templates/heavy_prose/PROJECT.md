# RunbookState

## User

Site reliability engineers, systems administrators, and platform operators who maintain production services, migrations, and incident runbooks alongside coding agents.

## Goal

Keep service inventories, change plans, and incident timelines in plain YAML files checked by deterministic Python verifiers before any operational change runs.

## Scope

- Service inventory with criticality tiers (`critical`, `standard`, `dev`), health checks, rollback commands, and freeze windows (`state/services.yaml`).
- Planned and completed change records with blast radius, pre/post checks, backup steps, dry-run or canary gates, and approval references (`state/changes.yaml`).
- Incident records with monotonic UTC timelines, root causes, verified mitigations, and follow-up actions (`state/incidents.yaml`).
- Executable verification scripts (`scripts/verify_runbook.py` and `scripts/check_change_safety.py`).

## Non-goals

- Executing live infrastructure changes, SSH commands, or cloud API calls directly from the verifier scripts.
- Replacing monitoring dashboards, alerting pipelines, or secret vaults.

## Durable constraints

- All verification runs locally with Python 3.11+ and PyYAML only.
- Secrets and credentials stay in a secret manager, never in repository files.
- Human operators own freeze overrides, service criticality tiers, and production approvals.
