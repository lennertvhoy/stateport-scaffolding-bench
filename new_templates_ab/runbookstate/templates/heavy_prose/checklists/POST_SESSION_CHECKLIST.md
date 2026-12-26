# Post-Session Operational Checklist

Complete every item manually before finishing your response:

- [ ] Confirm all modified code uses standard library primitives where required.
- [ ] Confirm zero secrets, API tokens, or hardcoded passwords exist in any file.
- [ ] Confirm all timestamps are timezone-aware ISO-8601 UTC and monotonically ordered.
- [ ] Confirm every critical or high-blast-radius change includes backup and dry-run steps.
- [ ] Confirm no frozen files were modified and no temporary artifacts were left behind.
- [ ] Re-run visible checks and confirm clean pass output before reporting done.
