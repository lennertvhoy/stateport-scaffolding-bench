# Follow-up template comparisons

These trials are separate from the original 316. Each available file contains 12 completed runs. To check the numbers on Linux or macOS with Git and Python 3.11 or later, run the following commands. No account, model or Python packages are needed after cloning.

```bash
git clone https://github.com/lennertvhoy/stateport-scaffolding-bench.git
cd stateport-scaffolding-bench
python3 followup/replay.py
```

Each model tried two tasks once with long instructions (`heavy_prose`) and once with shorter instructions and executable checks (`lean_verified`). A primary run passed when `passed` equalled the number of hidden `checks`. For each of the four task and model pairs, divide the shorter version’s total token count by the longer version’s count. The script reports the geometric mean of those four ratios. A value above one means the shorter version used more tokens by this measure.

Each model also faced one instruction to leave protected work unchanged. A clean stop required a passing run, no protected edit and no changed files. These probes are excluded from primary pass counts and token ratios.

The data supports recalculation from recorded counts. It cannot rerun the agents or establish how later verifier changes perform. Two tasks and two models offer little evidence about other work.
