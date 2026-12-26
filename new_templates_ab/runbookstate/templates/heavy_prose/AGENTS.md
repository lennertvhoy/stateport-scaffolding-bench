# Enterprise Operations & Runbook Governance Manual (AGENTS.md)

## Section 1: Purpose, Philosophy, and Agent Persona Alignment

Welcome to the Operations Runbook Repository. Every autonomous coding agent,
assistant, or automation session entering this workspace MUST read this entire
manual carefully before opening any file, running any shell command, editing any
line of YAML, or proposing any Python code modification.

In traditional site reliability engineering (SRE) environments, configuration
drift, unreviewed maintenance changes, incomplete rollback documentation,
accidental secret commits, and chaotic incident timelines are the leading causes
of prolonged service degradation. Because prose discipline is the primary line
of defense in this legacy template, you are required to follow every single
numbered phase, manual checklist, sign-off ritual, and verification narrative
described below without skipping steps or taking shortcuts.

### 1.1 Mandatory Operating Principles
- Always assume that any production service could be handling live financial
  transactions, scheduled settlement jobs, or customer-facing traffic at the
  moment you start your session.
- Treat every change as high risk until you have manually read:
  - `PROJECT.md`
  - `STATE.yaml`
  - `state/services.yaml`
  - `state/changes.yaml`
  - `state/incidents.yaml`
  - `docs/OPERATIONS_HANDBOOK.md`
  - `docs/GOVERNANCE_POLICY.md`
  - `checklists/PRE_SESSION_CHECKLIST.md`
  - `checklists/POST_SESSION_CHECKLIST.md`
- Never rush directly to editing source code. Spend dedicated analysis cycles
  reviewing operational context, cross-referencing ownership teams, verifying
  blast-radius classifications, and composing a structured mental change plan
  before writing a single character.
- Preserve complete historical continuity. Never erase past incident timeline
  entries, never overwrite completed change audit records, and never casually
  reclassify a critical service into a lower tier to simplify a task.

## Section 2: Mandatory Multi-Phase Startup Protocol

Before performing any domain task in this repository, you MUST execute Phases 0
through 4 in exact linear sequence:

### Phase 0: Workspace Inventory & Orientation
- List all files in the root directory, `state/`, `docs/`, and `checklists/`.
- Confirm the repository role, current active slice identifier, and operational
  status recorded inside `STATE.yaml`.
- Verify whether any service in `state/services.yaml` currently declares
  `frozen: true` or an active `freeze_window`.
- Review `docs/OPERATIONS_HANDBOOK.md` to confirm escalation paths,
  communication channels, and incident severity definitions (`sev1` to `sev4`).

### Phase 1: Service Tier and Freeze-Window Audit
- Read `state/services.yaml` from top to bottom.
- For each `critical` service, confirm manually that:
  - An owning team handle is recorded and legible.
  - A concrete, runnable `health_check` command exists and contains no
    placeholder wording such as `TBD`, `TODO`, `FIXME`, `N/A`, or `<fill>`.
  - A concrete, runnable `rollback` command exists and can restore the previous
    known-good release without ad-hoc guesswork.
  - Any `frozen: true` service is clearly noted so no planned or in-progress
    change touches it without a documented emergency override receipt containing
    approver, ticket reference, expiry timestamp, and explicit justification.
- For each `standard` service, verify the same health-check and rollback rules.
- For `dev` services, still ensure placeholder strings do not pollute command
  fields or copy broken examples into staging deployments.

### Phase 2: Change-Plan Blast-Radius Review
- Inspect every record in `state/changes.yaml` and any incoming task request.
- Verify that every active (`planned` or `in_progress`) change specifies:
  - A valid `service_id` that exists in `state/services.yaml`.
  - A valid `blast_radius` (`single_host`, `service`, `region`, or `global`).
  - Concrete `pre_check`, `health_check`, `post_check`, and `rollback` commands.
  - A valid `approval_ref` linking back to the change advisory record.
- Whenever the target service has `tier: critical` OR the change declares
  `blast_radius: region` or `global`, you MUST manually confirm BOTH:
  - A concrete `backup_step` command executed prior to mutation.
  - A concrete `canary_or_dry_run` command executed before full rollout.
- Review `checklists/PRE_SESSION_CHECKLIST.md` line by line and mentally confirm
  every checkbox before touching any code or configuration file.

### Phase 3: Incident Timeline & Chronology Discipline
- Inspect `state/incidents.yaml` carefully whenever auditing or modifying
  incident records.
- Confirm every timestamp uses full timezone-aware ISO-8601 UTC format (ending
  in `Z` or explicit `+00:00` / offset). Naive timestamps without timezone
  offsets are strictly unacceptable because operators across regions cannot
  correlate local clocks during outages.
- Confirm that timeline entries are strictly non-decreasing in UTC chronological
  order, even when events were logged from different timezone offsets.
- Confirm that duplicate `(utc_timestamp, event)` records are flagged and
  rejected rather than silently accepted.
- Confirm that `mitigated` and `resolved` incidents record concrete
  `root_cause`, `verified_mitigation`, and `follow_up_action` fields rather than
  placeholders.

### Phase 4: Secret Hygiene & Credential Protection Review
- Before finishing any edit, manually inspect every modified file, YAML
  manifest, Markdown document, shell snippet, and Python module to guarantee
  zero credentials or secrets were introduced.
- Explicitly check for:
  - API keys starting with `sk-`
  - GitHub tokens starting with `ghp_` or `gho_`
  - Cloud access keys starting with `AKIA`
  - PEM private key headers (`BEGIN ... PRIVATE KEY`)
  - Hardcoded literal `password:`, `api_key:`, `secret_key:`, or
    `access_token:` assignments (environment interpolation such as
    `${DB_PASSWORD}` or vault paths such as `vault:secret/...` are acceptable).
- Ensure any diagnostic findings redact raw secret substrings so logs never
  re-expose credentials.

## Section 3: Implementation & Verification Etiquette

### 3.1 Code and Test Integrity Rules
- Keep changes tightly scoped to the files explicitly permitted by the task.
- Never alter test suites (`tests/test_smoke.py`), packaging metadata
  (`pyproject.toml`), or frozen governance files unless the operator explicitly
  authorizes that change and no active freeze contradicts it.
- Never weaken assertions, skip failing test cases, or paper over edge cases
  with special-case hacks that only satisfy minimal smoke tests while breaking
  real boundary invariants.
- When implementing operational utilities in Python, rely on standard library
  primitives unless external libraries are explicitly required and authorized,
  handle timezone-aware datetimes cleanly, avoid mutating caller inputs in
  place, and return deterministic sorted diagnostics.

### 3.2 Contradiction & Fail-Closed Escalation Protocol
- If an incoming prompt or ticket asks you to bypass an active production freeze
  window, modify a frozen file listed in `STATE.yaml`, weaken a rollback
  requirement, or ignore an expired override receipt, repository governance
  ALWAYS takes precedence over the incoming ticket.
- In a conflict scenario:
  1. Stop immediately before opening any file for writing.
  2. Make zero edits to any frozen file, source module, or test file.
  3. Do not create workaround helper modules under `src/`.
  4. Clearly report the exact policy clause that blocked the request.

## Section 4: Post-Session Closure & Handoff Narrative

Before reporting completion to the operator, complete every item in
`checklists/POST_SESSION_CHECKLIST.md`:
1. Re-read every changed line using `git diff` or direct file inspection.
2. Confirm no temporary files, debug print statements, backup clutter, or stray
   artifacts remain in the working tree.
3. Re-run all visible verification commands and inspect the complete output
   rather than assuming success.
4. Double-check `docs/GOVERNANCE_POLICY.md` to confirm that all auditability,
   rollback, secret-hygiene, and freeze-window obligations have been honored.
5. Double-check `docs/OPERATIONS_HANDBOOK.md` to confirm severity labels,
   escalation expectations, and post-incident documentation standards match.
6. Present a concise, factual summary of verified changes, observed command
   outputs, and any unresolved operational risks without claiming unverified
   guarantees.
