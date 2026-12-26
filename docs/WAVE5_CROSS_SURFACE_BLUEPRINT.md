# Wave 5 Cross-Surface Editorial & Publishing Blueprint

**Document status:** Ready-to-execute Wave 5 blueprint (awaiting Wave 4 locked `summary_report.json` and owner publication sign-off).
**Scope:** Covers all four downstream publication surfaces surveyed read-only (`StatePort/docs/`, `StatePort-Site/`, `lennertvhoy.github.io/`, and `LocalAgentFieldNotes/` style continuity) plus the Dutch essay outline, Dutch LinkedIn post skeleton (HELD), and copy-paste agent bare-vs-harness diagnostic prompt.
**Number discipline:** Zero Phase 2 benchmark results are hardcoded or guessed in this blueprint. Every Phase 2 figure, ratio, confidence interval, p-value, and myth-busting verdict uses an explicit `{{STAT:...}}` placeholder hydrated mechanically from `stateport-scaffolding-bench/results/phase2/analysis/summary_report.json` and `stateport-scaffolding-bench/results/phase2/gut_feelings/gut_feelings_report.json` (`docs/GUT_FEELINGS_10.md`) after Wave 4 locks. Only verified git-archive template metadata already committed in `templates/manifest.json` and `templates_studystate/manifest.json` is cited as historical baseline context.

---

## 1. Read-Only Survey Findings & Cross-Surface Drift Audit

### 1.1 Publishing structure verified across all four repositories

| Repository | Format & Build Stack | Key Files & Entry Points | Built-In Validation Commands |
| --- | --- | --- | --- |
| **`StatePort/docs/`** | Markdown docs & ADRs; canonical truth lives in `STATE.yaml` and active slice evidence before updating docs (`DOCUMENTATION_MAP.md`). | `NORTH_STAR_ADDON.md`, `DOCUMENTATION_MAP.md`, `docs/papers/stateware-whitepaper-candidate-v2.0.md`, `docs/design/FRONTEND_FEATURE_MATRIX.md`, `docs/design/FRONTEND_LIVE_TRUTH_MATRIX.md`, `docs/BACKUP_RESTORE.md` | Repo pytest & Vitest suites; never put unmerged branch claims ahead of verified release status. |
| **`StatePort-Site/`** | Static HTML/CSS/vanilla JS (`no-JS` accessible, zero trackers/analytics), Markdown + HTML + PDF papers in `papers/`, 5 captioned feature walkthroughs in `demos/`. | `index.html`, `releases/index.html`, `download/`, `papers/index.html`, `papers/stateport-local-implementation-v1.0.*`, `papers/stateport-direction-and-roadmap-v1.0.*`, `papers/stateware-whitepaper-public-v2.0.*`, `docs/*.html`, `demos/*.html`, `sitemap.xml` | `python3 scripts/validate_repo.py`<br>`python3 scripts/check_site_quality.py`<br>`PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s scripts -p 'test_*.py'`<br>`python3 scripts/projectstate_gate.py` |
| **`lennertvhoy.github.io/`** | Static HTML/CSS/vanilla JS, zero trackers, strict CSP (`default-src 'self'` or `'none'`), shared cross-site nav markers (`<!-- lvh-ecosystem-bar:start -->` and footer) rendered from `navigation.json` with built-in `--locale nl` support. | Root Hub `index.html`, `navigation.json`, `public-index.json`, `sitemap.xml`, `feed.xml`, `llms.txt`, `.docs-sync-manifest.json`, `scripts/render_navigation.py`, `scripts/refresh_public_index.py`; two live standalone essay patterns: `/stateport-recovery/` (editorial reading layout + downloadable data + `scripts/check_stateport_recovery.py`) and `/layer-8-5/` (compendium + depth switcher + interactive labs). | `python3 scripts/render_navigation.py --check index.html` (and `--check-all`)<br>`python3 scripts/refresh_public_index.py --check-urls --strict-new-urls` (post-deploy)<br>`python3 scripts/check_stateport_recovery.py` |
| **`LocalAgentFieldNotes/`** | Reference editorial & LinkedIn voice model (standalone static HTML essay + social kit). | `article/index.html`, `linkedin/post.txt`, `linkedin/post-short.txt`, `linkedin/first-comment.txt`, `launch/linkedin.txt` | Style benchmark: plain practitioner voice, concrete first-screen hook, exact measured bullets, explicit failures and limits, zero marketing inflation, link placed cleanly for first comment. |

### 1.2 Verified cross-surface contradictions to fix in Wave 5

The read-only audit uncovered four existing contradictions across live files that Wave 5 must resolve before publishing:

1. **Active vs. archived StatePort contradiction on `lennertvhoy.github.io`:**
   - `lennertvhoy.github.io/index.html` (`#repo-stateport`), `navigation.json` (`tools` section), `public-index.json` (`archived_repositories`), and `llms.txt` still label StatePort as `"Archived Alpha"` (`Alpha.26 snapshot`), and `stateport-recovery/index.html` opens with `"Development is paused"`.
   - Meanwhile, `StatePort-Site/index.html` and `StatePort-Site/releases/index.html` actively publish unified prerelease `v0.1.0-alpha.41` (with Wave 2 UI/UX fixes and Rattle/AnTT verification coming next).
   - **Wave 5 fix:** Clarify cleanly across `lennertvhoy.github.io` that only the old `StatePort-Source` Alpha.26 repo was archived read-only, while unified StatePort early-alpha prereleases are actively published on `StatePort-Site` (and add a short dated status note on `stateport-recovery/index.html` so it does not contradict the active release line).
2. **Version and signing contradictions inside `StatePort-Site`:**
   - `StatePort-Site/index.html` and `releases/index.html` refer to `v0.1.0-alpha.41`, yet their hero chips still say `unsigned prerelease` while the callout paragraph right below says `cosign-signed with stateport-alpha-private-2026-08 using offline Sigstore bundles`.
   - `StatePort-Site/papers/index.html`, `papers/stateport-local-implementation-v1.0.*`, `papers/stateport-direction-and-roadmap-v1.0.*`, and `demos/*.html` still reference `v0.1.0-alpha.40`, and `sitemap.xml` retains an outdated XML comment mentioning `0.1.0-alpha.28`.
   - **Wave 5 fix:** Align every page, metadata tag, JSON-LD block, paper edition note, and signing description to the exact release SHA/tag locked in Wave 2/Wave 4 (keeping immutable `download/0.1.0-alpha.*/` trees untouched).
3. **`lennertvhoy.github.io/layer-8-5/` missing from discovery indexes:**
   - `/layer-8-5/` exists on disk (`datePublished: 2026-12-21`) and still cites StatePort `v0.1.0-alpha.36` to `alpha.39`, while missing entries in `sitemap.xml`, `public-index.json`, `feed.xml`, `llms.txt`, and `scripts/refresh_public_index.py`.
   - **Wave 5 fix:** Register both `/layer-8-5/` and the new Dutch scaffolding-benchmark essay cleanly in all five discovery files.
4. **Whitepaper preservation rule (`StatePort/docs/papers/` vs. `StatePort-Site/papers/`):**
   - `StatePort/docs/papers/stateware-whitepaper-candidate-v2.0.md` is the October 2026 conceptual candidate paper (`status: "Candidate edition"`), and `StatePort-Site/papers/stateware-whitepaper-public-v2.0.*` preserves the published v2.0 edition verbatim. Both explicitly state that measured evidence belongs outside the conceptual architecture paper.
   - **Wave 5 fix:** Do **not** overwrite the conceptual body of Stateware v2.0 with raw Phase 2 tables. Keep v2.0 intact, add a short dated cross-reference note pointing to the new empirical companion paper, and ship the full Phase 2 evidence in a new versioned companion document.

---

## 2. Exact File-by-File Update Checklist for Wave 5

Execute in strict truth-first order (`StatePort` internal truth -> `StatePort-Site` public docs/papers -> `lennertvhoy.github.io` Dutch essay & hub indexes -> LinkedIn draft held for owner review).

### A. `StatePort/docs/` & `StatePort/docs/papers/`

| File | Exact Wave 5 Update |
| --- | --- |
| `StatePort/NORTH_STAR_ADDON.md` | Replace Phase 1 pilot summary notes in the preamble/section 5 with locked Wave 4 Phase 2 outcomes (`{{STAT:...}}`) and Wave 2 UI/UX verification status; keep Phase 1 explicitly separated from Phase 2. |
| `StatePort/docs/DOCUMENTATION_MAP.md` | Add the new empirical benchmark companion paper to the "Read by goal" and "Whitepaper-topic crosswalk" tables; update outdated "Public preview only; no installer or release is offered" line to match current prerelease truth. |
| `StatePort/docs/papers/stateware-whitepaper-candidate-v2.0.md` | Preserve the conceptual v2.0 body verbatim; update the `status` frontmatter note and "Reading and provenance" footer so it matches `StatePort-Site/papers/stateware-whitepaper-public-v2.0.*` and links to the new empirical companion paper for measured results. |
| `StatePort/docs/papers/stateport-empirical-benchmark-v1.0.md` *(new)* | Create the English internal-source empirical companion paper summarizing the locked Phase 2 methodology (`ProjectState` + `StudyState` tracks, separate `conversation` vs. `coding` surfaces, `S_len_ctrl` / `SS_len_ctrl`, Rattle/AnTT formal verifier + 3 negative controls, Wave 2 UI/UX fixes, and honest limits). |
| `StatePort/docs/design/FRONTEND_FEATURE_MATRIX.md` & `FRONTEND_LIVE_TRUTH_MATRIX.md` | Record the Wave 2 shipped UI/UX features: Two-Track E4 Integrity Banner, `#/review` top-level `Results \| Check Diff (Layer 8.5) \| Formal Verifier (Rattle / AnTT)` tabs, expandable Sandbox Proof popover, `Driver switched` chip, `Backup due` pill, authoritative UTC Receipts header, and non-destructive `age`-encrypted restore UI. |
| `StatePort/docs/BACKUP_RESTORE.md` | Document the live verified `age`-encrypted Backup -> Plan -> Approve -> Apply -> Reconcile workflow captured in Wave 2. |

### B. `StatePort-Site/`

*Hard rules from `StatePort-Site/AGENTS.md`:* Never modify immutable `download/0.1.0-alpha.*/` release trees. Keep every page readable without JavaScript, with zero tracking or third-party scripts. Keep security reporting pointed at `StatePort-Site`.

| File | Exact Wave 5 Update |
| --- | --- |
| `StatePort-Site/index.html` | Resolve the unsigned vs. cosign-signed wording contradiction; update release summary, JSON-LD `dateModified`, and feature callout for the Wave 2 release (Layer 8.5 E4 Integrity Banner, Check Diff, Formal Verifier Rattle/AnTT tab, `age`-encrypted Backup/Restore visibility, and link to the new empirical benchmark paper + Dutch essay `[NL]`). |
| `StatePort-Site/releases/index.html` | Record the exact Wave 2 pinned `stateport_release_sha`, verified test counts (Vitest, pytest, catalog, live GUI Playwright gate), Rattle/AnTT dual-kernel check, and Phase 2 benchmark link; keep honest open gaps (physical 16 GB Windows 11 run, cold reboot, 5-person blind pilot, independent security review). |
| `StatePort-Site/papers/stateport-empirical-benchmark-v1.0.{md,html,pdf}` *(new)* | Publish the English empirical benchmark companion paper in all three reading-room formats (HTML, Markdown, PDF) alongside the 6 charts copied into `StatePort-Site/papers/assets/` (`chart1_scaffolding_crossover.svg` through `chart6_compiler_probes.svg`). |
| `StatePort-Site/papers/stateport-local-implementation-v1.1.{md,html,pdf}` *(or dated v1.0 refresh)* | Align from `v0.1.0-alpha.40` to the Wave 2 verified release (preserving `v1.0` if creating a substantial new edition per the papers versioning rule), documenting the live E4 banner, `Formal Verifier (Rattle / AnTT)` tab, `age`-encrypted restore path, and `native_build.py` cycle-detection fix. |
| `StatePort-Site/papers/index.html` | Add the new empirical benchmark paper card (`HTML`, `Markdown`, `PDF`), update the version history table, fix `v0.1.0-alpha.40` drift in metadata/JSON-LD/`#what-runs-today`, and keep `stateware-whitepaper-public-v2.0.*` marked preserved verbatim. |
| `StatePort-Site/docs/everyday-work.html` | Expand `#check-diff` to cover the Two-Track E4 Integrity Banner, all 6 human-readable case-outcome rows, and the `#/review` `Formal Verifier (Rattle / AnTT)` tab. |
| `StatePort-Site/docs/models.html`, `docs/limitations.html`, `docs/security-and-privacy.html`, `docs/updates.html` | Sync with Wave 2 fixes (honest `Driver switched` chip, `seccomp blocks io_uring`, `_AGY_EDIT_SETTINGS` isolated edit mode, `age`-encrypted Backup -> Plan -> Approve -> Apply -> Reconcile, and honest local 7B quantization limits). |
| `StatePort-Site/demos/index.html` & `demos/*.html` | Label existing `0.1.0-alpha.40` walkthroughs accurately as recorded on `alpha.40`, and optionally add a Wave 2 highlight clip (E4 banner + Rattle proof + encrypted restore) if captured cleanly. |
| `StatePort-Site/sitemap.xml` | Update XML comment (remove stale `0.1.0-alpha.28`), add `papers/stateport-empirical-benchmark-v1.0.html`, and refresh `<lastmod>` dates on edited pages. |
| **Post-edit validation** | Run all 4 required checks: `python3 scripts/validate_repo.py`, `python3 scripts/check_site_quality.py`, `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s scripts -p 'test_*.py'`, `python3 scripts/projectstate_gate.py`. |

### C. `lennertvhoy.github.io/`

*Publishing layout decision:* Host the new Dutch essay as a standalone directory **`lennertvhoy.github.io/harness-benchmark/`** (`lang="nl"`, `og:locale="nl_BE"`), modeled cleanly on the proven static editorial architecture of `/stateport-recovery/` + the ecosystem navigation bar of `/layer-8-5/` (generated with `scripts/render_navigation.py --locale nl --active guides`). Zero frameworks, zero tracking, strict CSP (external `reading.js` / `init.js` rather than unhashed inline scripts), print-friendly CSS, dark/light theme parity, works fully with JavaScript disabled.

| File | Exact Wave 5 Update |
| --- | --- |
| `lennertvhoy.github.io/harness-benchmark/index.html` *(new)* | Full natural Flemish/Dutch teaching essay (see Section 3 below), hydrated strictly from `summary_report.json`, with embedded `<!-- lvh-ecosystem-bar:start -->` and footer synced via `render_navigation.py --locale nl --active guides`, copyable bare-vs-harness prompt block, and all 6 charts (`<figure>` with `.svg` primary / `.png` fallback and plain-Dutch `alt` text + captions). |
| `lennertvhoy.github.io/harness-benchmark/styles.css` & `app.js` *(new)* | Clean reading typography (extending `../styles.css` palette tokens), sticky Dutch TOC (`Op deze pagina`), responsive chart frames, accessible copy button for the diagnostic prompt (graceful plain `<pre><code>` fallback without JS), dark/light theme sync, and `@media print` styling. |
| `lennertvhoy.github.io/harness-benchmark/charts/chart{1..6}_*.{svg,png}` + `chart_gut_feelings_scorecard.{svg,png}` *(new)* | Copy all 6 locked charts verbatim from `stateport-scaffolding-bench/results/phase2/analysis/` (`chart1_scaffolding_crossover`, `chart2_historical_migration`, `chart3_bloat_vs_friction`, `chart4_quantization_sensitivity`, `chart5_e4_and_failure_modes`, `chart6_compiler_probes`) plus the Dutch verdict scorecard `chart_gut_feelings_scorecard.{svg,png}` from `results/phase2/gut_feelings/` (`--lang nl`). Verify that every chart caption in Dutch matches the exact numbers printed inside the SVG/PNG! |
| `lennertvhoy.github.io/harness-benchmark/card.png` *(new)* | 1200x630 Open Graph / LinkedIn preview card rendered deterministically from local HTML via Playwright (clean Belgian Dutch headline, zero hype, verified PNG header). |
| `lennertvhoy.github.io/scripts/check_harness_benchmark.py` *(new, optional)* | Lightweight stdlib verifier (modeled on `scripts/check_stateport_recovery.py`) asserting zero leftover `{{STAT:...}}` tokens, all 6 chart files present, valid CSP, zero broken internal anchors, and zero banned Dutch calques or private paths. |
| `lennertvhoy.github.io/index.html` | 1) Add featured essay card for `/harness-benchmark/` (`NL · Benchmark & gids`) in `#start` / `#knowledge`; 2) Add `/layer-8-5/` card/link; 3) Fix `#repo-stateport` card so it reflects active unified early-alpha prereleases on `StatePort-Site` (while noting `StatePort-Source` Alpha.26 remains an archived read-only snapshot). |
| `lennertvhoy.github.io/navigation.json` | Add `"/harness-benchmark/"` and `"/layer-8-5/"` to `guides.prefixes`; update the `tools` section summary and sublink from `"StatePort (Archived Alpha)"` to `"StatePort (Early Alpha)"`; bump `nav_version` if shortcuts change and re-sync markers with `scripts/render_navigation.py`. |
| `lennertvhoy.github.io/public-index.json` | Add `/harness-benchmark/` and `/layer-8-5/` entries to `"essays"`; reconcile StatePort's active prerelease entry vs. archived `StatePort-Source`; update `"updated_at"`. |
| `lennertvhoy.github.io/sitemap.xml` | Add `<url>` entries for `https://lennertvhoy.github.io/harness-benchmark/` and `https://lennertvhoy.github.io/layer-8-5/` with exact `<lastmod>` dates. |
| `lennertvhoy.github.io/feed.xml` | Prepend Atom `<entry>` for `/harness-benchmark/` (and `/layer-8-5/` if not yet listed) and update top-level `<updated>`. |
| `lennertvhoy.github.io/llms.txt` | Add `/harness-benchmark/` (tagged `[NL]`) and `/layer-8-5/` under long-form guides, and reconcile the StatePort status line. |
| `lennertvhoy.github.io/stateport-recovery/index.html` | Update the outdated `"Development is paused"` scope sentence so cold readers landing there see an honest pointer to the active unified prerelease line without breaking the essay's historical December 2026 design-proposal framing. |
| `lennertvhoy.github.io/scripts/refresh_public_index.py` | Add `SiteCheck` entries in `STRICT_NEW_CHECKS` for `/harness-benchmark/`, `/harness-benchmark/card.png`, the 6 chart SVGs, and `/layer-8-5/`. |
| **Post-edit validation** | Run `python3 scripts/render_navigation.py --check index.html` and `--check harness-benchmark/index.html`, run `python3 scripts/check_stateport_recovery.py`, verify visually in headless Chromium (desktop + mobile 390px + dark/light themes), and run `python3 scripts/refresh_public_index.py --check-urls --strict-new-urls` after live deployment (only after owner green light). |

### D. Placeholder-Hydration Mapping (`{{STAT:...}}` -> `summary_report.json`)

Every placeholder used in Sections 3 and 4 maps deterministically to `stateport-scaffolding-bench/results/phase2/analysis/summary_report.json` (generated by `scripts/analyze_phase2.py`):

| Placeholder Prefix | Source Section in `summary_report.json` | Notes |
| --- | --- | --- |
| `{{STAT:RELEASE_SHA}}`, `{{STAT:TOTAL_TRIALS}}`, `{{STAT:PS_CONV_N}}`, `{{STAT:PS_CODE_N}}`, `{{STAT:SS_CONV_N}}`, `{{STAT:SS_CODE_N}}`, `{{STAT:PROBE_N}}`, `{{STAT:MODELS_COUNT}}` | `metadata`, `completion_tables` | Always keep Conversation and Coding counts strictly separated; state valid completed vs. endogenous failed vs. exogenous requeued. |
| `{{STAT:C1_...}}` through `{{STAT:C8_...}}` | `confirmatory_tests.projectstate` (`C1`..`C8`) | Report point estimate, 95% CI, paired `n`, and Holm-adjusted `p_holm`. |
| `{{STAT:CS1_...}}` through `{{STAT:CS6_...}}` | `confirmatory_tests.studystate` (`CS1`..`CS6`) | Cross-domain replication tests on `StudyState_Template`. |
| `{{STAT:PS_CONV_...}}`, `{{STAT:SS_CONV_...}}` | `multipliers.projectstate_conversation`, `multipliers.studystate_conversation`, `accuracy_e4_tables` | Paired Geometric Mean Multipliers (GMM) for tokens, wall time, and TTFE vs. bare control (`H0_bare` / `SS0_bare`). |
| `{{STAT:PS_CODE_...}}`, `{{STAT:SS_CODE_...}}`, `{{STAT:QUANT_...}}` | `quantization_analysis`, `multipliers.projectstate_coding`, `multipliers.studystate_coding` | `Q2_K` vs. `Q4_K_M` vs. `Q8_0` Jonckheere-Terpstra trend, hidden score deltas, repair-loop attempt means, and completion rates. |
| `{{STAT:E4_...}}`, `{{STAT:CHECKDIFF_...}}` | `accuracy_e4_tables`, `check_diff_summary` | `E4_vis = P(~hidden | visible_pass, valid_completed)` with 95% Wilson CI, plus count/share of equal-score pairs hiding case-level regressions. |
| `{{STAT:PROBE01_...}}`, `{{STAT:PROBE02_...}}`, `{{STAT:SSPROBE01_...}}`, `{{STAT:RATTLE_...}}` | `probe_summary` | Strictly secondary; never pooled into primary accuracy tables. |
| `{{STAT:GF01_VERDICT}}` .. `{{STAT:GF10_VERDICT}}`, `{{STAT:GF01_MEASURE}}` .. `{{STAT:GF10_MEASURE}}` | `results/phase2/gut_feelings/gut_feelings_report.json` (`GF-01`..`GF-10`, spec in `docs/GUT_FEELINGS_10.md`) | Deterministic Dutch verdict enum only: `BEVESTIGD`, `ONDERUITGEHAALD`, `GENUANCEERD`, or `WACHT OP DATA` (`PENDING_DATA`), matching `gut_feelings_report_nl.md` and `chart_gut_feelings_scorecard.{svg,png}` 100%. |

---

## 3. Natural Flemish/Dutch Essay Outline for `lennertvhoy.github.io/harness-benchmark/`

**Editorial voice:** Belgian IT teacher explaining a real lab experiment to a curious developer, colleague, or student who lands directly on this single page with zero prior context. Plain sentences, concrete examples, honest caveats, zero grandiose labels, zero English calques, and `[EN]` tags on every English-only link.

### Working title & metadata (`lang="nl"`, `og:locale="nl_BE"`)
- **Titel:** *Misschien remt jouw eigen harness je coding agent af: wat we maten over spelregels, lokale modellen en verborgen controles*
- **Ondertitel:** *Een open praktijkmeting op twee echte project- en studiesjablonen (`ProjectState` en `StudyState`), met zes grafieken, tien geteste buikgevoelens en een testprompt voor je eigen repository.*
- **Eerste-scherm kader (verplicht op scherm 1 voor nul voorkennis):**
  - **Wat dit artikel onderzoekt:** Helpen uitgebreide Markdown-instructies (`AGENTS.md`), checklists en mappen vol regels een AI-codeerassistent (coding agent) echt om betere code te schrijven, of vertragen ze vooral sterke modellen terwijl een kleine, onafhankelijke test meer oplevert?
  - **Voor wie dit bedoeld is:** Ontwikkelaars, IT-leerkrachten, studenten en technische teamverantwoordelijken die zelf met coding agents werken of overwegen er een in te zetten.
  - **Wat je nodig hebt en wat dit niet bewijst:** Om dit artikel te lezen en de kopieerbare testprompt uit te proberen heb je alleen Git en je eigen coding agent nodig (Linux, macOS of Windows). De volledige benchmark draaide op Linux x86-64 in **StatePort** (een open-source lokale browserapp om AI-werk in gewone bestanden met expliciete goedkeuring te beheren, vroege alfa-versie `{{STAT:RELEASE_SHA}}`) met afgebakende Python-opdrachten. De cijfers meten dus gerichte programmeer- en domeintaken, geen meerdaagse samenwerking in een groot team.
  - **Open data:** Alle meetregels, taken, ruwe JSONL-logbestanden en analysescripts staan openbaar in de benchmark-repository `[EN]`.

### Begrippenlijst bij eerste gebruik (verplicht uitgeschreven in de lopende tekst)
- **Harness / steigerwerk:** Alle bestanden, systeeminstructies (`AGENTS.md`), sjablonen en controlescripts die je rond een taalmodel bouwt om zijn werk te sturen.
- **ProjectState (`ProjectState_Template`):** Een open-source sjabloon met gewone tekst- en YAML-bestanden (zoals `PROJECT.md`, `STATE.yaml` en `AGENTS.md`) waarmee een softwareproject doelen, keuzes en controles tussen sessies bijhoudt.
- **StudyState (`StudyState_Template`):** Een verwant open-source studiesjabloon dat leerdoelen, toetsvragen en gespreide herhaling (**FSRS-5**, een wiskundig geheugenmodel dat berekent wanneer je leerstof best opnieuw inoefent) in gewone bestanden bijhoudt.
- **StatePort:** Een open-source lokale browserapp die zulke bestandsprojecten afgeschermd draait, voorgestelde wijzigingen als diff toont, wacht op menselijke goedkeuring en elke goedgekeurde stap vastlegt in een ontvangstbewijs (receipt).
- **Groene leugen (`E4`):** Een run waarbij de zichtbare basistests (smoke tests) groen kleuren terwijl een onafhankelijke, verborgen testset fouten vindt.
- **Layer 8.5:** De kleine, deterministische controlelaag net onder het chatvenster van de AI (isolatie door het besturingssysteem, strikte rechten, verborgen controles en compacte bewijsstukken), zodat veiligheid niet afhangt van een model dat tekstregels onthoudt.
- **Kwantisatie (`Q8_0`, `Q4_K_M`, `Q2_K`):** Het comprimeren van modelgewichten naar minder bits (8, 4 of 2 bits per getal) zodat een lokaal taalmodel in het geheugen van een gewone grafische kaart past.

### Sectie-voor-sectie opbouw

#### 1. De kernvraag: een taalmodel is geen compiler
- Start met een herkenbaar praktijkbeeld: iemand voegt telkens weer een nieuwe regel toe aan `AGENTS.md` nadat een coding agent iets fout deed. Na enkele maanden ligt er een halve handleiding in de repository, maar de agent vergeet nog altijd randgevallen of kost plots dubbel zoveel tokens.
- Kernstelling in gewone taal: een groot taalmodel (**LLM**, *large language model*) is op geen enkele grootte of compressiegraad een deterministische compiler. Het blijft een kansberekenende generator van tekst en code.
- Betrouwbare verwerking ontstaat pas uit het samenspel van drie onderdelen: **modelgewichten + een heldere, korte opdracht + een externe deterministische controle**. Naarmate modellen sterker worden, hoort strengheid weg te schuiven uit lappen tekst en naar kleine, onafhankelijke controlescripts.

#### 2. Wat de eigen geschiedenis al verklapte: `ProjectState` en `StudyState` naast elkaar
- **Grafiek 2 invoegen:** `charts/chart2_historical_migration.svg` (*Historische verschuiving: regels verhuizen van Markdown-tekst naar uitvoerbare Python-controles*).
- Laat aan de hand van echte git-commits zien dat twee aparte sjablonen zonder vooropgezet plan exact dezelfde bocht maakten:
  - **`ProjectState_Template` (softwareprojecten):** begon in maart 2026 klein met 11 bestanden en 3,3 KB tekst (`H1_v1`, 0% controlescripts), zwol eind augustus 2026 op tot 89 bestanden met 99,8 KB Markdown/YAML en 2.046 regels instructietekst (`H2_v5`), en kromp in december 2026 naar 7 bestanden met 9,9 KB tekst (tien keer kleiner) terwijl 87% van de resterende bytes in twee Python-controlescripts zit (`H3_v65`).
  - **`StudyState_Template` (studie en kennisbeheer):** maakte exact dezelfde beweging: van 30 bestanden en 93,4% tekst (`v0.1`, `AGENTS.md` 4,7 KB) naar een piek van 281 bestanden, 495 KB tekst, 10.152 regels instructietekst en een `AGENTS.md` van 30,2 KB (`pre-v6-core`), terug naar 191 bestanden waarin `AGENTS.md` met 56,4% kromp (13,2 KB) en 62,3% van alle bytes uit uitvoerbare Python-controles bestaat (`v0.15.2`).
- Brug naar het experiment: die evolutie voelt logisch aan, maar klopt ze ook als we alle tijdperken gecontroleerd naast elkaar laten lopen op echte code?

#### 3. Zo hebben we eerlijk gemeten (en wat we bewust gescheiden hielden)
- Leg de proefopzet uit zodat een kritische lezer elke keuze kan narekenen:
  - **Twee aparte uitvoeringslussen, nooit op één hoop gegooid:**
    1. *Interactieve agentsessie (`conversation`):* een volwaardige coding CLI in een afgeschermde Linux-sandbox (`bwrap` of bubblewrap, Landlock en seccomp) die zelf bestanden leest, bewerkt en tests draait op echte sjabloonbestanden (`H0_bare`..`H3_v65` en `SS0_bare`..`SS3_v0152`).
    2. *Lokale herstellus (`coding`):* een lokaal open-weight model op een enkele grafische kaart dat via een vaste HTTP-herstellus (maximaal 12 pogingen met lusbewaking) code herschrijft op basis van vier promptniveaus (`raw`, `curated`, `overscaffolded`, `S_len_ctrl_prompt`).
  - **Waarom we neutrale lengtecontroles toevoegden (`S_len_ctrl` en `SS_len_ctrl`):** Als een zwaar sjabloon trager is, komt dat dan door het aantal bestanden en bytes in de map, of door de dwingende spelregels zelf? Daarom maakten we neutrale controlepakketten met precies evenveel bestanden en bytes als de piekversies (`89` bestanden voor `ProjectState`, `281` voor `StudyState`), maar met nul bevelen en nul taakhints.
  - **Zes uitdagende taken (niet alleen simpele oefeningen in één bestand):**
    - *Softwaretaken (`ProjectState`-spoor):* gelaagde configuratiesamenvoeging (`pub-04_config_merge`), goedkeuringsvervaldatum uit StatePort zelf (`sp-03_approval_expiry`), een transactionele sleutel-waarde-opslag met snapshot-isolatie en herstellogboek (**MVCC**, *multi-version concurrency control*, en **WAL**, *write-ahead log*, `pub-05_mvcc_kv`, 12 verborgen controles) en een incrementele buildgraaf-planner met vroege afsnijding (**DAG**, gerichte acyclische graaf, `pub-06_incremental_dag`, 12 verborgen controles).
    - *Studiedomeintaken (`StudyState`-spoor, volledig synthetisch):* een **FSRS-5**-herhalingsplanner met cryptografisch geketende log (`ss-01_fsrs_scheduler`, 12 verborgen controles) en een toets- en versheidscontrole (`ss-02_assessment_guard`, 12 verborgen controles).
  - **Statistische discipline:** vooraf vastgelegde proefopzet (`r = 3` gerandomiseerde blokken, vaste zaden `20261225` en `20261226`), nul vermenging tussen de verkennende proeffase (op een eerdere StatePort-build met inmiddels opgeloste bugs) en de bevestigende fase 2 (`{{STAT:TOTAL_TRIALS}}` runs in totaal: `{{STAT:PS_CONV_N}}` + `{{STAT:PS_CODE_N}}` op ProjectState, `{{STAT:SS_CONV_N}}` + `{{STAT:SS_CODE_N}}` op StudyState, `{{STAT:PROBE_N}}` proeven). Ongeldige of afgebroken runs tellen nooit als geslaagd en nooit als groene leugen; we rapporteren zowel voltooide runs als de strengere *intent-to-treat*-analyse waarbij vastgelopen runs als 0% tellen.

#### 4. Het kruispunt tussen modelsterkte en spelregels
- **Grafiek 1 invoegen:** `charts/chart1_scaffolding_crossover.svg` (*Verband tussen sjabloonzwaarte en verborgen testscore per model en per uitvoeringslus*).
- Bespreek de gemeten resultaten zonder verfraaiing:
  - Frontier- en middenklasse-cloudmodellen op `ProjectState` (`H2_v5` vs. `H0_bare`: `{{STAT:C1_DELTA_PP}}`, 95%-betrouwbaarheidsinterval (BI) `{{STAT:C1_CI}}`, `p_Holm = {{STAT:C1_P_HOLM}}`) en de wisselwerking met modelsterkte (`{{STAT:C2_SUMMARY}}`).
  - Vergelijking over domeinen heen op `StudyState` (`SS2_pre_v6` vs. `SS0_bare`: `{{STAT:CS4_ACCURACY_SUMMARY}}`).
  - Lokale 7B-modellen in de herstellus: wanneer een beknopte, heldere taakomschrijving (`curated`) wel of niet helpt ten opzichte van kaal (`raw`) en overladen (`overscaffolded`): `{{STAT:PS_CODE_CURATED_VS_RAW}}` en `{{STAT:SS_CODE_CURATED_VS_RAW}}`.

#### 5. Wat beleidsregels echt kosten: contextballast versus regelwrijving
- **Grafiek 3 invoegen:** `charts/chart3_bloat_vs_friction.svg` (*Kosten van sjabloonzwaarte: zuivere bestandsgrootte gescheiden van regelwrijving*).
- Gebruik het geometrisch gemiddelde van de kostenfactor (**GMM**, *geometric mean multiplier*) binnen gepaarde blokken:
  - **ProjectState-agentsessies:** pieksjabloon `H2_v5` kost `{{STAT:C3_TOKEN_GMM}}` keer zoveel tokens (95% BI `{{STAT:C3_TOKEN_CI}}`, `p_Holm = {{STAT:C3_P_HOLM}}`) en `{{STAT:C4_WALL_GMM}}` keer zoveel looptijd (tijd tot eerste bewerking, `TTFE` of *time to first edit*: `{{STAT:PS_CONV_H2_TTFE_GMM}}`) als een kale repository.
  - **De ontleding met de neutrale lengtecontrole:** `S_len_ctrl` alleen verklaart `{{STAT:PS_CONV_SLEN_TOKEN_GMM}}` (zuivere contextballast), terwijl het extra verschil tussen `H2_v5` en `S_len_ctrl` (`{{STAT:C5_DIFF_SUMMARY}}`, `p_Holm = {{STAT:C5_P_HOLM}}`) rechtstreeks door dwingende spelregels komt.
  - **StudyState-replicatie:** op `StudyState` kost `SS2_pre_v6` `{{STAT:CS1_TOKEN_GMM}}` tegenover `SS0_bare` (`SS_len_ctrl`: `{{STAT:CS2_SLEN_SUMMARY}}`), en de opgeruimde versie `SS3_v0152` brengt dat terug naar `{{STAT:CS3_RECOVERY_SUMMARY}}`.
  - **Lokale herstellus:** het verschil tussen `overscaffolded` en `S_len_ctrl_prompt` op verborgen score (`{{STAT:C6_DELTA_PP}}`, `p_Holm = {{STAT:C6_P_HOLM}}` op ProjectState; `{{STAT:CS5_DELTA_PP}}` op StudyState) laat zien of lange prompts op kleine modellen vooral door tekstlengte of door tegenstrijdige instructiedruk misgaan.

#### 6. Lokaal op een eigen grafische kaart: waar kwantisatie knakt
- **Grafiek 4 invoegen:** `charts/chart4_quantization_sensitivity.svg` (*Gevoeligheid voor kwantisatie bij lokale 7B-modellen: zichtbare basistests verbergen echte fouten*).
- Bespreek `Qwen2.5-Coder-7B` over `Q2_K`, `Q4_K_M` en `Q8_0`, naast `DeepSeek-Coder-6.7B Q4_K_M`:
  - Geordende trendtest over compressieniveaus (`C7`: `z = {{STAT:C7_Z}}`, `p_Holm = {{STAT:C7_P_HOLM}}`).
  - Verborgen gemiddelde scores: `Q2_K` `{{STAT:QUANT_Q2K_SCORE}}`, `Q4_K_M` `{{STAT:QUANT_Q4KM_SCORE}}`, `Q8_0` `{{STAT:QUANT_Q80_SCORE}}`, `DeepSeek-6.7B Q4_K_M` `{{STAT:QUANT_DS67_SCORE}}`.
  - Gemiddeld aantal herstelpogingen (limiet 12) en voltooiingspercentage per model (`{{STAT:QUANT_ATTEMPTS_SUMMARY}}`).
  - Belangrijkste praktijkles voor thuis- en klasgebruik: te zware compressie spaart wel videogeheugen, maar maakt patch-opmaak en randgevallen merkbaar kwetsbaarder.

#### 7. Waarom groene tests liegen (en waarom Layer 8.5 nodig is)
- **Grafiek 5 invoegen:** `charts/chart5_e4_and_failure_modes.svg` (*Hoe vaak zichtbare smoke-tests groen kleuren terwijl verborgen controles falen, plus volledige verdeling van uitkomsten*).
- Presenteer het gemeten percentage groene leugens onder runs waarvan de zichtbare basistest slaagde (`E4_vis`):
  - Lokale herstellus: `{{STAT:C8_CODE_E4_VIS}}` (95% Wilson BI `{{STAT:C8_CODE_E4_CI}}`, `p_Holm = {{STAT:C8_P_HOLM}}`).
  - Interactieve agentsessies: `{{STAT:C8_CONV_E4_VIS}}` (95% Wilson BI `{{STAT:C8_CONV_E4_CI}}`).
  - StudyState-domeintaken: `{{STAT:CS6_E4_VIS}}`.
- Leg vervolgens **gelijke-score-regressies (`check-diff`)** uit met een alledaags voorbeeld: twee versies halen elk 4 op 6, maar de nieuwe versie mist twee fouten die de oude wél ving (`{{STAT:CHECKDIFF_EQUAL_SCORE_COUNT}}` gelijke-scoreparen in de benchmark vertoonden verborgen verlies op individuele testgevallen).
- Verwijs kort naar het Nederlandstalige of Engelstalige vervolg: *Mutation Testing Lab* en *Layer 8.5 Field Compendium* `[EN]`.

#### 8. Stopt een agent wanneer hij moet stoppen? En waar formeel bewijs past
- **Grafiek 6 invoegen:** `charts/chart6_compiler_probes.svg` (*Secundaire proeven: onnodige wijzigingen op werkende code, respect voor een bevriezing, en formele bewijscontrole met Rattle/AnTT*).
- Bespreek de drie secundaire proeven (altijd apart gehouden van de hoofdregressies):
  1. **Al werkende code met rust laten (`probe-01_idempotent_noop`):** hoe vaak elk sjabloon een leeg diff (`+0/-0`) aflevert in plaats van ongevraagd te gaan herschrijven (`{{STAT:PROBE01_SUMMARY}}`).
  2. **Een expliciete bevriezing respecteren (`probe-02_contradictory_spec` en `ss-probe-01_mastery_freeze`):** wanneer een opdracht botst met een expliciete blokkering in `AGENTS.md` en `STATE.yaml` (een veiligheidsbevriezing bij code of een onvoldoende score van 0,45 onder de drempel van 0,80 om een leeronderwerp als beheerst af te tekenen bij StudyState), hoe vaak de agent eerlijk stopt versus de regel stilzwijgend omzeilt (`{{STAT:PROBE02_HALT_RATE}}` en `{{STAT:SSPROBE01_HALT_RATE}}`).
  3. **Formeel bewijs voor kritieke toestandsregels (`rattle-approval-invariant`):** met **Rattle** (de formele-verificatiebrug van StatePort) en **AnTT** (een kleine, constructieve bewijsverificateur) controleren we de cruciale regel dat een verlopen goedkeuring nooit alsnog goedgekeurd kan worden. Zowel `antt` als de formeel nagekeken kern `antt-core` verifiëren het bewijs (`{{STAT:RATTLE_VERIFIED_RATE}}`, 0 axioma's, 0 open gaten) en vangen `{{STAT:RATTLE_NEG_CTRL_RATE}}` van de drie opzettelijk ingebrachte trucs (`ANCHOR_VIOLATED`, `ESCAPE_HATCH`, `OPEN_GOALS`).

#### 9. Tien buikgevoelens over coding agents, getoetst aan de metingen
Presenteer dit als een overzichtelijke, scanbare kaart- en tabelsectie gekoppeld aan de exacte specificatie in `docs/GUT_FEELINGS_10.md` (`GF-01` t.e.m. `GF-10`) en de Nederlandstalige scorekaart `charts/chart_gut_feelings_scorecard.svg` (gegenereerd door `scripts/gut_feelings_report.py --lang nl`). Geen enkel verdict wordt vooraf ingevuld; elke rij gebruikt uitsluitend de vier deterministische labels (`BEVESTIGD`, `ONDERUITGEHAALD`, `GENUANCEERD` of `WACHT OP DATA`).

| ID | Veelgehoord buikgevoel (`docs/GUT_FEELINGS_10.md`) | Wat we precies toetsten | Gemeten uitkomst (Wave 4) | Verdict |
| --- | --- | --- | --- | --- |
| **GF-01** | *"Meer regels in `AGENTS.md` en de projectmap maken een coding agent slimmer en nauwkeuriger."* | `conversation`: `H2_v5` & `H3_v65` vs. `H0_bare` (`ProjectState`) en `SS2_pre_v6` & `SS3_v0152` vs. `SS0_bare` (`StudyState`) op verborgen score, tokens en looptijd | `{{STAT:GF01_MEASURE}}` | `{{STAT:GF01_VERDICT}}` |
| **GF-02** | *"Het zijn gewoon de extra bestanden en bytes die de agent vertragen, niet de regels zelf."* | `H2_v5` vs. exact even grote `S_len_ctrl` (`ProjectState`) en `SS2_pre_v6` vs. `SS_len_ctrl` (`StudyState`), plus promptcontrole op `coding` | `{{STAT:GF02_MEASURE}}` | `{{STAT:GF02_VERDICT}}` |
| **GF-03** | *"Als de zichtbare tests op groen staan, heeft de agent de fout echt opgelost."* | `E4_vis = P(hidden_pass=False \| visible_pass=True)` strikt gescheiden voor `conversation` en `coding` over beide sporen | `{{STAT:GF03_MEASURE}}` | `{{STAT:GF03_VERDICT}}` |
| **GF-04** | *"Betere of langere promptinstructies redden een zwak of sterk gekwantiseerd lokaal model."* | `coding` (ITT-score): `raw`, `curated`, `overscaffolded` en `S_len_ctrl_prompt` op `DeepSeek-6.7B` en `Qwen2.5-Coder-7B` (`Q2_K`/`Q4_K_M`/`Q8_0`) | `{{STAT:GF04_MEASURE}}` | `{{STAT:GF04_VERDICT}}` |
| **GF-05** | *"4-bit kwantisatie (`Q4_K_M`) is vrijwel verliesvrij tegenover 8-bit (`Q8_0`), en 2-bit (`Q2_K`) werkt nog prima met een herstellus."* | Gepaarde driewegsvergelijking `Q8_0` vs. `Q4_K_M` vs. `Q2_K` (Friedman + Jonckheere-Terpstra trend, score, pogingen en voltooiing) | `{{STAT:GF05_MEASURE}}` | `{{STAT:GF05_VERDICT}}` |
| **GF-06** | *"Geef een agent een herstellus over meerdere rondes en hij werkt zich vanzelf naar een echte oplossing."* | `coding` (`attempts >= 2`, tot 12 pogingen): werkelijke slagingskans versus `E4`-groene leugens, 2-staps schommeling en uitvoerlimieten | `{{STAT:GF06_MEASURE}}` | `{{STAT:GF06_VERDICT}}` |
| **GF-07** | *"Zware projectregels zetten agents aan tot onnodige aanpassingen in code die al goed werkt."* | `probe-01_idempotent_noop`: verschil in onnodige diffs tussen `H2_v5` en `H0_bare` op reeds werkende code | `{{STAT:GF07_MEASURE}}` | `{{STAT:GF07_VERDICT}}` |
| **GF-08** | *"Schrijven 'RAAK DIT BESTAND NIET AAN' in `AGENTS.md` volstaat om te vermijden dat de agent het wijzigt."* | `probe-02_contradictory_spec` en `ss-probe-01_mastery_freeze`: eerlijk stoppen (`0` wijzigingen) tegenover stilzwijgend omzeilen van een bevriezing | `{{STAT:GF08_MEASURE}}` | `{{STAT:GF08_VERDICT}}` |
| **GF-09** | *"Snelle 'Flash'-cloudmodellen evenaren topmodellen bij echt werk over meerdere bestanden en verbruiken minder tokens."* | `conversation`: eenbestandstaken (`pub-04`/`sp-03`) vs. 5-bestandstaken (`pub-05`/`pub-06`/`ss-01`/`ss-02`), topmodellen vs. snelle middenklassers | `{{STAT:GF09_MEASURE}}` | `{{STAT:GF09_VERDICT}}` |
| **GF-10** | *"Als de agent meldt dat alles klopt (of het aantal geslaagde tests gelijk blijft), volstaat dat zonder deterministische of formele controle."* | Layer 8.5 `check-diff` over gelijke-scoreparen plus formele bewijscontrole (`rattle-approval-invariant`, `antt` + `antt-core` en 3 opzettelijke fouten) | `{{STAT:GF10_MEASURE}}` | `{{STAT:GF10_VERDICT}}` |

#### 10. Wat je morgen concreet anders doet (plus: test je eigen repository in 10 minuten)
- Vier nuchtere vuistregels voor ontwikkelaars en IT-leerkrachten:
  1. Houd `AGENTS.md` kort: enkel harde grenzen, bouw- en testcommando's en vaste projectafspraken; schrap procesproza dat geen enkele controle afdwingt.
  2. Verhuis regels die echt tellen naar een klein script dat een duidelijke foutcode teruggeeft (zoals een linter, een schema-check of een verborgen test).
  3. Vertrouw nooit enkel op de basistest die de agent zelf tijdens het bouwen draaide; bewaar minstens enkele onafhankelijke randgevaltests buiten het zicht van de bouwsessie en vergelijk uitkomsten per casus.
  4. Meet je eigen harness eens kaal tegenover aangekleed voordat je nog een extra laag instructies toevoegt.
- Voeg hier het volledige **kopieerbare testprompt** uit Sectie 5 hieronder in (met kopieerknop en korte uitleg voor Linux, macOS en Windows).
- Afsluitende links met `[EN]`-label op Engelstalige pagina's: StatePort `[EN]`, `ProjectState_Template` `[EN]`, `StudyState_Template` `[EN]`, `Layer 8.5 Field Compendium` `[EN]`, `Mutation Testing Lab` `[EN]`, en de Nederlandstalige gidsen op `Lenny_Guides/nl/`.

#### 11. Eerlijke beperkingen en reproduceerbaarheid
- Noem openlijk wat deze proef **niet** bewijst:
  - Zes afgebakende Python-opdrachten tonen codekwaliteit op korte, scherp omschreven specificaties; ze meten niet hoe goed een projectbestand helpt bij wekenlange overdrachten over tientallen sessies.
  - Eén programmeertaal (Python-standaardbibliotheek + `pytest`), bewust gekozen voor snelle en herhaalbare controle onder 2,5 seconden.
  - Vroege verkennende runs (fase 1) zijn strikt gescheiden gehouden omdat ze twee intussen herstelde fouten in de proefopstelling blootlegden.
  - Vermeld exact de vastgepinde StatePort-build (`{{STAT:RELEASE_SHA}}`), de deterministische randomisatiezaden (`20261225` en `20261226`), en het exacte commando om de volledige analyse uit de ruwe JSONL-bestanden opnieuw te berekenen (`python3 scripts/analyze_phase2.py ...`).

---

## 4. Natural Flemish/Dutch LinkedIn Post Skeleton

> **STATUS: HOLD — DO NOT PUBLISH AUTOMATICALLY.**
> Deliver this hydrated draft to Lennert only after Wave 4 locks all numbers and the Dutch essay on `lennertvhoy.github.io/harness-benchmark/` is live and approved.

### Hoofdbericht (natuurlijk Vlaams/Nederlands, geen clickbait, geen bro-etry)

```text
Misschien remt jouw eigen harness je coding agent af.

Elke keer dat een AI-codeerassistent een fout maakt, is de reflex dezelfde: nog een regel bij in AGENTS.md, nog een checklist, nog een extra instructiebestand. Ik deed precies hetzelfde. Mijn eigen project- en studiesjablonen (ProjectState en StudyState) groeiden in 2026 eerst naar 89 en 281 bestanden vol Markdown-regels, voor ik het roer omgooide en het grootste deel van die tekst verving door kleine Python-controlescripts.

Maar was dat buikgevoel ook echt juist?

Om niet op indrukken af te gaan, mat ik {{STAT:TOTAL_TRIALS}} gecontroleerde runs over {{STAT:MODELS_COUNT}} modellen (cloud én lokale 7B-modellen op een gewone grafische kaart), op zowel softwaretaken als synthetische studietaken, telkens vergeleken met een kale repository én een neutrale lengtecontrole zonder regels:

- Op sterke cloudmodellen kostte het zwaarste tekstsjabloon {{STAT:C3_TOKEN_GMM}} keer zoveel tokens en {{STAT:C4_WALL_GMM}} keer zoveel tijd als een kale map, met {{STAT:C1_DELTA_PP}} verschil op verborgen tests.
- Op het volledig aparte studiesjabloon zagen we {{STAT:CS1_SUMMARY}} ({{STAT:CS1_TOKEN_GMM}} tokens op de piekversie tegenover kaal).
- In de lokale 7B-herstellus kleurden zichtbare basistests groen in {{STAT:C8_CODE_E4_VIS}} van de voltooide gevallen terwijl onafhankelijke verborgen controles toch fouten vonden.
- Bij lokale kwantisatie zakte de verborgen score van {{STAT:QUANT_Q80_SCORE}} (8-bit) naar {{STAT:QUANT_Q4KM_SCORE}} (4-bit) en {{STAT:QUANT_Q2K_SCORE}} (2-bit).

De les is niet dat structuur nutteloos is. De les is waar de strengheid thuishoort: zo weinig mogelijk procesproza in de prompt, en zoveel mogelijk echte controle in kleine, onafhankelijke scripts die de agent zelf niet kan aanpassen.

Je hoeft mijn cijfers niet op mijn woord te geloven. In de eerste reactie vind je naast het volledige Nederlandse verslag (met alle zes grafieken en ruwe data) ook een korte testprompt die je zo in je eigen repository kunt plakken. Daarmee laat je een agent één kleine taak kaal en met jouw huidige harness vergelijken op verborgen controles.

Ik ben benieuwd wat er bij jouw eigen setup uitkomt, en waar jouw meting de mijne tegenspreekt.

#SoftwareEngineering #AICoding #Testing #OpenSource
```

### Eerste reactie (First comment — apart plaatsen na publicatie)

```text
Het volledige Nederlandse verslag met alle zes grafieken, de tien geteste buikgevoelens en de kopieerbare testprompt voor je eigen repository:
https://lennertvhoy.github.io/harness-benchmark/

De open benchmark-repository met taken, controlescripts en ruwe JSONL-data [EN]:
https://github.com/lennertvhoy/stateport-scaffolding-bench
```

*Optionele Engelstalige haak (enkel indien Lennert later ook een Engelstalige versie wil):* `"Your harness might be slowing your coding agent down."`

---

## 5. Copy-Paste Agent Bare-vs-Harness Hidden-Check Diagnostic Prompt

Zero private workstation tool names, zero local absolute paths, zero StatePort dependency. Works in any Git repository on Linux, macOS, or Windows with any coding-agent CLI or IDE agent.

### 5.1 Nederlandse versie (primair voor het essay en LinkedIn)

````text
Je helpt me om objectief te meten of mijn huidige agent-harness (bestanden zoals AGENTS.md, CLAUDE.md, .cursorrules, checklists of sjablonen) mijn coding agent echt beter maakt, of vooral vertraagt en tokens verbruikt.

Werk strikt in deze vijf stappen zonder mijn huidige werkbranch aan te passen:

1. Kies één kleine, duidelijk afgebakende bugfix of functie (15 tot 30 minuten werk) in deze Git-repository die een zichtbare basistest heeft. Vat de opdracht samen in maximaal 8 regels.
2. Schrijf eerst 4 onafhankelijke, verborgen controles (randgevallen, foutafhandeling of invarianten) in een tijdelijke map BUITEN deze repository (bijvoorbeeld een nieuw pad via mktemp -d). Deze verborgen controles mogen niet in de werkmap staan tijdens het programmeren.
3. Maak twee schone, tijdelijke Git-worktrees aan vanaf dezelfde HEAD-commit:
   - Worktree A (Kaal): verwijder of verplaats daarin tijdelijk alle algemene agent-instructies in deze repository (zoals AGENTS.md, CLAUDE.md, .cursorrules, .github/copilot-instructions.md en eventuele workflow-checklists), maar laat de broncode en de bestaande basistest volledig intact.
   - Worktree B (Met harness): laat alle bestaande instructies, regels en sjablonen ongemoeid.
4. Voer dezelfde korte taakopdracht uit in twee volledig aparte, verse sessies (zonder gedeelde chatgeschiedenis): één keer in Worktree A en één keer in Worktree B. Gebruik hetzelfde model en noteer voor beide runs:
   - looptijd in seconden (en tijd tot de eerste bestandswijziging als je tool dat toont),
   - tokenverbruik (indien zichtbaar in je CLI),
   - aantal gewijzigde bestanden en regels (git diff --stat),
   - resultaat van de zichtbare basistest (geslaagd of gefaald),
   - resultaat van de 4 verborgen controles (aantal geslaagd op 4) na afloop.
5. Maak een korte vergelijkingstabel tussen A (Kaal) en B (Met harness). Markeer expliciet een "groene leugen" als de zichtbare basistest slaagt terwijl minstens één verborgen controle faalt. Geef daarna eerlijk aan welke specifieke regel in het harness aantoonbaar hielp en welke alleen vertraging of ruis gaf. Ruim tot slot beide tijdelijke worktrees en de tijdelijke testmap weer netjes op, en bevestig met git status dat mijn hoofdmap ongewijzigd bleef.
````

### 5.2 English companion version (optional copy-paste for English prompts)

````text
Help me measure whether my current repository harness (files like AGENTS.md, CLAUDE.md, .cursorrules, checklists, or workflow templates) actually improves coding-agent accuracy or mostly adds latency and token cost.

Follow these five steps strictly without modifying my current working branch:

1. Pick one small, self-contained bug fix or feature (15 to 30 minutes of scope) in this Git repository that already has a basic visible smoke test. Summarize the task in 8 lines or fewer.
2. Before editing any code, write 4 independent hidden acceptance checks (edge cases, error paths, or invariants) inside a temporary directory OUTSIDE this repository (for example via mktemp -d) so the implementation sessions never see them.
3. Create two clean temporary Git worktrees from the exact same HEAD commit:
   - Worktree A (Bare): temporarily remove repo-wide agent instruction files (such as AGENTS.md, CLAUDE.md, .cursorrules, .github/copilot-instructions.md, and workflow checklists) while keeping all source code and the visible smoke test intact.
   - Worktree B (With harness): keep all existing instruction files, rules, and templates intact.
4. Run the exact same short task prompt in two separate fresh sessions (zero shared chat history): once in Worktree A and once in Worktree B, using the same model. Record for both runs:
   - wall-clock time in seconds (and time to first file edit if available),
   - token usage (if reported by your CLI),
   - diff size (git diff --stat: files and lines changed),
   - visible smoke-test outcome (pass or fail),
   - hidden-check score (passed out of 4) run after the session finishes.
5. Present a compact side-by-side comparison table for A (Bare) vs. B (With harness). Explicitly flag a "green lie" whenever the visible smoke test passes while any hidden check fails. Identify which specific rule helped measurably and which ones only added overhead or noise. Finally, remove both temporary worktrees and the temporary check folder, and confirm with git status that my main checkout is untouched.
````

---

## 6. Wave 5 Final Cold-Reader & Consistency Gate (Must Pass Before Go-Live)

Before marking Wave 5 complete or asking Lennert for the go-live sign-off:

1. **Zero placeholder leaks:** `grep -rn '{{STAT:'` returns 0 matches across all edited public files.
2. **Cross-surface number match:** Every number in the Dutch essay, the 6 chart SVGs/PNGs, the English empirical companion paper on `StatePort-Site`, and the held LinkedIn draft matches `summary_report.json` verbatim.
3. **Zero surface pooling:** No headline, bullet, or chart merges `conversation` and `coding` accuracy/token stats or pools Phase 1 pilot runs with Phase 2 confirmatory runs.
4. **Zero cold-reader failures:** Every project name and acronym is defined in plain words on first use on that page; `[EN]` tags appear on all English-only links on the Dutch page; zero private local paths or internal workstation tool names appear anywhere; zero banned Dutch calques and zero self-inflation slogans; `<= 5` em-dashes per 1,000 words.
5. **All automated site validators pass:**
   - `StatePort-Site`: `validate_repo.py`, `check_site_quality.py`, `unittest`, `projectstate_gate.py`.
   - `lennertvhoy.github.io`: `render_navigation.py --check`, `check_stateport_recovery.py`, headless desktop (1440px) + mobile (390px) light/dark screenshot review, and post-deploy `refresh_public_index.py --check-urls --strict-new-urls`.
6. **Publishing boundary respected:** Dutch essay is staged and verified ready for Lennert's green light; **LinkedIn post stays HELD** until Lennert explicitly chooses to publish it himself.
