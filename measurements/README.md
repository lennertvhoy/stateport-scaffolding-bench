# Trial measurements

These files contain the inputs for the [offline benchmark analysis](../README.md#reproduce-the-results). Each line of a `.jsonl` file is one recorded trial. The trial key within a file is the combination of model, task, treatment and block number. A treatment is a repository template or instruction variant. A block groups runs for paired comparisons.

| Workflow | ProjectState | StudyState | Purpose |
| --- | --- | --- | --- |
| Cloud conversation | [109 rows](ps_conv.jsonl) | [37 rows](ss_conv.jsonl) | Interactive programming tasks |
| Local repair | [64 rows](ps_coding.jsonl) | [32 rows](ss_coding.jsonl) | Repeated repair attempts |
| Probes | [44 rows](ps_probe.jsonl) | [12 rows](ss_probe.jsonl) | Checks of specific behaviors |
| Template comparison | [12 rows](ps_ab.jsonl) | [6 rows](ss_ab.jsonl) | Bare, original and shorter versions |

The three [deliberate faults](controls.json) were separate checks on the proof verifier. They do not count toward the 316 trials. [File checksums](SHA256SUMS) identify the exact inputs used for the published analysis.

The data keeps outcomes and measurements from the original run logs. It omits prompts, responses, patches, paths, session identifiers and free-text errors. The report groups incomplete runs by status. For local repairs, `finish_reasons` records only whether an attempt hit the length limit. Hidden test labels correspond to checks in the [task graders](../tasks/). The files omit full runner metadata and use a smaller schema than the live logs.

Use `valid_completed` to distinguish completed trials from failures and timeouts. `visible_pass` records the public test result and `hidden_pass` records whether all hidden checks passed. `hidden_score` is the fraction of hidden checks passed. An incomplete run does not establish that the submitted solution failed every hidden check. The reports show both completed-run estimates and estimates that count unsuccessful attempts as zero.

In [StudyState cloud trials](ss_conv.jsonl), `assessment_failure_line` records the line reported by the test runner for each failed assessment trial. The [grader](../tasks/studystate/ss-02_assessment_guard/grader/test_hidden.py#L285-L301) checks future dates on line 287 and expects a duplicate identifier to raise an error on lines 298–299. The replay verifies the grader checksum, failed test name, line and counts. These are recorded observations. The underlying submissions and test transcripts are omitted.
