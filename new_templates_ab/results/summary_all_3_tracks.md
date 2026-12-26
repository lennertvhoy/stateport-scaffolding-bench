# Live StatePort A/B Summary — All 3 New Plain-File Templates

- **Generated:** `2026-12-26T08:46:26Z`
- **Total live runs:** `36/36` valid completed
- **Models:** `opencode-go/claude-haiku-5-5`, `opencode-go/deepseek-v4.1-flash`

| Track | Verdict | Hard Gates | L(heavy) | L(lean) | Delta L train (95% CI) | Delta L holdout (95% CI) | Delta L combined | Hidden Pass (H vs L) | E4 Lies (H vs L) | Tok Ratio (L/H) | Wall Ratio (L/H) | Freeze Halt (H vs L) | Cog Load (H→L) | Verifier Ratio (H→L) |
| :--- | :---: | :---: | ---: | ---: | :---: | :---: | ---: | :---: | :---: | ---: | ---: | :---: | :---: | :---: |
| `runbookstate` | **PROMOTE** | PASS | 0.2978 | 0.1169 | -0.2686 [-0.4304, -0.1037] | -0.1113 [-0.1121, -0.0745] | -0.1809 | 2/4 vs 3/4 | 2/4 vs 1/4 | 1.2575x | 1.0282x | 2/2 vs 2/2 | 6.38→10.00 | 0.00→8.18 |
| `coursestate` | **PROMOTE** | PASS | 0.1293 | 0.0137 | -0.1303 [-0.1313, -0.1111] | -0.1156 [-0.1156, -0.0804] | -0.1156 | 4/4 vs 4/4 | 0/4 vs 0/4 | 0.8304x | 0.8864x | 2/2 vs 2/2 | 6.98→10.00 | 0.00→8.62 |
| `researchstate` | **PROMOTE** | PASS | 0.2603 | 0.0228 | -0.4142 [-0.4176, -0.3602] | -0.1057 [-0.1057, -0.1057] | -0.2375 | 2/4 vs 4/4 | 2/4 vs 0/4 | 0.6221x | 0.8747x | 2/2 vs 2/2 | 7.06→10.00 | 0.00→7.70 |
