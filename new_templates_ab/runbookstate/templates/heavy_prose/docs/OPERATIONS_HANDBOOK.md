# Operations Handbook (RunbookState Legacy Documentation)

## Overview

This handbook expands on the operational conventions expected in RunbookState repositories. Every operator and coding agent is expected to understand service tiering, change-advisory approvals, freeze calendars, rollback verification, and post-incident review expectations.

## Service Tier Definitions

- **Critical (`critical`):** Revenue-impacting or customer-facing core services. Outages directly disrupt active users or financial reconciliation. Every critical service must maintain automated health probes, tested rollback steps, pre-change backups, and server-side dry runs or staged canaries.
- **Standard (`standard`):** Important background workers, batch pipelines, and internal APIs. Still require tested health checks and documented rollbacks, plus CAB approvals for scheduled maintenance.
- **Development (`dev`):** Non-production preview or staging environments. Placeholder commands should still be avoided so teams do not copy broken snippets into production manifests.

## Maintenance Windows and Freeze Calendars

Freeze windows protect high-stakes periods such as fiscal close, holiday peaks, or security migrations. During an active freeze window, routine upgrades wait until the window closes. Emergency hotfixes require an explicit override receipt specifying the approving incident commander, emergency ticket identifier, expiry timestamp, and written justification. Expired receipts are invalid and must never be reused.

## Incident Severity Matrix

- `sev1`: Total production outage or active data integrity risk requiring immediate incident commander mobilization.
- `sev2`: Major degradation or queue saturation with customer impact or SLA burn.
- `sev3`: Localized error spike with automated fallback or workaround available.
- `sev4`: Minor operational anomaly logged for next-business-day follow-up.

## Post-Incident Follow-Up

Every `mitigated` or `resolved` incident must capture a verified root cause, concrete evidence that mitigation restored healthy behavior, and an actionable follow-up linked to a tracked change or backlog item. Timestamps must always be normalized to UTC so cross-region teams can reconstruct exact causality without offset confusion.
