# CustomerLens Global Performance & Responsiveness Optimization

Stage 11.2.1 · performance engineering report (not a visual redesign)

Branch: `main` · baseline commit: `a64f3cc473ae25560344d5b08651dd09202e074b`

This report records what was measured, what was changed, what the optimizations achieved, and
what remains. All analytical results, calculations, features, thresholds, labels and interaction
contracts are unchanged. Numbers are labelled **Measured**, **Estimated** or **Unverified**;
nothing here is fabricated.

---

## 1. Objective and scope

Make CustomerLens feel responsive — navigation, buttons and filters — without changing any
analytical result or interaction contract. The work is confined to the presentation/app layer:

- Permitted areas touched: `src/cbsi/app/main.py`, `src/cbsi/app/pipeline.py`,
  `src/cbsi/app/state.py`, `src/cbsi/app/views/**`, app tests, a new focused performance test.
- Never touched: `src/cbsi/{data,preprocessing,features,clustering,churn,profiling,eda}/**`
  analytics logic, dependency versions, the raw workbook, the product UX specification, CI.
- Protected files verified byte-identical (SHA-256) at the end of the task:

  | File | SHA-256 |
  |---|---|
  | `pyproject.toml` | `898fe273…c681c4e7` |
  | `uv.lock` | `fa49b774…a7a91f45` |
  | `data/raw/online_retail_II.xlsx` | `bcbe73b3…2f2e980` |
  | `README.md` | `7be741a3…17fcdf18` |

## 2. Baseline environment and method

- Streamlit **1.66.1** in the project `.venv` (the lock pins 1.67.0, floor `>=1.66`).
- Two independent measurement harnesses (both run against the **real** analysis bundle unless
  stated otherwise):
  1. **AppTest** (`streamlit.testing.v1.AppTest`) executing `src/cbsi/app/main.py` — this runs the
     real Streamlit script including every view renderer. Used for server-side per-page render
     cost with the real dataset bundle (5,878 full-history customers).
  2. **Real browser** via the CDP-connected in-app browser, driving the running app. Used for
     shell load, end-to-end navigation and functional checks.
- Baseline captured before any change; "after" captured on the final code with two full runs to
  expose run-to-run variance (±0.1–0.2 s on this machine).
- Where a measurement could not be obtained honestly, it is marked **Unverified** (not guessed).

## 3. Measured baseline (before optimisation)

Measured with AppTest running the real app script against the real bundle:

| Interaction | Before (s) |
|---|---|
| Initial shell (readiness screen) | 1.993 |
| Warm navigation mean | 0.452 |
| Warm navigation max (Customer Segmentation) | 1.009 |
| Cold navigation mean | 0.525 |
| Cold navigation max (Data Laboratory) | 1.530 |
| Customer Segmentation, warm | 1.009 |
| Churn Intelligence, warm | 0.632 |
| Data Laboratory, warm | 0.763 |
| Explorer search filter | 0.046–0.163 |
| Explorer customer selection | 0.133–0.163 |
| Segmentation statistic change (heatmap) | 0.952 |
| First full analysis, real workbook | 232.155 (load 126.366 + analysis) |
| Cached bundle unpickle | 0.025 |

The `st.cache_data` cache was already returning correct per-call copies, so caching re-reads were
cheap; the cost was in re-rendering, not in re-computing the analysis.

## 4. Root-cause analysis

Profiling the per-page time (wrapping each view's helpers) isolated three real causes:

1. **Matplotlib figure construction dominated chart-heavy pages.** Every rerun rebuilt histograms
   (`shared.histogram`) at 0.42–0.55 s each and the segmentation heatmap (`segmentation._heatmap`)
   at 0.36–0.48 s. Customer Segmentation spent ~0.92 s and Churn ~0.42 s in matplotlib alone.
   `st.cache_data` unpickling of the bundle was negligible (~0.025 s), so `cache_resource` was
   neither necessary nor safe (an existing test requires per-call isolation).
2. **Eager `matplotlib.pyplot` import at module load** inflated the initial shell (~2.0 s) because
   importing any full view pulled in matplotlib (and sklearn) before first paint.
3. **A recurring Arrow conversion failure per rerun.** Mixed-type object columns (e.g. a stock-code
   column mixing integers and `"85123A"`) made `pa.Table.from_pandas` fail, after which Streamlit
   re-stringified the column. In `show_table` this happened on every table render; the EDA product
   bar chart (`st.bar_chart`) raised the same failure each render. Correct output, wasted work.
4. **No staged feedback for the genuinely slow first run** (~232 s real data). A static spinner gave
   no indication that loading, segmentation, churn and EDA were progressing.

Navigation itself was already efficient: the session bundle is reused and the pipeline is not
re-run on page changes (pinned by an existing test). That contract was preserved, not altered.

## 5. Optimizations implemented

| File | Change | Preserves |
|---|---|---|
| `views/shared.py` | `histogram()` renders once via cached PNG bytes (`_histogram_png`, `st.cache_data`, `max_entries=48`); `st.pyplot`-equivalent `savefig(bbox_inches="tight", dpi=200, format="png")`, `st.image(..., width="stretch", output_format="PNG")`. Matplotlib imported lazily. | Pixel-identical figure (same media id as `st.pyplot`), same element type/"stretch" layout |
| `views/shared.py` | `_arrow_safe_column()` stringifies mixed-type object columns in `show_table` before display. | Displayed values identical (the Arrow fallback produced the same strings) |
| `views/segmentation.py` | `_heatmap()` renders once via cached PNG bytes (`_heatmap_png`, `max_entries=16`); matplotlib imported lazily. | Identical drawing (same figsize formula, annotations, colorbar) |
| `views/eda.py` | The "Top stock codes" bar chart stringifies the mixed-type `Stock code` category before `st.bar_chart`. | Same categories and revenue; removes the per-render Arrow failure |
| `pipeline.py` | `run_analysis` / `analyze_transactions` accept an optional `progress` reporter and emit stage messages at real boundaries. | All computation identical; the callback is optional and side-effect free |
| `state.py` | `progress_reporter` `ContextVar`; `cached_analysis` forwards it only when present (kept out of the cache key). | Cache key unchanged (path/size/mtime); per-call copy isolation intact |
| `main.py` | `_run_analysis` uses `st.status` and drives it from the reporter; clears stale results only when the source fingerprint changes; error path clears stale results. | Same readiness/error semantics; stale-source clearing unchanged |

No dependency was added; nothing in the analytics packages was modified.

## 6. Cache design and invalidation

- **Analysis cache** (`state.cached_analysis`): unchanged key = `(resolved path, size, mtime_ns)`.
  `@st.cache_data(max_entries=2)` returns a fresh unpickled copy per call, so views cannot mutate
  shared state (enforced by `test_cache_isolation_and_file_fingerprint_invalidation`). A changed
  path/size/mtime is a new key → recompute. The progress sink is carried by a `ContextVar`, never
  part of the key, so toggling progress cannot create stale entries.
- **Figure caches** (`_histogram_png`, `_heatmap_png`): keyed on the full input object (the pandas
  Series/DataFrame values plus title/statistic), so identical data reuses bytes and genuinely
  different data recomputes. Bounded (`48` / `16` entries) and presentation-only; they store
  rendered PNG bytes, never analytical state.
- **Not cached:** model objects, user selections, mutable bundle contents, or anything
  per-session. No cache stores anything that can go stale relative to the source fingerprint.

## 7. Navigation and interaction behaviour

- The six-item sidebar `st.radio(key="page")`, the sidebar `st.form` and "Run analysis" are
  unchanged; `st.navigation`/`st.Page` were not adopted. `st.fragment` was not used (no genuinely
  isolated region; not required).
- Page navigation reuses the session bundle and does **not** re-run the pipeline
  (`test_ui_navigation_does_not_recompute_pipeline`).
- Filters and selections keep their exact semantics; the explorer treats empty selections as
  matching no customers, and the threshold caption is unchanged.

## 8. Immediate feedback for slow operations

The first analysis (~232 s real data) now shows `st.status` updated with real stages as the
pipeline reaches them:

1. `Loading workbook (both sheets)…`
2. `Preparing transactions and customer features…`
3. `Comparing segmentation algorithms across K-Means, Agglomerative and DBSCAN…`
4. `Training and validating churn models…`
5. `Computing exploratory aggregates…`

On success the status becomes "Analysis complete. Results ready."; on failure it becomes
"Analysis failed. See the message below." (state=`error`) and stale results are cleared. There is
no fake progress, percentage or artificial delay — only real stage boundaries. This is pinned by
`test_progress_reports_ordered_stages_without_changing_results`.

## 9. Before / after results

**Server-side per-page render, real dataset bundle (Measured — AppTest, two after-runs):**

| Interaction | Before | After | Notes |
|---|---|---|---|
| Initial shell (readiness) | 1.993 s | 0.317 s | matplotlib import deferred |
| Warm navigation mean | 0.452 s | 0.231–0.286 s | — |
| Warm navigation max | 1.009 s | 0.674 s | Data Laboratory (heaviest page) |
| Cold navigation mean | 0.525 s | 0.480–0.488 s | — |
| Cold navigation max | 1.530 s | 1.189–1.243 s | Data Laboratory; includes deferred matplotlib import |
| Customer Segmentation, warm | 1.009 s | 0.268–0.309 s | heatmap PNG cached |
| Churn Intelligence, warm | 0.632 s | 0.317–0.366 s | histograms cached |
| Data Laboratory, warm | 0.763 s | 0.501–0.674 s | Vega + 16 Arrow tables remain |
| Explorer search filter | 0.046–0.163 s | 0.042–0.372 s | "clear" re-renders full table (0.372 s) |
| Explorer customer selection | 0.133–0.163 s | 0.117–0.234 s | — |
| Segmentation statistic change | 0.952 s | 0.684–0.824 s | new heatmap is a correct cache miss |
| Cached bundle unpickle | 0.025 s | ~0.025 s | unchanged |
| First full analysis, real data | 232.155 s | ~232 s | unchanged; now communicated via stages |

**Real browser (Measured — hidden in-app browser; small 420-row synthetic workbook because the
real 232 s cold run is impractical in-session):**

| Check | Result |
|---|---|
| Static shell load | DOMContentLoaded 358 ms, load 361 ms |
| First analysis click → first page rendered | 4,898 ms (synthetic data, with staged status) |
| All six pages render, zero `stException` | Yes |
| First-visit page timings | Segmentation 558 ms, Churn 424 ms, Explorer 847 ms, Insights 535 ms, Data Lab 635 ms, Overview 772 ms |
| Warm revisit | Segmentation 447 ms, Data Lab 371 ms |
| Visual screenshot / visible viewport | **Unverified** — `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE` (surface hidden, 0 visible viewport) |

**Targets (goals, not pass claims):** initial shell <2 s — met (0.32 s measured); warm navigation
<0.5 s — met on average (0.23–0.29 s) but the heaviest page (Data Laboratory) is 0.50–0.67 s warm;
simple filter <0.5 s — met; customer selection <0.5 s — met (0.12–0.23 s); cached page return
<0.5 s — met for five of six pages, not for Data Laboratory; first model run — measured and now
communicated (unchanged ~232 s real data).

## 10. Analytical equivalence evidence

- **Real workbook integration test** (`tests/test_real_workbook.py`, opt-in): **6 passed** in
  227 s. It asserts exact real-data counts (raw rows 1,067,371; eligible 779,425; raw customers
  5,942), the canonical SHA-256, and reconciles the bundle end to end. Outputs are unchanged.
- **Progress-equivalence test** (new): running `analyze_transactions` with the reporter produces
  predictions, scored customers, feature importance, segment churn, decision distribution and EDA
  product summary **frame-identical** to the module fixture, with the same threshold and metrics.
- Every change to a view is display-only: cached PNG bytes are byte-identical to the previous
  `st.pyplot` output (verified earlier by identical Streamlit media id); table/chart stringification
  produces exactly the strings Streamlit's Arrow fallback produced, and never mutates the source
  frame (`test_show_table_stringifies_mixed_stock_codes_without_changing_values`,
  `test_views_do_not_mutate_the_session_bundle`).

## 11. Testing and verification

- `pytest -q -m "not slow"`: **493 passed, 6 deselected** in 127 s (487 prior + 6 new; no
  regressions, no tests deleted or weakened).
- `tests/test_real_workbook.py` (opt-in, slow): **6 passed**.
- `ruff check .`: all checks passed.
- `uv lock --check`: resolved 64 packages, no changes.
- `pip check`: no broken requirements.
- New focused tests (`tests/test_app_performance.py`): histogram PNG reuse + invalidation; heatmap
  PNG reuse + invalidation; staged progress order with unchanged results; mixed-type table
  coercion parity + Arrow-serializable; EDA stock-code chart Arrow-serializable; analysis bundle
  retained across navigation.
- Browser: shell and six-page navigation verified in a real (if visually hidden) browser with zero
  exceptions; a visual screenshot pass could not be captured (see §9, **Unverified**).

## 12. Remaining bottlenecks and recommendations

- **Cold workbook load (~126 s)** dominates the first run (parsing 1,067,371 rows via openpyxl).
  Only a different on-disk format (e.g. Parquet) would help; out of scope here and not attempted.
- **Data Laboratory (warm 0.50–0.67 s)** renders ten Vega-Lite charts and sixteen Arrow tables on
  each rerun. Caching presentation output is deliberately avoided (it can go stale and is
  user-facing). Future options: split sections into `st.tabs` with lazy fragments, or move
  pre-aggregated chart specs into the bundle — evaluate against the "don't cache presentation"
  rule before adopting.
- **Segmentation statistic change (0.68–0.82 s)** legitimately regenerates a new heatmap (new
  values ⇒ cache miss) plus a table; this is intrinsic, not overhead.
- **First-visit chart pages** now pay the ~1 s matplotlib import that previously inflated the
  shell; this is a deliberate trade (fast first paint) rather than a regression.
- Warm measurements are noisy on this machine (±0.1–0.2 s); re-measure on the target host before
  publishing any customer-facing performance claim.

**Boundaries honoured:** branch `main` @ `a64f3cc` unchanged; protected files unchanged; no
dependency, lockfile, CI or UX-spec change; pre-existing uncommitted work (Stage 11.2 visuals) and
the favicon refinement preserved; nothing staged, committed, pushed or deployed. Stage 11.3/11.4
not started. Awaiting owner review.
