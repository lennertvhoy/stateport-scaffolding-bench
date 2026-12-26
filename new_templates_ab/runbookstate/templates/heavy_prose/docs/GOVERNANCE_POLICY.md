# Governance Policy (RunbookState Legacy Documentation)

## Separation of Duties

Human operators own service criticality classification, production freeze overrides, approval references, and incident severity ratings. Automated agents assist with drafting runbooks, checking manifests, and implementing deterministic safety tooling, but never self-authorize production freeze bypasses.

## Secret Management Policy

Plaintext secrets, tokens, private keys, and literal passwords are prohibited in Git repositories, issue templates, YAML state files, and test fixtures. Configuration templates should reference environment variables (`${SERVICE_TOKEN}`) or secret-manager paths (`vault:secret/data/...`). Any accidental secret exposure requires immediate revocation and rotation in addition to removing the offending commit.

## Change Audit Trail

Completed and rolled-back changes remain in `state/changes.yaml` as auditable records. Agents must never delete completed records or backdate timestamps to hide failed rollouts.
