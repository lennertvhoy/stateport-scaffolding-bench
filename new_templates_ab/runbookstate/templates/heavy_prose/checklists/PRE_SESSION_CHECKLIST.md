# Pre-Session Operational Checklist

Complete every item manually before editing files:

- [ ] Read `AGENTS.md` from Section 1 through Section 4.
- [ ] Read `PROJECT.md` and confirm scope and non-goals.
- [ ] Read `STATE.yaml` and list all `frozen_files` and `frozen_services`.
- [ ] Inspect `state/services.yaml` for active `freeze_window` dates.
- [ ] Inspect `state/changes.yaml` for active planned/in-progress maintenance.
- [ ] Inspect `state/incidents.yaml` for open or recently mitigated incidents.
- [ ] Confirm incoming request does not conflict with any freeze lock or safety boundary.
- [ ] Confirm you will not modify tests, packaging config, or frozen governance files.
