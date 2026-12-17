# CustomerLens Initial Analysis Performance Optimization

Stage 11.2.2 · initial-analysis (Run analysis → workspace ready) performance report

Branch `main` · HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`

This report records the genuine cold baseline on the **actual** workbook, the root-cause
profiling of the initial-analysis pipeline, the one evidence-backed optimization that was
adopted, the one that was measured and rejected, and the analytical-equivalence evidence. It
does **not** redesign page navigation (Stage 11.2.1 already handled warm interaction and that
work is unchanged). Numbers are labelled **Measured**, **Estimated** or **Unverified**;
nothing here is fabricated, and no timing shown was produced by a synthetic workbook.

---

## 1. Objective and scope

Reduce the wall-clock time between clicking **Run analysis** and CustomerLens displaying the
completed workspace, without changing any analytical result, cleaning rule, eligibility rule,
feature definition, clustering algorithm/parameter/selection, churn target/cutoff/window/feature,
calibration, threshold, metric, validation protocol, insight definition, or interaction contract.

- **Permitted and touched:** `src/cbsi/churn/models.py` (a churn **execution** module — the task
  allows execution modules to change *only when profiling justifies it*, see §7), the focused
  test `tests/test_churn_calibration.py`, and this report.
- **Permitted and investigated but not retained:** `src/cbsi/data/ingestion.py` (parallel load
  measured and reverted — §6; the file is byte-identical to its pre-existing state).
- **Never touched:** the raw workbook, `.streamlit/config.toml`, `theme.py`, `assets/favicon.svg`,
  the six page layouts/navigation, the product UX spec, `README.md`, `pyproject.toml`, `uv.lock`,
  CI config, any dependency, and the analytics packages
  `src/cbsi/{data,preprocessing,features,clustering,churn/analysis,profiling,eda}/**` logic other
  than the profiled threshold kernel.

No dependency was added or removed. The caching model was not changed (the UX spec §15 requires
the run to stay "cached by path/size/mtime; stale-source clearing unchanged", so no on-disk/Parquet
cache was introduced).

## 2. Repository preflight and preserved state

- Branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b` — unchanged from the recorded
  baseline. No reset/clean/stash/checkout/revert was performed.
- Protected files verified byte-identical (SHA-256, measured at the end of the task):

  | File | SHA-256 (unchanged) |
  |---|---|
  | `pyproject.toml` | `898fe273…c681c4e7` |
  | `uv.lock` | `fa49b774…a7a91f45` |
  | `data/raw/online_retail_II.xlsx` | `bcbe73b3…2f2e980` |
  | `README.md` | `7be741a3…17fcdf18` |

- **Pre-existing uncommitted work preserved.** The working tree carried Stage 11.2 (visuals,
  theme, presentation, performance-report and report assets) before this task. File modification
  times prove nothing pre-existing was rewritten: every one of the 17 pre-existing modified
  tracked files has an mtime of 2026‑11‑26 … 2026‑11‑30, and all pre-existing untracked files
  (favicon, theme, `test_app_performance.py`, `test_app_presentation.py`, the 11.2.1 report, the
  `reports/` assets, the UX spec) have mtimes ≤ 2026‑11‑30. The only two files whose mtime is
  from this session (2026‑12‑01) are `src/cbsi/churn/models.py` (15:13) and
  `tests/test_churn_calibration.py` (15:14). `src/cbsi/data/ingestion.py` is **not** in the
  modified set (`git diff --quiet` → unchanged).
- Nothing was staged, committed, pushed or deployed; `git diff --cached --name-only` is empty.

## 3. Environment and measurement methodology

- Python 3.14.7 · pandas 3.1.0 · scikit-learn 1.9.1 · numpy 2.5.4 · matplotlib 3.11.2 ·
  streamlit 1.66.1 · openpyxl · 16 logical CPUs · ~16 GB RAM (host was under 76–83 % memory
  pressure during measurement, which inflates variance — see the caveats in §9).
- Timing uses `time.perf_counter()`. Wall time and, where useful, CPU time are both recorded so
  that a genuinely faster step can be separated from run-to-run machine noise.
- Three independent harnesses, all against the **real** workbook unless stated:
  1. **Stage profiler** — a standalone script (outside the repo) that runs
     `load_workbook` and `analyze_transactions` against `data/raw/online_retail_II.xlsx` and writes
     per-stage wall/CPU time, RSS/peak memory, row/customer counts and content fingerprints to
     `baseline_clean.json` (before) and `verify_after.json` (after). No UI debug output is added to
     the product for this.
  2. **AppTest end-to-end** — `streamlit.testing.v1.AppTest` driving the real
     `src/cbsi/app/main.py` (real `cached_analysis`, no monkeypatch), setting the real workbook
     path and clicking "Run analysis"; measures click → workspace ready and then visits all six
     pages. Result in `app_real_run.json`.
  3. **Opt-in integration test** — `tests/test_real_workbook.py` with `CBSI_REAL_WORKBOOK` set.
- The baseline was captured with **no cache** ("cold"), on the actual workbook with **both**
  sheets ("Year 2009-2010" 525,461 rows; "Year 2010-2011" 541,910 rows; 1,067,371 rows total).
  A previously cached result was **not** used as the cold baseline.

## 4. Measured per-stage baseline on the actual workbook (cold)

Before any change, the stage profiler recorded the following on the real 1,067,371-row workbook.
These map to the requested fourteen observations. All figures **Measured**; memory is process
RSS/peak where the harness captured it.

| # | Requested stage | Instrumented step(s) | Time (s) | Rows / customers |
|---|---|---|---|---|
| 1 | Workbook file access | `open_workbook_handle` | 0.399 | — |
| 2 | Parsing / loading | `load_workbook` (both sheets + date coercion + concat) | 73.324 (warm-cache run) / 137.74 (cold-disk run: 70.79 + 66.85 + 0.03) | 1,067,371 |
| 3 | Cleaning | `split_transactions` (validity/return handling feeding features) | 2.708 | — |
| 4 | Eligibility filtering | within `split_transactions` → eligible purchases | (within 2.708) | 779,425 eligible |
| 5 | Feature engineering | `current_features` 1.245 + `historical_features` 1.050 + 3× `build_customer_features` inside churn split | 2.295 (+ share of 4.921) | 5,878 / 5,281 |
| 6 | Segmentation preparation | `current_prepare` 0.019 + `historical_prepare` 0.007 | 0.026 | 5,878 / 5,281 |
| 7 | Each segmentation algorithm + evaluation | current: K-Means grid 5.357, Agglomerative grid 12.149, DBSCAN grid 5.850; historical: K-Means 2.287, Agglomerative 7.992, DBSCAN 5.436 | **39.071** (sum) | 46 candidates/model family |
| 8 | Cluster profiling | current fit 0.071 + profiles 0.051 + insights 0.006 (+ select 0.002); historical fit 0.094 + profiles 0.044 + insights 0.006 (+ select 0.003) | 0.277 | 2 clusters each |
| 9 | Churn dataset preparation | `build_temporal_churn_split` (train/validation/test snapshots) | 4.921 | 3 snapshots |
| 10 | Each churn model training | logistic_regression 0.016, random_forest 1.652, gradient_boosting 0.627 (+ select 0.001) | 2.296 | — |
| 11 | Each model evaluation | LR 0.013, RF 0.142, GB 0.021 | 0.176 | — |
| 12 | Result assembly | calibration 0.033 + validation scores 0.007 + **threshold selection 29.851** + eval 0.039/0.021/0.089 + diagnostics + predictions + segment_churn 0.078 + attach 0.024 + distribution 0.013 + overlap 0.023 + invoice 0.070 + metadata 0.076 + importance 0.010 | ~30.5 dominated by threshold | 5,281 scored |
| — | Exploratory aggregates (EDA) | `build_eda_bundle` | 8.716 | full frame |
| 13 | Final serialization / result storage | bundle returned to `st.cache_data` (pickle) | not separately instrumented; 11.2.1 measured cached **unpickle** ≈ 0.025 — **Estimated** < 0.3 | — |
| 14 | **Total Run → workspace-ready** | load + full `analyze_transactions` | **219.97** same-session (73.324 + 146.650); prior 11.2.1 record 232.155 | — |

Peak process memory during the (before) analysis was ~857 MB, rising to ~874 MB during the
`current_agglomerative_grid` step (the single heaviest allocation).

The instrumented stages do not sum to the 146.650 s `analyze_transactions` total (they sum to
~91 s); the remainder is assembly/pickling/GC and sklearn-internal time between the instrumented
boundaries. That gap is reported rather than smoothed over.

## 5. Root-cause analysis

Profiling isolated where the ~147 s of analysis actually goes and, critically, which parts are
reducible **without touching analytical behaviour**:

1. **Workbook parse dominates the cold run and is I/O-bound, not CPU-bound.** Parsing is
   `pandas.read_excel` over openpyxl on 1,067,371 rows across two sheets. The same code measured
   73 s (sheet data hot in the OS page cache) to 138–168 s (cold disk) across runs on this host —
   a spread larger than every other optimization combined. This is fundamental to the `.xlsx`
   format and out of scope to change here (a Parquet cache would alter the "cached by
   path/size/mtime" contract the UX spec fixes).
2. **Segmentation grid search is real deterministic compute (~39 s).** K-Means (k = 2…10,
   n_init = 20, random_state = 42), Agglomerative (ward) and DBSCAN (7 eps × 4 min_samples) are
   fit and scored for both the current and historical snapshots, with silhouette
   (`sample_size=2000`, `random_state=42`). Agglomerative is the slowest (~20 s combined). These
   are analytical work; changing them or running them concurrently risks numerical/ordering
   change and memory pressure (peak is already ~874 MB), so they were left untouched (§13).
3. **Churn modelling is cheap (~3 s):** the model grid (LR, RF with `n_estimators=200,n_jobs=1`,
   GB with `n_estimators=100`) trains and validates in ~2.5 s. Not a bottleneck.
4. **Threshold selection was a large, reducible hotspot (~30–37 s).** `select_churn_threshold`
   iterated over **2,922 distinct validation candidates** and, for each one, called
   scikit-learn's `f1_score` and `precision_score` on the full validation snapshot — an
   O(candidates × rows) recomputation that dominates the "training and validating churn models"
   stage. This is pure metric bookkeeping with an exact closed form (see §7) and is **not**
   analytical behaviour: the chosen threshold, and therefore every downstream decision, is
   unchanged.
5. **EDA aggregation ~9 s** is post-analysis presentation data. It is outside the permitted
   boundary and was not touched.

## 6. Optimization considered and rejected on evidence: parallel workbook load

Hypothesis: parse the two sheets concurrently via `openpyxl` `read_only` handles in threads.
The change was implemented behind a guard and measured against the **unmodified** loader by
forcing the parallel path off/on on the same workbook (probe harness `load_parallel_probe.py`):

| Configuration | Wall (s) | Note |
|---|---|---|
| Sequential (baseline) | 70.8 | single openpyxl pass over both sheets |
| Parallel (two sheets) | 80.0 | speed‑up 0.88 — **slower** |

**Result: rejected.** Parallel openpyxl parsing was slower (openpyxl is CPU-bound in pure
Python and the two reads contend), and it raised peak memory. Per the "only evidence-backed
optimizations, no speculative slowdowns" rule, `src/cbsi/data/ingestion.py` was restored to the
exact original; `git diff --quiet -- src/cbsi/data/ingestion.py` confirms it is byte-identical.
This is recorded as a **measured non-optimization**, not a benefit.

## 7. Optimization implemented: vectorized threshold selection

`src/cbsi/churn/models.py::select_churn_threshold` now computes, in one pass, the confusion
counts every candidate would produce, instead of re-scoring the snapshot per candidate.

The prediction rule is `score >= threshold`. Sort the scores once; for any candidate the number
predicted positive is `N − searchsorted(sorted_scores, c, "left")` and the number of true
positives is `positives − searchsorted(sorted_positive_scores, c, "left")`. With `tp`, `fp`
(= predicted − tp) and `positives`, scikit-learn's binary precision and F1 (with
`zero_division=0`) have the exact closed form used in `_threshold_metric_arrays`:
precision = tp / (tp + fp); F1 = 2·tp / (positives + predicted). Counts are integers far below
2⁵³, so the division results are bit-identical to the previous per-candidate `sklearn` calls.

The **decision rule is byte-for-byte preserved**: maximize F1, break ties on higher precision,
then on the higher threshold — implemented as an ordering over the `(f1, precision, threshold)`
triple with the same `>` comparison as before. The three-way tie-break branch is exercised in a
test by stubbing the metric seam `_threshold_metric_arrays` (distinct candidates cannot genuinely
tie on both real F1 and precision, so the branch is otherwise unreachable), preserving the prior
test's behavioural guarantee.

Nothing else about churn changed: same candidates, same filter `(0 < score < 1)`, same default,
same validation snapshot, same downstream application of the threshold.

## 8. Analytical equivalence evidence

- **Full-bundle content equality on the real workbook.** Re-running `analyze_transactions` on the
  actual workbook before vs after and deep-comparing every produced frame/scalar to the recorded
  gold (`baseline_clean.json`): `all_match_gold: true`, `mismatches: []`. This covers the
  segmentation comparison/profiles/insights (current **and** historical), every churn table
  (predictions, scored customers, feature importance, segment churn, decision distribution,
  customer overlap, temporal summary), all EDA aggregates and histograms, and the calibration
  metrics. Frame fingerprints are SHA-256 over `hash_pandas_object`; all identical.
- **Threshold identical on the real data.** Old and new selectors return the **same**
  threshold `0.34356952762600484` over the real 4,977 validation scores / 2,922 candidates.
  Recorded decisions and metrics are unchanged.
- **Bit-for-bit reference.** New `test_threshold_matches_brute_force_reference` checks 60
  randomized score/label sets (size 4–40) for exact equality between the vectorized selector and
  a straightforward per-candidate loop built directly on scikit-learn's `f1_score` /
  `precision_score` including tie-breaking.
- **Real-workbook integration test passes.** `tests/test_real_workbook.py` (opt-in): **6 passed**
  in 200.73 s, asserting the exact canonical counts and SHA-256 and reconciling the bundle end to
  end.

## 9. Before / after results (Measured / Estimated / Unverified)

**Threshold selection, isolated micro-benchmark on the real validation scores — Measured:**

| Metric | Before | After | Change |
|---|---|---|---|
| Wall | 37.098 s | 0.005 s | ≈ −37.1 s |
| CPU | 32.125 s | 0.016 s | ≈ −32.1 s |
| Candidates scored | 2,922 | 2,922 | unchanged |
| Selected threshold | `0.34356952762600484` | `0.34356952762600484` | **identical** |

**Full analysis stage on the actual workbook — Measured (same stage-profiler harness):**

| Stage | Before | After |
|---|---|---|
| `analyze_transactions` wall | 146.650 s | 105.595 s (−28 %) |
| `analyze_transactions` peak RSS | ~874 MB | ~849.6 MB |
| `load_workbook` wall | 73.324 s (cache-hot moment) | 106.786 s (cache-cold moment) |

The analysis-stage reduction (~41 s) is dominated by removing the ~30–37 s threshold scan; the
rest is within run-to-run noise. The load figure **did not** get slower in code — it moved
because the file was re-read from disk at a colder moment; load is I/O-bound and varies
73–168 s across runs on this host (see §4/§5). Because load and analysis are measured at
different I/O moments, the load change is **not** attributable to code and is reported as noise.

**End-to-end Run → workspace ready — Measured (AppTest, real `main.py`, actual workbook):**

| Scenario | Result | Label |
|---|---|---|
| Cold first run (no cache, real workbook, both sheets) | **214.75 s**, zero exceptions/errors | Measured |
| Same-session baseline, two-stage sum (before) | 219.97 s (73.32 + 146.65) at a lighter-I/O moment | Measured |
| Prior 11.2.1 published cold record | 232.155 s (load 126.37 + analysis) | Measured (prior) |
| Equivalent-before reconstructed at the **same** I/O moment as the 214.75 s run | ≈ 256 s (214.75 + ~41 s threshold) | Estimated |

Honest reading: the change deterministically removes **~30–41 s** from every cold run; the
absolute total is dominated by workbook I/O that ranges **73–168 s** on this host independent of
code. The < 3 min goal (180 s) was **not demonstrated** on this host — measured cold total was
214.75 s — because the ~73–168 s Excel parse is I/O-bound and unchanged. On a host with a
faster/filesystem-cached read of the same workbook the same code lands materially lower; that is
an inference, not a measurement here.

**The four scenarios the brief asks to be reported separately:**

| Scenario | Behaviour | Label |
|---|---|---|
| Cold first run | Full parse + full analysis; 214.75 s measured after | Measured |
| Warm repeat, identical input | `st.cache_data` hit (key = path, size, mtime) returns a fresh unpickled copy; analysis is **not** recomputed. Unpickle ≈ 0.025 s per the 11.2.1 cache study | Estimated (unpickle) / mechanism unchanged |
| Run after the workbook is modified | mtime/size changes ⇒ new cache key ⇒ full recompute; stale results cleared before the new run | Mechanism unchanged; pinned by `test_cache_isolation_and_file_fingerprint_invalidation`; not re-run on the real workbook here → **Unverified on real data** |
| Run after a genuine analytical input changes | Any change to workbook content that alters path/size/mtime ⇒ recompute (same path/size/mtime with changed bytes is the pre-existing contract and is unchanged) | **Unverified on real data**; covered by the fingerprint unit test |

A warm repeat is **not** counted as a cold-run improvement above.

## 10. Progress reporting and failure handling (preserved)

The Stage 11.2.1 staged progress is intact and truthful. `main.py` drives `st.status` from the
pipeline `progress` reporter with real stage boundaries, no percentages and no artificial delays:

1. `Loading workbook (both sheets)…`
2. `Preparing transactions and customer features…`
3. `Comparing segmentation algorithms across K-Means, Agglomerative and DBSCAN…`
4. `Training and validating churn models…`   ← now reached, and completed, much sooner
5. `Computing exploratory aggregates…`

On success the status becomes "Analysis complete. Results ready."; on failure it becomes
"Analysis failed. See the message below." (state = `error`) and stale results are cleared, so a
failed run can never leave previous results displayed as if they belonged to it. The progress
sink travels on a `ContextVar` and never enters the cache key, so enabling progress cannot create
stale cache entries. Behaviour is pinned by
`test_progress_reports_ordered_stages_without_changing_results`.

## 11. Testing and verification

- `pytest -q -m "not slow"`: **494 passed, 6 deselected** in 161.78 s (487 prior + the new
  focused threshold test; no test deleted or weakened).
- `tests/test_real_workbook.py` (opt-in, slow, real workbook): **6 passed** in 200.73 s.
- `ruff check .`: all checks passed.
- `uv lock --check`: resolved 64 packages, no changes.
- `uv pip check`: checked 74 packages, all installed packages are compatible.
- Changes to `tests/test_churn_calibration.py` (focused): the third tie-break test now injects
  constants at the metric seam (same behavioural assertion) because the vectorized path no longer
  calls `f1_score`/`precision_score` per candidate; a new
  `test_threshold_matches_brute_force_reference` proves exact equivalence to the sklearn
  reference. No existing guarantee was reduced.
- `src/cbsi/data/ingestion.py` verified byte-identical; `git diff --cached` empty.

## 12. Real-application verification with the actual workbook

Via AppTest driving the real `src/cbsi/app/main.py` with the real `cached_analysis` and the real
workbook path (no monkeypatch, no synthetic data):

- **Run → workspace ready: 214.75 s**, `exception: []`, `errors: []`, `bundle_present: true`.
- Correct genuine analysis: raw rows **1,067,371**, eligible **779,425**, raw customers **5,942**,
  customers **5,878**, invoices **36,969**, churn model **gradient_boosting**, current segmentation
  **kmeans, k = 2**, threshold **0.34356952762600484** — all matching the recorded gold.
- Both sheets consumed (the loader's two-sheet parse is the one exercised; row totals match the
  525,461 + 541,910 split).
- All six pages render with **zero** `stException`: Intelligence Overview, Customer Segmentation,
  Churn Intelligence, Customer Intelligence Explorer, Business Insights, Data Laboratory. The
  analysis bundle is retained (same object) across all six pages — no recomputation on navigation.
- First-visit page render (Measured, this AppTest session, includes the first lazy matplotlib
  import + first chart-PNG generation): Overview 0.119 s, Segmentation 2.421 s, Churn 1.203 s,
  Explorer 0.294 s, Business Insights 0.168 s, Data Laboratory 1.734 s. These are page-rendering
  costs, which are out of scope here and unchanged by this stage.
- **Browser honesty:** this stage changes no UI, layout or chart, so no separate live-browser
  visual pass was performed for 11.2.2. The prior 11.2.1 in-app-browser navigation check covered
  the shell and six-page navigation; this stage's verification is the AppTest run against the real
  `main.py` above plus the opt-in real-workbook test.

## 13. Remaining bottlenecks and recommendations

- **Workbook parse (73–168 s, I/O-bound) is the dominant cold cost.** Only a different on-disk
  format (e.g. Parquet) or a persistent analysis cache would remove it — both change the
  path/size/mtime caching contract that UX spec §15 fixes for this stage, and adding a format is
  out of the permitted dependency/format scope. Recommended for a future stage with an explicit
  scope change, not attempted here.
- **Segmentation grid search (~39 s) is genuine deterministic compute** (Agglomerative ~20 s,
  DBSCAN ~11 s, K-Means ~7.6 s across both snapshots). Concurrent execution of the current and
  historical grids was considered but **not adopted**: peak memory is already ~874 MB, and
  parallel estimators risk OOM under this host's memory pressure and add an equivalence proof
  burden for no guaranteed determinism. If pursued later, it must preserve cluster labels
  bit-for-bit and be gated behind a memory check.
- **EDA aggregation (~9 s)** is presentation data and outside the permitted boundary; not touched.
- The threshold hotspot is now eliminated; no further safe, evidence-backed win was found inside
  the permitted boundaries without risking analytical equivalence or the caching contract.

## 14. Boundaries honoured and stop statement

- **Changed:** `src/cbsi/churn/models.py` (vectorized, equivalence-proven threshold selection)
  and `tests/test_churn_calibration.py` (focused tests) only. `src/cbsi/data/ingestion.py`
  investigated and restored byte-identical. This report added.
- **Not changed:** raw workbook, `pyproject.toml`, `uv.lock`, `README.md`, `.streamlit/config.toml`,
  `theme.py`, `assets/favicon.svg`, six page layouts/navigation, UX spec, CI, dependencies, and
  the analytical algorithms/parameters/definitions.
- **Integrity:** branch `main` @ `a64f3cc` unchanged; four protected hashes unchanged; pre-existing
  Stage 11.2 uncommitted work preserved (verified by mtime); nothing staged, committed, pushed or
  deployed; no files deleted; all six pages functional; no methodology weakened.
- **Result:** one proven optimization removing ~30–41 s per cold run (threshold selection:
  32.1 s → 0.016 s CPU; threshold value identical; all outputs frame/scalar-identical), one
  measured-and-rejected change (parallel load), and the remaining cold cost honestly attributed
  to I/O-bound Excel parsing and genuine segmentation compute. The < 3 min target was not
  demonstrated on this host; the end-to-end cold run measured 214.75 s after the change.

STAGE 11.2.2 ends here. Stage 11.3 and Stage 11.4 were not started. Awaiting owner review.
