# Customer-Behaviour-Segmentation-Insight-Discovery-Platform
End-to-end customer segmentation &amp; insight platform. Engineers RFM &amp; behavioral features, compares K-Means, Hierarchical, and DBSCAN using multi-metric validation, profiles segments with actionable business strategies, and benchmarks unsupervised clustering against supervised churn prediction.

## Requirements

- Python **3.11 – 3.14** (developed and verified on CPython 3.14.7)
- Windows, macOS or Linux; the commands below use Windows PowerShell

Runtime dependencies are declared in `pyproject.toml` and installed automatically:
`numpy`, `pandas`, `scikit-learn` (**1.6 or newer**; calibration wraps the fitted estimator in
`sklearn.frozen.FrozenEstimator`, which that release introduced), `openpyxl`, `matplotlib`
and `streamlit`.
`pytest`, `pytest-cov`, `ruff` and `mypy` are available through the optional `dev` extra.

## Setup (Windows PowerShell)

Create and activate a virtual environment from the repository root. Any installed
CPython in the supported 3.11–3.14 range works; the example uses 3.12, so substitute
the version flag you have installed (for example `py -3.11` or `py -3.14`):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks the activation script, allow it for the current session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Install the project in editable mode, including the development tools:

```powershell
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

This installs `src/cbsi` as a package, so `import cbsi` works from any working directory.
Omit the `[dev]` extra for a runtime-only install.

### Reproducible dependency lock (optional)

`uv.lock` pins the complete cross-platform dependency graph for the declared Python
range, including the `dev` extra. It was generated from `pyproject.toml` with uv
0.13.10 and does not replace the pip instructions above. Install uv outside the
project environment (for example `pipx install uv`), then from the repository root:

```powershell
uv lock                          # regenerate after changing pyproject.toml
uv sync --frozen --extra dev     # create or update .venv from the lock
```

Use `uv sync` instead of the pip install step, not in addition to it: it manages
`.venv` and removes packages that are not in the lock. To upgrade within the declared
version ranges, run `uv lock --upgrade` and then `uv sync --frozen --extra dev`.
Where a dependency only supports part of the Python range, the lock records
per-version variants (for example NumPy 2.4.x on Python 3.11 and 2.5.x on 3.12+).

## Dataset

The original Online Retail II workbook is **not** versioned in this repository
(`data/raw/*` is git-ignored) and must be obtained separately. Place it at:

```
data/raw/online_retail_II.xlsx
```

The workbook must contain the `Year 2009-2010` and `Year 2010-2011` sheets.
The dashboard also accepts an absolute path to any `.xlsx` workbook in the sidebar,
so the file does not have to live inside the repository.

The canonical workbook is the public **Online Retail II** dataset from the UCI
Machine Learning Repository (dataset 502, DOI `10.24432/C5CG6D`), licensed under
**CC BY 4.0**. Cite it as: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine
Learning Repository. https://doi.org/10.24432/C5CG6D. The license permits sharing
and adaptation with attribution; this repository does not redistribute the file.
Confirm the source and license terms before using another copy.

## Run the dashboard

From the repository root with the virtual environment active:

```powershell
python -m streamlit run src/cbsi/app/main.py
```

Open the URL Streamlit prints (http://localhost:8501 by default), keep or change the
workbook path in the sidebar, then select **Run analysis**. The sidebar defaults to
`data/raw/online_retail_II.xlsx`; supply an existing Excel workbook with both
`Year 2009-2010` and `Year 2010-2011` sheets.

Initial ingestion and both clustering benchmarks can take several minutes; subsequent
navigation and filters reuse session-safe cached results. Changing the workbook path or
its file metadata invalidates the cached analysis.

Six pages cover executive KPIs, customer segmentation and behavior, rule-based
business insights, temporal churn benchmarking, a filtered customer explorer, and
exploratory data analysis of dataset structure, quality, transactions, customers,
geography, products and distributions. `cbsi.app.pipeline` orchestrates the existing
backend; the Streamlit views only present its structured outputs.

## Clustering stability and DBSCAN noise

The Customer Segmentation page separates model quality from partition stability.
Quality metrics (silhouette, Calinski–Harabasz, Davies–Bouldin) describe a single
fitted partition; stability asks whether that partition survives resampling.
Stability is opt-in: select **Run stability analysis** to refit one representative
configuration per algorithm (K-Means, hierarchical, DBSCAN) on repeated subsamples
drawn without replacement. Each subsample refits `log1p` and `StandardScaler`
before clustering, labels are aligned to the full-data reference by customer ID,
and agreement is measured with the Adjusted Rand Index (ARI). ARI is invariant to
label IDs: 1 means the same grouping and about 0 means chance-level agreement. The
dashboard reports the mean, sample standard deviation (n − 1), median and a
configurable lower percentile of the per-subsample ARI, together with successful and failed
repetition counts and failure reasons. Results are cached in the session and are not
recomputed while navigating.

Defaults are 10 repetitions, an 80% subsample, random seed 42 and a 10th-percentile
lower bound; configure them through `AnalysisConfig.stability` /
`StabilityConfig`. One seeded sampling schedule is shared by every compared
algorithm in a run, so cross-model comparisons use identical customer subsets.
Subsamples never include churn labels: stability uses only the nine clustering
features of the selected analysis snapshot and does not enter the historical churn
cutoff. Every stability value is computed from the loaded workbook or test fixtures;
the project claims no hard-coded benchmark figures.

DBSCAN assigns `-1` to noise. Noise is preserved in customer-level records and in
the Customer Explorer, but it is not a business segment: it is excluded from
segment profiles, naming, recommendations, insights and the normal segment summary,
and it appears explicitly as **Noise / Unassigned** in churn comparisons and the
explorer. Segment counts plus the noise count reconcile with the total customer
population. For DBSCAN, stability reports both an overall ARI (noise included) and,
when enough non-noise customers exist in both the reference and a subsample, a
conditional non-noise ARI plus non-noise coverage and the per-subsample noise share.
Within each resample, the noise percentage is the noise customers divided by that
resample's total customers, and non-noise coverage is the customers assigned to a
non-noise cluster divided by that resample's total customers. Unavailable conditional
values are reported with a reason and explicit available/unavailable repetition counts
rather than imputed.
Overall ARI can look high while non-noise coverage is low; coverage describes how
many customers receive a normal assignment, and fewer noise points do not by
themselves imply a better model.

Stability figures are empirical estimates for one resampling configuration, not
guarantees about future data. A stability run refits every representative
configuration on every subsample, so it adds noticeable runtime on large workbooks;
the dashboard performs it only on request.

## Business Insights Methodology

This section documents the implemented rule-based insight engine, not an idealized
redesign. Business Insights translates measured full-history segment profiles into
descriptive, testable actions. It does not estimate causal effects or business
outcomes.

1. **Segment profiles.** Eligible purchases are aggregated into one feature row per
   customer using an exclusive full-history cutoff one day after the latest eligible
   purchase or usable return. A selected clustering configuration assigns each
   customer a cluster. Profiling joins those assignments to the existing customer
   features without changing customer order. The summary reports, per non-noise
   cluster, the customer count, the dominant country and its within-segment share,
   segment monetary and quantity totals, and the mean, median and relative index of
   every numeric feature.

2. **Features used for descriptions and labels.** Segment descriptions rank all nine
   numeric profiling features (`recency_days`, `frequency`, `monetary`,
   `total_quantity`, `active_days`, `avg_order_value`, `avg_items_per_invoice`,
   `unique_products`, `purchase_span_days`). Segment labels use only six of them:
   `monetary`, `frequency`, `recency_days`, `active_days`, `unique_products` and
   `avg_order_value`. Clustering itself uses the nine numeric features after
   `log1p` and `StandardScaler`; `tenure_days`, `return_rate`, `lifecycle_stage` and
   `country` are profiled but are not clustering inputs.

3. **Relative feature indices.** For each feature, the segment mean is divided by
   the mean over all assigned non-noise customers. An index of 1.00 means the
   segment matches that baseline. For `recency_days` a value below 1.00 means more
   recent purchasing, because recency is measured as days since the last purchase.
   If the baseline mean is zero, the index is 1.00 when the segment mean is also
   zero; any other case is rejected as undefined.

4. **High/low thresholds.** The insight engine uses `HIGH_INDEX_THRESHOLD = 1.20`
   and `LOW_INDEX_THRESHOLD = 0.80`. Both comparisons are inclusive: an index of
   exactly 1.20 counts as high and an index of exactly 0.80 counts as low. These
   thresholds drive strategy categories, priorities, decisive-signal rationale,
   risks and opportunities. They are fixed rule parameters, not fitted or optimized
   cut-offs.

5. **Six strategy categories.** Conditions are evaluated in this exact order, so the
   first match wins:
   1. `RETENTION`: `monetary >= 1.20` and `recency_days >= 1.20`.
   2. `LOYALTY` (frequent high-value): `monetary >= 1.20` and `frequency >= 1.20`.
   3. `REACTIVATION`: `frequency <= 0.80` and `recency_days >= 1.20`.
   4. `VALUE_DEVELOPMENT`: `monetary <= 0.80` or `frequency <= 0.80`.
   5. `LOYALTY` (high-value fallback): `monetary >= 1.20`.
   6. `CROSS_SELL`: `unique_products <= 0.80`.
   7. `ENGAGEMENT`: no earlier condition matched; this is the fallback descriptive
      category.
   The high-value-only LOYALTY fallback is evaluated after VALUE_DEVELOPMENT, not
   before it, so `monetary >= 1.20` with `frequency <= 0.80` becomes
   VALUE_DEVELOPMENT unless RETENTION already matched.

6. **Priority rules.** `High` requires `monetary >= 1.20` together with either
   `frequency >= 1.20` or `recency_days >= 1.20`. Otherwise `REACTIVATION`,
   `VALUE_DEVELOPMENT`, `CROSS_SELL` and `LOYALTY` receive `Medium`, and every
   remaining segment receives `Low`. The primary objective follows the category:
   `RETENTION` and `LOYALTY` protect existing value, `REACTIVATION` reactivates
   inactive customers, `VALUE_DEVELOPMENT` targets purchase frequency when
   `frequency <= 0.80` and customer value otherwise, `CROSS_SELL` targets product
   breadth, and `ENGAGEMENT` maintains engagement.

7. **Segment labels and their limitations.** The two label features with the largest
   absolute deviation from an index of 1.00 are used when that deviation is at
   least 0.10, producing directional phrases such as `Higher-Value, Frequent
   Customers`; otherwise the label is `Typical Customers`. Labels are descriptive
   and are **not unique identifiers**. Two clusters can share an identical label.
   Cluster IDs are the stable identity used for joins, aggregation, filtering,
   summaries and dashboard display, so identically labelled clusters remain
   separate rows and separate customer groups.

8. **Risks and opportunities.** These are generated deterministically from the same
   relative indices. Risks are emitted when `recency_days >= 1.20`,
   `frequency <= 0.80`, `monetary <= 0.80`, `active_days <= 0.80`,
   `unique_products <= 0.80` or `avg_order_value <= 0.80`. Opportunities are
   emitted when `recency_days <= 0.80`, `frequency >= 1.20`, `monetary >= 1.20`,
   `avg_order_value >= 1.20` or `unique_products >= 1.20`, and when frequency,
   product breadth or monetary value is at or below 0.80. At most three of each are
   shown. Every generated item states the measured feature, the index value and its
   direction; neutral fallbacks are used when no threshold is crossed.

9. **Recommendations, rationale and why they are hypotheses.** Each category maps to
   a fixed two-to-four item action list (for example, test proportionate win-back
   incentives with a measured control group, or recommend complementary products
   from categories not yet purchased). For threshold-selected categories the
   rationale names the decisive measured signals and index values and states that
   they support the chosen strategy. For `ENGAGEMENT` the rationale states that no
   decisive category signal exists, reports which category-driving indices are
   outside the `0.80-1.20` band when any are, and identifies `ENGAGEMENT` as the
   fallback descriptive category. It does not claim that engagement is the proven
   correct intervention. Every rationale says the association is descriptive and
   not evidence that the actions change customer behaviour. Recommendations are
   deterministic descriptive rules. The project makes no claim that they increase
   revenue, retention, conversion or satisfaction.

10. **Recommended KPI selection.** Each primary objective maps to a fixed KPI tuple.
    The `cbsi.profiling.kpis` registry defines every recommended key with a display
    name, formula, numerator, denominator, observation window or cutoff, unit,
    measurement status and limitations. Computable descriptive KPIs include customer
    count and share, frequency, monetary value, average order value (per customer),
    recency, active days, product breadth, items per invoice, return rate, tenure,
    historical 90-day inactivity prevalence and at-or-above-threshold share.
    Repeat-purchase rate, campaign response rate, retention after intervention and
    incremental revenue are registered as **future measurements** and are never
    presented as computed. Strategy selection is unchanged by the KPI registry.

    Two different figures use an order-value name. The Executive Overview and EDA
    pages report **portfolio average order value** = total full-history monetary value
    divided by distinct customer–invoice pairs. The KPI registry's **average order
    value (per customer)** is the unweighted mean of each customer's monetary value
    divided by that customer's distinct order count. Neither figure is net of returns
    or costs, and the two values are not interchangeable.

11. **Noise and unassigned customers.** DBSCAN assigns `-1` to noise. Noise remains
    in customer-level records and the Customer Explorer, but it is not a business
    segment: it is excluded from segment profiles, labels, insights and the normal
    segment summary, and it appears explicitly as `Noise / Unassigned` in churn
    comparisons and the explorer. Segment counts plus the noise count reconcile with
    the total customer population.

12. **Segment shares and denominators.** `customer_share` is the segment customer
    count divided by all assigned non-noise customers. Noise is excluded from the
    numerator and denominator, so shares sum to 1.00 across genuine segments. Total
    and noise counts are reported separately; dashboards label shares as shares of
    assigned, non-noise customers and state that noise is excluded.

13. **Internal validation versus business validation.** Silhouette, Calinski–Harabasz,
    Davies–Bouldin, coverage and stability ARI are **internal clustering
    diagnostics**. They describe partition geometry, assignment coverage or
    resampling agreement; they do not prove business effectiveness, customer
    satisfaction, retention improvement or revenue growth. Business-outcome
    validation would require prospective campaign or experiment data, a comparison
    or control design, and cost, margin and profit information. No such campaign
    experiment, uplift measurement, margin or profit evidence exists in the current
    dataset, so none is claimed. The historical churn segmentation is a separate
    observation-only snapshot keyed by cluster identity, not a business-effect test
    of these recommendations.

## Churn calibration, decision policy and robustness

Churn means **no eligible purchase during the 90-day prediction window that follows
the observation cutoff**. A customer is labelled active when at least one eligible
purchase falls in `(observation cutoff, prediction-window end]`, where the
prediction-window end is the observation cutoff plus 90 days; the observation cutoff
is exclusive and the prediction-window end is inclusive. A qualifying future purchase
counts as activity even if it is later returned or cancelled: return rows are not
reliably matched to their original purchase, so the target is a gross-purchase
inactivity proxy, not a net-retained-revenue measure, and inactivity is not proof
that a customer has left.

The pipeline builds three consecutive, non-overlapping snapshots whose label windows are
contiguous. The base churn estimator is fitted on the **training** snapshot only. Each
benchmark model is scored on the **validation** snapshot and selected by average precision
(PR-AUC), then ROC-AUC, then F1, with deterministic model name as the final tie-break.
The selected training-fitted estimator is then wrapped in a
frozen sklearn estimator and a **Platt (sigmoid) calibrator** is fitted on validation scores
and labels only. The base estimator is never refitted after calibration, and the
**test** snapshot is scored once, untouched, with the frozen threshold.

Calibration is reported as available only when validation has at least 30 customers, at
least 10 customers in each target class, and non-constant scores; otherwise the dashboard
reports an explicit unavailable state with its reason and falls back to **raw, uncalibrated
model scores**. It never calls those scores calibrated probabilities. Only sigmoid
calibration is used; isotonic calibration is not applied.

The operating threshold is selected on **validation** from the distinct validation
scores that lie strictly inside (0, 1). Candidates are ranked by maximizing F1, with
ties broken by higher precision and then by the higher threshold; 0.50 is used only
when no candidate exists. The chosen threshold is frozen before the test snapshot is
scored. F1 is a balanced error trade-off, not a monetary cost model. The single threshold
also defines the two decision categories — **At-or-above threshold** (`score >= threshold`)
and **Below threshold** (`score < threshold`) — which always agree with the binary prediction;
there are no separate high/medium/low bands.

Two diagnostics accompany the scores. The **Brier score** is the mean squared difference
between score and outcome, reported for validation and test alongside the **prevalence
baseline** `p(1−p)`, the Brier score of always predicting the observed positive rate. The
**reliability table** uses 10 explicit equal-width bins and preserves the customer count,
mean predicted probability and observed positive fraction per bin; empty bins show
"Not available" rather than a divided-by-zero value. PR-AUC's no-skill baseline is the
observed inactive prevalence shown beside it.

Validation is used for model selection, sigmoid calibration fitting and threshold
selection, so **validation Brier and reliability figures are in-sample fit diagnostics, not
independent evidence**, and validation metrics are not independent holdout results. The
untouched **test** snapshot provides the independent retrospective evaluation, subject to
the limits of a single workbook and a single temporal split.

Snapshots are built independently, so the same customer can appear in more than one cohort.
Unique customer counts and pairwise overlap counts and shares are reported; overlap is never
deduplicated, discarded or reweighted. Repeated observations are **not independent**, and a
single-class snapshot raises a typed `InsufficientClassDiversityError` instead of producing
fabricated ROC-AUC, PR-AUC, calibration or confusion-matrix values.

Figures computed on the untouched test snapshot are the retrospective holdout results;
validation figures are in-sample fit diagnostics and not independent evidence. Everything is
computed from the loaded workbook or test fixtures. Nothing is persisted and no live or
production scoring is performed. The project claims no hard-coded benchmark numbers and no
performance improvement without a like-for-like comparison.

## Tests and linting

```powershell
python -m pytest -q
python -m ruff check .
python -m pip check
python -m mypy src/cbsi
```

`pytest` and `ruff` are the passing quality gate, and `pip check` validates the
installed dependency set. Static type checking is advisory: the command uses the
strictness settings in `pyproject.toml` and currently reports 44 errors, all of
them `import-untyped` diagnostics for third-party packages (pandas, scikit-learn)
that ship no typing information. There are zero project-owned typing errors, and
no type stubs, blanket `Any` annotations, `# type: ignore` suppressions or
configuration changes have been introduced, so mypy remains an advisory report
rather than a passing gate.

### Real-workbook integration test (opt-in)

The normal suite uses synthetic fixtures and never reads the raw workbook. To run
the opt-in integration test against the canonical file in PowerShell:

```powershell
$env:CBSI_REAL_WORKBOOK = (Resolve-Path "data\raw\online_retail_II.xlsx")
python -m pytest tests/test_real_workbook.py -q
Remove-Item Env:CBSI_REAL_WORKBOOK
```

The test skips when `CBSI_REAL_WORKBOOK` is unset or empty. It checks the workbook
SHA-256, ingestion and reconciliation counts, segment assignment coverage, and the
structural validity of insights and KPIs; it never downloads or generates data.
It can take several minutes on the full workbook.

## Interpretation notes

Full-history profiles and recommendations are separate from historical churn
results. The explorer and segment-by-churn comparisons use observation-only
segments aligned to the final test cutoff. Churn means no qualifying purchase in
the following 90 days, not permanent departure. The dashboard states whether scores
are calibrated probabilities or uncalibrated model scores; both are retrospective
historical-holdout outputs, not live production scoring. The two decision categories
come from one validation-selected threshold and are not confirmed future losses.
Recommendations are descriptive, and native feature importance is not causal evidence.

Snapshot features use an exclusive timestamp cutoff and whole calendar-day
recency and tenure: a purchase earlier on the cutoff's calendar day has zero-day
recency, and anything at or after the exact cutoff is excluded. Invoice
timestamps must be timezone-naive; input carrying offsets is rejected rather than
silently converted. Customer return rates are absolute returned units over
purchased units, capped at 1.0; classified return rows without a usable date or a
finite quantity are reported separately and do not enter the rate.
