# CustomerLens — Product Information Architecture & UX Specification

> **Status:** Draft for owner review — Stage 11.1 deliverable. Pending explicit approval before Stage 11.2.
> **Scope of this document:** specification only. No application, configuration, test, or documentation file may be changed on the basis of this document until Stage 11.1 is approved.
> **Prepared:** 2026-11-27
> **Repository:** `Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
> **Baseline:** branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`
> **Evidence basis:** Stage 11.0 read-only audit plus direct inspection of the source tree at the baseline above.

**Conventions used throughout**

- **[V]** verified fact from the repository or the locked environment.
- **[D]** decision made in this specification (binding on later stages unless the owner overrides it).
- **[R]** recommendation / rationale.
- **[O]** open decision requiring owner approval.
- **[C]** presentation-only change (no new analytical computation).
- **[A]** assumption.
- Item statuses for capabilities: **A** = implemented analytical functionality; **B** = existing functionality needing better presentation; **C** = presentation-only enhancement; **D** = new functionality requiring separate approval.

---

## 1. Document purpose and status

### 1.1 Purpose

Translate the approved Stage 11.0 audit into an implementation-ready specification for the CustomerLens presentation transformation:

1. Final product information architecture (IA) and navigation.
2. Page responsibilities, content hierarchy, and textual wireframes.
3. Design-system tokens and component contracts.
4. Chart, table, metric, and interaction conventions.
5. Responsive and accessibility requirements.
6. The Stage 11.2–11.9 roadmap with acceptance criteria.

### 1.2 What this document is not

- It is not an implementation. No code, theme, CSS, test, README, or config change accompanies it.
- It is not a licence to alter analytics, models, thresholds, filters, cutoffs, or evaluation methodology.
- It is not a claim of desktop visual verification. Desktop-width browser inspection has **never** been completed in this environment (Stage 10.6). See §12 and §13.

### 1.3 Verified baseline facts that constrain the design **[V]**

| Fact | Value / location |
|---|---|
| Streamlit declaration | `streamlit>=1.66` (`pyproject.toml:21`) |
| Streamlit locked / installed | **1.67.0** (`uv.lock:1913-1915`; verified in the clean 3.14 environment) |
| Navigation APIs present | `st.navigation`, `st.Page`, `st.logo`, `st.radio(..., captions=...)` all verified available in 1.67.0; `AppTest.switch_page` exists |
| Current navigation | Sidebar `st.radio("Workspace", PAGES, key="page")` — six literal pages (`main.py:12-19,107`) |
| Current page titles | Executive Overview; Customer Segmentation; Business Insights; Churn Analysis; Customer Explorer; Exploratory Data Analysis |
| Streamlit theme config | none — `.streamlit/config.toml` contains only `[browser] gatherUsageStats = false` |
| Custom CSS | none — no `unsafe_allow_html`, `<style>`, or CSS file in `src/cbsi/app` |
| Brand assets | none — no logo, favicon, or asset directory |
| Existing accent | `ACCENT = "#2563EB"` (`views/shared.py:19`) |
| Charting paths | `st.vega_lite_chart` (bars, scatter), `st.bar_chart` (EDA), matplotlib via `st.pyplot` (histogram, heatmap) |
| Backend boundary | Views consume only `AnalysisBundle` + exported constants; `app/pipeline.py` orchestrates; no UI→model calls |
| Test baseline | 23 test files, 364 test functions → 485 collected cases; last verified run (Stage 10.7 close): 479 passed, 6 deselected |
| Visual verification | Desktop ≥1280 px **not achieved**; harness browser fixed at 638×570; Stage 10.7 screenshots are narrow-width only |

### 1.4 Protected files (must remain byte-identical)

`pyproject.toml`, `uv.lock`, `data/raw/online_retail_II.xlsx`, `README.md` — hashes recorded in §19.

---

## 2. Product identity

### 2.1 Working identity **[D]**

| Element | Value |
|---|---|
| Product name | **CustomerLens** |
| Descriptor | Behavioural Segmentation & Predictive Customer Intelligence |
| Tagline | Understand customers. Discover patterns. Predict what comes next. |

**Framing:** CustomerLens is a **working portfolio identity**. It is not a legally cleared, trademarked, or unique commercial brand. All user-facing usage must remain inside that framing; no legal, commercial-registration, or uniqueness claims may be made. **[D]**

### 2.2 Product vision **[R]**

CustomerLens presents an existing, honest machine-learning workflow as a polished analytical product: it makes the data lifecycle, clustering decisions, segment profiles, churn calibration, decision thresholds, and rule-based strategies legible to a non-specialist business reader without hiding methodological limits.

It is a **retrospective analytical application**, not a live prediction service. The interface must never imply live scoring, forecasting, causal optimisation, or AI assistance.

### 2.3 Design principles **[D]**

1. **Evidence before decoration.** Every visual encodes an existing measured value. No invented metrics, benchmarks, or illustrations that suggest data.
2. **Methodology survives restyling.** Caveats and limitations keep their meaning and their proximity to the numbers they qualify.
3. **Hierarchy over inventory.** Each page answers one primary question above the fold; supporting tables move below.
4. **One visual language.** Same chart grammar, card anatomy, typography, and spacing across all pages.
5. **Identity is the cluster, not the label.** Cluster IDs remain the stable segment identity in every surface.
6. **Quiet premium, not dashboard noise.** Light surfaces, restrained accent, generous whitespace, analytical clarity.
7. **Honest states.** Empty, unavailable, uncalibrated, noise, and future-measurement states are explicit — never disguised as zero.

### 2.4 Brand mark concept (specification only — do not create the asset in this stage) **[D]**

- A simple **C/lens** monogram: a 270° ring/counterspace forming a "C" whose aperture is a circular lens, optionally with a small offset accent dot (the "lens focus").
- Geometry: designed on a 32×32 grid; rounded-square tile 32 px (radius 8) in primary navy; the C and lens in surface white; accent dot in accent blue. Monochrome fallback must work in a single colour via `currentColor`.
- Must be legible at 20–24 px in the sidebar and acceptable as a favicon.
- Implementation in 11.2: prefer an inline SVG (no external asset) or a small `assets/logo.svg` if `st.logo` is used. Final choice is **[O]**.
- Accessibility: the mark is decorative next to the wordmark (`aria-hidden` / no alt text beyond "CustomerLens"), never the sole carrier of meaning.

---

## 3. Product vision and design principles

### 3.1 Target experience

A hybrid of enterprise ML intelligence platform, professional data-science application, and modern premium SaaS:

- **Executive layer** (Intelligence Overview) — answers "what is happening in the customer base?"
- **Workflow layer** (ML Workflow) — answers "how was this produced and is it trustworthy?"
- **Analytical layers** (Segmentation, Churn, Explorer) — answers "who are these customers and what does the model say?"
- **Action layer** (Business Insights) — answers "what should we test next, and how would we measure it?"
- **Data layer** (Data Laboratory) — answers "what data produced these conclusions, and how clean is it?"

### 3.2 Non-negotiable experience rules **[D]**

- Every claimed number is traceable to an existing `AnalysisBundle` field or backend table.
- Calibrated vs uncalibrated score labelling remains word-for-word meaningful (`decision.score_label`, `score_label_plural`).
- "Validation is in-sample" and "test is the independent retrospective evaluation" remain visible wherever validation metrics appear.
- DBSCAN noise remains explicit (`Noise / Unassigned`) and reconciled in counts.
- Rule-based strategies remain labelled hypotheses, not causal uplift.
- The explorer's 100-row selection cap and literal-substring search remain unchanged.

---

## 4. Final information architecture

### 4.1 Decision: seven navigable pages, delivered six-then-seven **[D]**

Seven pages, one per product area (final target state after Stage 11.4):

| # | Page title | Existing source | Change class |
|---|---|---|---|
| 1 | Intelligence Overview | `views/overview.py` | B + C (restructure only) |
| 2 | ML Workflow | **new page assembled from existing bundle fields** (currently scattered across segmentation/churn/EDA views and `pipeline.py` configuration) | C (structure) — created in **Stage 11.4** together with its navigation item |
| 3 | Customer Segmentation | `views/segmentation.py` | B + C |
| 4 | Churn Intelligence | `views/churn.py` (currently "Churn Analysis") | B + C |
| 5 | Customer Intelligence Explorer | `views/explorer.py` (currently "Customer Explorer") | B + C |
| 6 | Business Insights | `views/insights.py` | B + C |
| 7 | Data Laboratory | `views/eda.py` (currently "Exploratory Data Analysis") | B + C |

**Navigation sequencing [D]:** Stage 11.2 introduces the **six existing destinations** under their final labels and captions. The seventh destination (ML Workflow) does **not** exist during Stages 11.2–11.3 and must not be added as a placeholder, disabled entry, or fake page. Stage 11.4 creates the real page from existing `AnalysisBundle` fields and adds its radio item in the same stage, completing the seven-item navigation. No earlier stage may assume a functional seven-page navigation.

**Rationale for keeping ML Workflow distinct from Segmentation [R]:** the bundle already holds sufficient, already-computed evidence for a genuinely different narrative (configuration, eligibility funnel, candidate comparison, selection rationale, temporal design, model comparison) distinct from Segmentation's output focus (final clusters, profiles, comparison tools, stability). No new computations are required. The owner approved creating this page in Stage 11.4 (§19, decision 1).

**Explicitly rejected:** splitting Data Laboratory into multiple pages, splitting Churn into two pages, and merging Segmentation with Business Insights. All raise navigation/test complexity without evidence-based benefit. **[R]**

### 4.2 Page inventory and non-duplication map

| Page | Primary question | Owns | Must not duplicate |
|---|---|---|---|
| Intelligence Overview | What is the state of the customer base and where is risk concentrated? | Headline KPIs, segment distribution/value, risk panels, top three priorities | Full profiles, calibration diagnostics, KPI registry, EDA tables |
| ML Workflow | How was this analysis produced, and what decisions were made? | Lifecycle sequence, eligibility funnel, candidate comparison summary, selection rationale, temporal design summary, model comparison summary | Stability run UI, full reliability/Brier detail, feature importance, decision distribution |
| Customer Segmentation | Who are the segments and how were they validated? | Selected model panel, segment sizes/shares, profiles, comparison tools, stability, histogram | Business strategies (link to Insights), churn model detail |
| Churn Intelligence | How well does the historical inactivity model separate outcomes, and under what policy? | Target definition, temporal/overlap detail, calibration, threshold, test metrics, diagnostics, importance, decision distribution, historical segment churn | ML Workflow; clustering candidate tables |
| Customer Intelligence Explorer | Which individual historical customer is this, and what does the model say? | Filters, search, capped table, customer detail, segment strategy for that customer | Global methodology, KPI definitions |
| Business Insights | What measured strategies are recommended, and how would they be measured? | Priority ordering, strategy detail, KPI definitions/status | Segment profiles table (link), churn results |
| Data Laboratory | What data produced these results and how clean is it? | Dataset profile, eligibility breakdown, transactions, customers, geography, products, distributions, observations | Segmentation/churn model results |

### 4.3 Navigation decision

#### 4.3.1 Evaluation of options (evidence-based)

| Criterion | Sidebar `st.radio` (current) | `st.navigation` + `st.Page` |
|---|---|---|
| Availability | Used today; `key="page"` | Verified in 1.67.0 / declared floor 1.66 **[V]** |
| Grouped sections | No native grouping; `captions=` per option available | Yes (mapping of section header → pages) |
| Icons | No icon support (text only) | Yes (`icon=`) |
| URLs / deep links | No | Yes (`url_path`) |
| Session-state behaviour | Single `st.session_state["page"]`; cache unaffected | Page selection managed by Streamlit; session state survives page switches |
| AppTest compatibility | Directly testable via `at.radio(key="page").set_value(...)` throughout the suite **[V]** | `AppTest.switch_page` exists, but callable `st.Page` objects have no file path; existing radio-driven navigation tests would need systematic rewriting (32 direct `radio(key="page")` references plus helper-driven switches across `test_app.py`, `test_app_stability_noise.py`, `test_app_presentation.py`) **[V]** |
| Migration risk | None | Medium–high (navigation framework + test rewrite in one stage) |
| Maintainability | Low complexity | Cleaner long-term IA, more framework coupling |

#### 4.3.2 Selected approach **[D]**

**Retain the sidebar radio as the navigation mechanism for all of Stage 11**, upgraded as follows:

- in **Stage 11.2**, the **six existing destinations** under their final labels, in IA order: Intelligence Overview, Customer Segmentation, Churn Intelligence, Customer Intelligence Explorer, Business Insights, Data Laboratory;
- in **Stage 11.4**, the seventh destination (ML Workflow) is appended in its IA position once the page exists;
- `captions=` one-line descriptions per destination (available in the installed version **[V]**); the ML Workflow caption ships with its option in 11.4;
- brand block above it, analysis-status card below it;
- no icons in the radio (documented limitation).

**Why:** it preserves session-state semantics (`key="page"`), keeps the entire AppTest suite viable with minimal churn, and avoids coupling the product transformation to a navigation-framework migration. The brief prioritises maintainability, test compatibility, and minimal migration risk over icons/URLs.

**Documented fallback / optional future migration [O]:** `st.navigation`/`st.Page` with grouped sections (`{"Intelligence": [...], "Analysis": [...], "Data": [...]}`) is verified available. If the owner prioritises grouped navigation, icons, and deep links, it should be a **dedicated approved sub-stage** with its own test-migration scope — not folded into a page redesign. No stage below will implement it without that approval.

#### 4.3.3 Navigation labels (final) **[D]**

1. Intelligence Overview
2. ML Workflow
3. Customer Segmentation
4. Churn Intelligence
5. Customer Intelligence Explorer
6. Business Insights
7. Data Laboratory

Nav captions (short, one line): "Executive customer and risk view"; "How the analysis is produced"; "Segments, profiles and validation"; "Calibration, threshold and test quality"; "Customer-level inspection"; "Testable segment strategies"; "Dataset, quality and exploration".

**Delivery order [D]:** labels 1 and 3–7 (with captions 1 and 3–7) are introduced in **Stage 11.2**. Label 2 (ML Workflow) and caption 2 ("How the analysis is produced") are introduced in **Stage 11.4** together with the page implementation. Navigation tests assert **six** options after 11.2 and **seven** after 11.4.

> **Migration note for 11.2:** current AppTests set radio values by the old page names ("Churn Analysis", "Customer Explorer", "Exploratory Data Analysis", "Customer Segmentation", "Business Insights", "Executive Overview"). The rename + captions must be accompanied by updating those tests in the same stage; analytics tests are unaffected. No test may reference an ML Workflow radio value before Stage 11.4.

### 4.4 Capability status labels

- **A** — implemented analytics, unchanged.
- **B** — implemented functionality whose presentation improves (no logic change).
- **C** — presentation-only enhancement built from existing fields; requires the stage's normal review.
- **D** — new functionality, **not proposed here**, requiring separate approval (see §18).

Everything described in §5–§9 is **B or C** unless explicitly marked.

---

## 5. Existing-page-to-new-IA mapping

| Existing surface | Existing content | Destination | Status |
|---|---|---|---|
| `overview.py` headline metrics | Full-history customers, monetary, orders, non-noise segments, historical inactivity, at-or-above count (`metadata`, `decision_distribution`) | Intelligence Overview hero KPIs | B |
| `overview.py` eligibility expander | 14 quality/economics metrics + precedence captions | ML Workflow §2 (Data & eligibility) from 11.4; Overview keeps a summary (its link is added in 11.4) | B/C |
| `overview.py` segment charts | Size bars, monetary bars, share×value scatter (`current.profiles.summary`) | Intelligence Overview main visual | B |
| `overview.py` focus panels | Largest / highest value / highest predicted inactivity | Intelligence Overview risk snapshot | B |
| `overview.py` priorities table | Top 3 insight rows | Intelligence Overview "priorities to test" | B |
| `segmentation.py` `selection_details` | Selected model, params, 6 quality metrics, rationale, eligibility rules, candidate comparison table | ML Workflow §4–5 (summary); Segmentation selected-model panel (full) | B/C |
| `segmentation.py` stability section | On-demand ARI resampling, report table, DBSCAN context | Customer Segmentation (unchanged interaction) | B |
| `segmentation.py` profiles table | 30+ column summary | Customer Segmentation profile section | B |
| `segmentation.py` comparison | Statistic radio, feature multiselect, grouped bars, heatmap | Customer Segmentation compare section (unchanged controls) | B |
| `segmentation.py` histogram | Feature select + matplotlib histogram | Customer Segmentation distribution section | B/C |
| `insights.py` table + cards | Priority-sorted strategies, KPI registry | Business Insights | B |
| `churn.py` temporal design | Target text, temporal summary, overlap table | Churn Intelligence (full) + ML Workflow (summary) | B/C |
| `churn.py` calibration | Status/score/threshold/validation rows, calibrator explanation, threshold policy | Churn Intelligence | B |
| `churn.py` diagnostics | Brier metrics, two reliability tables | Churn Intelligence | B/C |
| `churn.py` model validation | Selected model, comparison table, test metrics, confusion matrix | Churn Intelligence | B/C |
| `churn.py` feature importance | Vega bars + table | Churn Intelligence | B |
| `churn.py` decision distribution | Two category cards + histogram | Churn Intelligence | B |
| `churn.py` historical segments | Observed inactivity bars, table, noise info, historical selection details | Churn Intelligence | B |
| `explorer.py` | Filters, capped table, customer detail | Customer Intelligence Explorer | B |
| `eda.py` | Eight EDA sections | Data Laboratory (tabbed) | B/C |
| `pipeline.py` config | k-grid, DBSCAN grid, silhouette sample, window, seed | ML Workflow methodology panel (read-only display) | C |
| `README` methodology | Documented methodology | Not duplicated in-app beyond existing captions | — |

---

## 6. Existing analytical inventory (what the UI may display)

All of the following exist today and are computed once in `run_analysis`/`analyze_transactions` **[V]**. Stage 11 must only present them.

**Bundle / metadata:** `AnalysisConfig` (k-values, DBSCAN eps/min_samples grids, silhouette sample size, selection criteria, prediction window 90, stability config incl. seed 42); `AnalysisMetadata` (raw/eligible transaction counts, raw/eligible customers, invoice count, monetary total, quantity, average order value, first/last transaction, `DataQualityReport`); `current`/`historical` `SegmentationAnalysis`; `churn_split`; `churn_selection`; `churn_decision`; `test_metrics`; `predictions`; `scored_customers`; `feature_importance` (feature, importance, direction, rank); `segment_churn` (cluster, label, count, mean score, observed churn rate, above-threshold count/share); `decision_distribution` (category, count, share); `customer_overlap` (pair, cohort sizes, overlap counts/shares); `temporal_summary`; `EdaBundle` (overview, purchase/return, monthly, customer stats, repeat, lifecycle, return breakdown, country, product, concentration, stock-code formats, quality breakdown/checks, six histograms, observations).

**Clustering selection:** selected result (model, parameters, n_clusters, coverage, noise points/fraction, silhouette, Calinski–Harabasz, Davies–Bouldin, balance, cluster size ratio, min/max cluster size), full 24-column candidate comparison (`COMPARISON_COLUMNS`), rationale strings, eligibility criteria (≥2 clusters, noise ≤10%, min assigned share ≥2%, size ratio ≤10).

**Churn:** three consecutive snapshots; per-snapshot observation/prediction ends, transaction counts, customer counts, prevalence; target definition and caveat constants; model comparison (AUC/PR-AUC/precision/recall/F1/confusion counts/ranks); Platt calibration status, reason, sample counts; operating threshold and policy; validation and test metrics; Brier and prevalence-baseline Brier; 10-bin reliability tables (bin bounds, count, mean predicted probability, observed positive fraction); decision categories strictly tied to the threshold.

**Profiling:** profile summary (cluster, label, description, characteristics, count/share, dominant country/share, monetary/quantity totals, mean/median/index for nine features); insight rows (cluster, label, count/share, strategy category, priority, objective, recommended actions, risks, opportunities, rationale, recommended KPIs); KPI registry: 13 computed keys (`customer_count`, `customer_share`, `frequency`, `monetary`, `avg_order_value`, `recency_days`, `active_days`, `unique_products`, `avg_items_per_invoice`, `return_rate`, `tenure_days`, `historical_inactivity_prevalence`, `above_threshold_share`) and 4 future-measurement keys (`repeat_purchase_rate`, `campaign_response_rate`, `retention_rate_after_intervention`, `incremental_revenue`), each with formula/numerator/denominator/window/unit/status/limitations. **[V]** Registry count verified against `src/cbsi/profiling/kpis.py` (`_DEFINITIONS`, lines 80–329): **17 entries — 13 `KPI_COMPUTED` + 4 `KPI_FUTURE`** — and the key list above matches the source exactly.

**Explicitly unavailable (must not be invented):** ROC/PR curve points, per-customer explanations, live scores, exports, CLV, uplift, forecasts, campaign data.

---

## 7. Page-by-page textual wireframes

Format per page: **Header → primary summary → key metric row → main visual → supporting evidence → detailed tables → methodology → limitations**. "Above the fold" = the first viewport at 1280×900 with the sidebar expanded (design target; not visually verified — §12).

Wireframes show the **final target state after Stage 11.4** (seven destinations). During Stage 11.3 the sidebar shows six destinations; the Overview content itself is otherwise unchanged by that staging. All metric values in the wireframes are **field placeholders**, never measured examples — see the note under §7.1.

### 7.1 Intelligence Overview

```
┌ Sidebar ────────────────┐  ┌ Page ────────────────────────────────────────────────────────┐
│ [C/lens] CustomerLens   │  │ Intelligence Overview                                        │
│ Behavioural Segmentation│  │ Understand the customer base, value concentration and risk.   │
│ · Predictive Customer…  │  │ Full-history eligible purchases · dates · N customers         │
│                         │  │ [caption: monetary units, not profit/LTV]                     │
│ ▸ Intelligence Overview │  │                                                              │
│   Executive customer…   │  │  ┌ Customers ─────────┐ ┌ Monetary value ────┐ ┌ Test inactivity ───┐ ┌ ≥ threshold ───────┐
│ ▸ ML Workflow           │  │  │ [Full-history      │ │ [Full-history      │ │ [Historical test   │ │ [At-or-above       │
│ ▸ Customer Segmentation │  │  │  customer count]   │ │  monetary total]   │ │  inactivity rate]  │ │  customer count]   │
│                         │  │  └────────────────────┘ └────────────────────┘ └────────────────────┘ └────────────────────┘
│ ▸ Churn Intelligence    │  │  secondary strip: orders · non-noise segments · test customers
│ ▸ Customer Intelligence…│  │                                                              │
│ ▸ Business Insights     │  │  ── Segment landscape (full history) ──                      │
│ ▸ Data Laboratory       │  │  [bar: segment size]            [bar: monetary contribution] │
│                         │  │  [scatter: share × monetary, bubble = customers]             │
│ ── Analysis status ──   │  │  [caption: noise excluded; cluster identity]                 │
│ Ready · source verified │  │                                                              │
│ model captions + 4 KPIs │  │  ── Retention signal (historical test) ──                    │
│                         │  │  [bar: mean score by historical segment]                     │
│                         │  │                                                              │
│                         │  │  ── Focus ──  [Largest] [Highest value] [Highest risk]       │
│                         │  │  ── Priorities to test ── [top-3 insight table]              │
│                         │  │  ── Data assurance ── [collapsed eligibility summary]        │
└─────────────────────────┘  └──────────────────────────────────────────────────────────────┘
```

> **Placeholder rule [D]:** the metric row contains **field placeholders only**. No numeric example anywhere in this specification is a measured dashboard value, and none may be rendered as sample data. Every real value is formatted from the exact field named in the table below; formatting samples in §10.3 are likewise labelled as format-only.

| Section | Content | Source | Notes |
|---|---|---|---|
| Header | Title, one-sentence purpose, cohort/period caption | `metadata`, `full_history_caption` | Keep monetary-units caption |
| Hero KPIs (4) | Full-history customers; monetary value; test inactivity prevalence; at-or-above threshold count | `metadata.customer_count`, `metadata.monetary_total`, `churn_split.test.prevalence`, `decision_distribution[ABOVE]` | Wrapped labels; no delta arrows (no prior period exists) |
| Secondary strip (3) | Orders; non-noise segments; historical test customers | `metadata.invoice_count`, `current.selection.selected.n_clusters`, `churn_split.test.customer_count` | Smaller cards |
| Segment landscape | Size bars, monetary bars, share×monetary scatter | `current.profiles.summary` + `segment_names` | Existing Vega specs; captions preserved |
| Retention signal | Mean score by historical segment (normal clusters only) | `segment_churn` | Uses `score_label`; noise excluded |
| Focus cards | Largest; highest value; highest predicted inactivity | profiles + `segment_churn` | Three bordered cards |
| Priorities | Top 3 priorities table | `current.insights` + `priority_order` | Keep "not ROI" caption |
| Data assurance | Eligibility funnel and quality counts (collapsed by default) | `metadata`, `quality` | Summary line visible above the fold; detail lower |
| Limitations | Monetary not profit; inactivity is historical target; threshold rule ≠ confirmed loss | existing captions | Keep near numbers |

**Empty/error:** no bundle → shared readiness screen (`main._readiness`); charts already render "No chart data available."; decision distribution always has both categories by construction.
**Do not duplicate:** profile tables, calibration diagnostics, KPI registry, EDA tables.

### 7.2 ML Workflow

```
┌ Page ──────────────────────────────────────────────────────────────────────────────┐
│ ML Workflow                                                                         │
│ How this analysis is produced — from ledger ingestion to a frozen test evaluation.  │
│ [callout] Explains the existing cached pipeline; it adds no new computation.        │
│                                                                                     │
│ ── Analytical lifecycle ──  1 Ingestion → 2 Eligibility → 3 Features →              │
│ 4 Clustering benchmark → 5 Segment selection → 6 Temporal churn split →             │
│ 7 Model selection & calibration → 8 Frozen-threshold evaluation                    │
│ [config panel: k values · DBSCAN grid · silhouette sample · 90-day window · seed 42]│
│                                                                                     │
│ ── 1–2 Data and eligibility ── [metric strip] [quality funnel table] [precedence]   │
│ ── 3 Feature engineering ── [9 clustering features; 4 profiled-not-clustered]       │
│ ── 4 Clustering experiments ── [curated candidates table + eligibility criteria]    │
│ ── 5 Selection rationale ── [selected model panel + rationale lines]                │
│ ── 6 Historical churn design ── [temporal table] [overlap table] [target definition]│
│ ── 7 Model comparison & calibration ── [comparison table] [status/threshold cards]  │
│ ── 8 Evaluation & limitations ── [test metric strip] [in-sample + repeated-obs caveats]
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Section | Content | Source |
|---|---|---|
| Lifecycle stepper | Eight labelled steps; static explanatory text matching `pipeline.analyze_transactions` order | `pipeline.py` |
| Configuration panel | k grid, DBSCAN eps/min-samples grid, silhouette sample, window days, stability config, seed | `bundle.config` |
| Data & eligibility | Raw/eligible/excluded rows; raw/eligible customers; duplicates; missing IDs; returns; invalid rows | `metadata`, `quality`, `eda.quality_breakdown/checks` |
| Feature engineering | Nine clustering inputs (recency, frequency, monetary, quantity, active days, AOV, items/invoice, products, span); tenure/return rate/lifecycle/country profiled but not clustered | `NUMERIC_FEATURE_COLUMNS`, `CUSTOMER_FEATURE_COLUMNS` (schema display only) |
| Clustering experiments | Curated candidate table: model, parameters, clusters, coverage, noise, silhouette, CH, DB, eligible, rank | `current.selection.comparison` |
| Selection rationale | Selected model + rationale + criteria | `current.selection` |
| Historical churn design | Snapshot dates, sizes, prevalence; overlap counts/shares; target definition and caveat | `temporal_summary`, `customer_overlap`, `TARGET_DEFINITION`, `TARGET_CAVEAT` |
| Model comparison | Three models × AUC/PR-AUC/F1/rank; selected model | `churn_selection.comparison` |
| Calibration summary | Status, sample counts, threshold, policy | `churn_decision` |
| Evaluation summary | Test AUC/PR-AUC/F1/prevalence | `test_metrics` |
| Limitations | In-sample validation; single temporal split; repeated observations; retrospective only | existing caveats |

**Above the fold:** header, lifecycle stepper, configuration panel, first data-eligibility strip.
**Does not duplicate:** interactive stability run; reliability tables/charts; feature importance; decision distribution; full segment profiles; full calibration controls. Link to the owning page.
**Status:** content A; page structure C. Page creation **and** its navigation item are scheduled for **Stage 11.4** (owner-approved sequencing, §4.1); 11.2 and 11.3 must not create a placeholder for it.
**Empty/error:** same analysis gate; tables use shared empty state.

### 7.3 Customer Segmentation

```
┌ Page ──────────────────────────────────────────────────────────────────────────────┐
│ Customer Segmentation                                                               │
│ Full-history segments: who they are, how large, and how stable.                     │
│ [full-history cohort caption]                                                       │
│                                                                                     │
│ ── Selected segmentation model ──                                                   │
│ [model + parameters caption] [Non-noise segments] [Coverage] [Noise] [Silhouette]   │
│ [CH] [DB] · balance/ratio caption · rationale lines                                 │
│ [noise notice if any]                                                               │
│                                                                                     │
│ ── Segment distribution ── [size bar] [share] [monetary bar] [share×value scatter]  │
│ ── Segment profiles ── [full summary table] [characteristics readable]              │
│ ── Compare measured behavior ── [statistic radio] [feature multiselect]             │
│    [grouped bar] [heatmap] [comparison table] [index explanation]                   │
│ ── Validation and stability ── [selection details expanders] [stability panel]      │
│ ── Distribution ── [feature select] [histogram]                                     │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Section | Source | Controls (unchanged) |
|---|---|---|
| Selected model panel | `current.selection.selected` + `rationale` | — |
| Segment distribution | `current.profiles.summary` | — |
| Profiles | `profiles.summary`; `characteristics` text | — |
| Comparison | `summary` mean/median/index columns | `segment_statistic` radio; `segment_comparison_features` multiselect (empty → info state) |
| Stability | `evaluate_selection_stability` (on demand) | `run_stability` button; cache key = fingerprint + config |
| Candidate table | `selection.comparison` | `current_candidate_algorithms` multiselect |
| Histogram | `profiles.customers[feature]` | `segmentation_histogram_feature` selectbox |
| Interpretation | Existing index/recency, share denominator, cluster identity, noise captions | — |

**Above the fold:** title, cohort caption, selected-model strip (model, clusters, coverage, silhouette), noise notice if applicable.
**Preserve exactly:** cluster ID as identity; shares of assigned non-noise customers; DBSCAN noise exclusion wording; stability opt-in.
**Does not duplicate:** strategies (Business Insights), churn model evaluation (Churn Intelligence / ML Workflow).

### 7.4 Churn Intelligence

```
┌ Page ──────────────────────────────────────────────────────────────────────────────┐
│ Churn Intelligence                                                                  │
│ A chronological, historical inactivity signal — calibrated, thresholded, evaluated. │
│ [historical test cohort caption]                                                    │
│                                                                                     │
│ ── Signal at a glance ── [Calibration status] [Score status (wrapped)]              │
│                          [Operating threshold] [Test inactivity rate]               │
│ [calibrator explanation OR explicit unavailable warning] [threshold policy]         │
│                                                                                     │
│ ── Target and temporal design ── [target definition] [target caveat]                │
│ [temporal table] [overlap table] [interpretation expander]                          │
│ ── Model selection ── [selected model + rationale] [comparison table]               │
│ ── Test performance ── [6 metric cards] [confusion matrix]                          │
│ ── Diagnostics ── [Brier cards] [reliability tables ×2 (+ optional reliability plot)]│
│ ── Drivers ── [importance bars] [importance table]                                  │
│ ── Cohort outcomes ── [category cards] [score histogram]                            │
│ ── Historical segments ── [observed rate bars] [table] [noise reconciliation]       │
│ [historical segmentation expander]                                                  │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Section | Source | Notes |
|---|---|---|
| At-a-glance | `churn_decision.status`, `score_label`, `threshold`; `split.test.prevalence` | Use wrapped textual metric for score status |
| Calibration | calibrator sample counts, availability reason, policy | Unavailable → warning, never "probability" |
| Temporal design | `TARGET_DEFINITION`, `TARGET_CAVEAT`, `temporal_summary`, `customer_overlap` | Preserve repeated-observation caveat |
| Model selection | `churn_selection.comparison` + rationale | Ranking caption retained |
| Test performance | `test_metrics`; `confusion_matrix` | Confusion matrix may gain visual encoding (C) |
| Diagnostics | `validation/test_diagnostics` | In-sample caveat mandatory |
| Drivers | `feature_importance` | Direction wording retained |
| Decision categories | `decision_distribution`; histogram of `predictions.churn_probability` | Two categories only |
| Historical segments | `segment_churn` | Noise excluded from bars, reconciled above |

**Above the fold:** title, cohort caption, four health cards (including wrapped score status), calibration explanation/warning, threshold policy.
**Preserve exactly:** in-sample validation wording; frozen-threshold wording; uncalibrated fallback; "churn means no qualifying purchase in the next 90 days"; decision categories derive from one threshold.
**Optional C enhancements:** reliability plot (existing bin fields + a y=x reference line), visual confusion matrix, model-comparison ranking chart (existing comparison columns). None adds a metric.

### 7.5 Customer Intelligence Explorer

```
┌ Page ──────────────────────────────────────────────────────────────────────────────┐
│ Customer Intelligence Explorer                                                      │
│ Inspect scored historical customers without mixing in later purchases.              │
│ [historical cohort caption] [historical-only callout]                               │
│                                                                                     │
│ ┌ Filters ───────────────────────────────────────────────────────────────────────┐  │
│ │ [Segments ▾] [Countries ▾] [Decision categories ▾]                             │  │
│ │ [score slider 0–1] [Customer ID contains] [active-filter summary] [Reset]      │  │
│ │ [threshold/noise caption]                                                      │  │
│ └────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                     │
│  N matching customers · from M historical test customers                            │
│  [results table — first 100, highest score first]                                   │
│  [caption: cap + actual/predicted coding]                                           │
│  [Inspect customer ▾]                                                               │
│                                                                                     │
│  ── Customer detail ──                                                              │
│  [segment + country caption]                                                        │
│  [score] [Decision category (wrapped)] [Observed outcome]                           │
│  [classification caption]                                                           │
│  [behaviour metrics grid: 9 features]                                               │
│  [noise notice OR historical strategy panel + caveat]                               │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Section | Source | Controls (unchanged) |
|---|---|---|
| Filters | `scored_customers` | `explorer_segments`, `explorer_countries`, `explorer_decision_categories`, `explorer_probability`, `explorer_search` |
| Results | Filtered, sorted desc, head(100) | `selected_customer` |
| Detail | Scored row; historical profiles/insights | — |
| Reset (C, optional) | Clears explorer keys only | New button — presentation-only |

**Above the fold:** filters, match count, results table.
**Preserve exactly:** 100-row cap and its caption; literal (non-regex) search; decision-category defaults; empty-selection → no matches; noise remains inspectable without a strategy; behavioural features reuse the test snapshot.
**Do not silently change:** filter semantics, cap, sort order, selected-customer fallback.

### 7.6 Business Insights

```
┌ Page ──────────────────────────────────────────────────────────────────────────────┐
│ Business Insights                                                                   │
│ Translate measured segment behaviour into testable, proportionate actions.          │
│ [callout: descriptive recommendations, not causal findings]                         │
│ [caption: cluster identity, share denominator, noise excluded]                     │
│                                                                                     │
│ ── Priority queue ── [High] [Medium] [Low] counts (optional C)                      │
│ [strategy table: cluster, segment, count, share, category, priority, objective]     │
│                                                                                     │
│ ── High priority ── [segment strategy cards]                                        │
│ ── Medium priority ── [segment strategy cards]                                      │
│ ── Low priority ── [segment strategy cards]                                         │
│                                                                                     │
│ [KPI definitions & measurement status expander → registry table]                    │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Section | Source |
|---|---|
| Guardrail callout | Existing "descriptive not causal" text |
| Strategy table | `current.insights` (priority order) |
| Strategy cards | `insight_details(insight, profile)`; description/characteristics from `profiles.summary` |
| KPI registry | `kpi_frame(used_kpis)`; computed vs future status |
| Priority counts (optional) | `insights["priority"].value_counts()` — trivial presentation aggregation (C); omit if owner prefers no new derived numbers |

**Preserve exactly:** "hypotheses to test", no ROI/uplift claims, KPI statuses, cluster identity, share denominator.
**Above the fold:** callout, strategy table, High-priority group.

### 7.7 Data Laboratory

```
┌ Page ──────────────────────────────────────────────────────────────────────────────┐
│ Data Laboratory                                                                     │
│ The source data behind every result — structure, quality, behaviour, products.      │
│ [caption: as-is reporting; no rewriting]                                            │
│                                                                                     │
│ Tabs: Overview | Quality | Transactions | Customers | Geography | Products |        │
│       Distributions | Observations                                                  │
│                                                                                     │
│ Overview:     [6 metrics] [sheet coverage] [column missingness]                     │
│ Quality:      [6 metrics] [eligibility breakdown] [supplementary checks]            │
│ Transactions: [6 metrics] [flow table] [monthly table + 2 charts] [value histogram] │
│ Customers:    [7 metrics] [repeat] [lifecycle chart] [return breakdown]             │
│ Geography:    [country table] [top revenue chart]                                   │
│ Products:     [revenue table+chart] [units table] [concentration] [formats]         │
│ Distributions:[descriptive stats] [6 binned histograms]                             │
│ Observations: [deterministic observations table]                                    │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Section | Source |
|---|---|
| Overview | `eda.overview` (counts, date span, anonymous rows, sheet/column summaries) |
| Quality | `metadata.quality`, `eda.quality_breakdown`, `eda.quality_checks` |
| Transactions | `eda.purchase_return`, `eda.monthly_activity`, `eda.histograms["purchase_value"]` |
| Customers | `eda.repeat_breakdown`, `lifecycle_breakdown`, `return_breakdown`; `return_rate_summary` helper |
| Geography | `eda.country_summary` + `top_countries` |
| Products | `eda.product_summary`, `product_concentration`, `stock_code_formats` |
| Distributions | `eda.customer_stats`, `eda.histograms` |
| Observations | `eda.observations` |

**Above the fold:** title, scope caption, tab bar, Overview metrics.
**Preserve exactly:** raw vs eligible distinction; return-rate dual definition; no imputation/deduplication; product codes not reclassified; concentration not quality.
**Tabs are presentation-only [C].** No new EDA computations.

---

## 8. Design-system tokens

Tokens are implementation constants for Stage 11.2. Naming is indicative; final module name (e.g. `src/cbsi/app/theme.py`) is a 11.2 decision.

### 8.1 Colour tokens **[D]**

| Token | Value | Usage |
|---|---|---|
| `canvas` | `#F7F8FA` | App background |
| `surface` | `#FFFFFF` | Cards, tables, chart backgrounds, sidebar |
| `surface-sunken` | `#F1F3F6` | Inline code/filter wells (optional) |
| `text-primary` | `#172B4D` | Headings, values, body |
| `text-secondary` | `#5E6C84` | Captions, labels, secondary text |
| `text-inverse` | `#FFFFFF` | Text on navy |
| `border` | `#DFE1E6` | Card/table/sidebar borders |
| `border-strong` | `#C1C7D0` | Focus/hover borders |
| `grid` | `#EBECF0` | Chart gridlines |
| `accent` | `#2878D0` | **Graphical elements only**: bars and chart series, focus ring, active borders/indicators, large text that meets 3:1. Never normal-sized text on canvas |
| `accent-subtle` | `#E8F1FB` | Active nav background, selected chips |
| `accent-strong` | `#1F63B0` | **Default accent for normal-sized text** on `surface` and `canvas`; filled buttons that carry a text label |
| `success` | `#1F7A4D` | Computed/available status |
| `success-subtle` | `#E7F4EC` | Status background |
| `warning` | `#B54708` | Unavailable/uncalibrated |
| `warning-subtle` | `#FDF1E5` | Status background |
| `danger` | `#B42318` | Errors |
| `danger-subtle` | `#FDECEA` | Error background |
| `neutral` | `#6B778C` | Noise/unassigned, future measurement |
| `neutral-subtle` | `#F1F3F6` | Neutral status background |

**Contrast assessment (WCAG 2.1 relative-luminance formula, computed from the token values; estimates) [V/R]:**

| Pair | Ratio | Verdict |
|---|---|---|
| `#172B4D` on `#FFFFFF` | ≈14.1:1 | AAA |
| `#172B4D` on `#F7F8FA` | ≈13.2:1 | AAA |
| `#5E6C84` on `#FFFFFF` | ≈5.3:1 | AA normal |
| `#5E6C84` on `#F7F8FA` | ≈4.95:1 | AA normal (just) |
| `#2878D0` on `#FFFFFF` | ≈4.5:1 (estimate) | **Borderline — not an unconditional AA pass.** Not relied on for normal text; use `accent-strong` |
| `#2878D0` on `#F7F8FA` | ≈4.3:1 (estimate) | **Fails AA normal** — never accent text on canvas; graphics/large text only (3:1 threshold) |
| `#1F63B0` on `#FFFFFF` / canvas | ≈6.0 / 5.6:1 (estimate) | AA normal text (verify in 11.8) |
| `#B54708` on `#FFFFFF` | ≈5.4:1 | AA |
| `#B42318` on `#FFFFFF` | ≈6.6:1 | AA |
| `#1F7A4D` on `#FFFFFF` | ≈5.3:1 | AA |
| `#6B778C` on `#FFFFFF` | ≈4.5:1 | AA borderline — not for small body text; use for badges with `text-primary`, or `text-secondary` for captions |

**Required adjustment [D]:** `accent-strong` (`#1F63B0`) is the **default accent for normal-sized text** on `surface` and `canvas`. `accent` (`#2878D0`) is reserved for **graphical elements** — bars, chart series, borders, focus rings, active indicators — and for large text (≥18.66 px bold or ≥24 px regular, 3:1 threshold) only where its measured ratio meets that requirement. `accent` must **never** carry normal-sized text on canvas (≈4.3:1, below AA). The ratios above are estimates computed from the token values; **no borderline value is treated as an unconditional pass** — Stage 11.8 must remeasure every text/surface pair with a real contrast tool before sign-off.

### 8.2 Typography **[D]**

- **Font family:** system sans stack — `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`. No webfont, no new dependency. Streamlit's theme `font` setting may be limited to its named families; if exact stack control is required, a single scoped CSS rule is permitted in 11.2 (documented).
- **Monospace** (IDs, codes, formulas): `ui-monospace, SFMono-Regular, "Cascadia Code", Consolas, monospace`.

| Token | Size / line-height | Weight | Usage |
|---|---|---|---|
| `page-title` | 32 / 40 | 600 | `st.title` per page |
| `section-title` | 24 / 31 | 600 | `st.subheader` |
| `card-title` | 18 / 24 | 600 | Insight/segment card headings |
| `body` | 15 / 23 | 400 | Paragraphs |
| `body-small` | 14 / 21 | 400 | Tables, dense text |
| `caption` | 12.5 / 18 | 400 | Caveats, axes notes, captions |
| `metric-label` | 12.5 / 16 | 500, letter-spacing 0.02em | Metric labels |
| `metric-value` | 30 / 36 | 600 | Metric main values |
| `metric-value-small` | 22 / 28 | 600 | Secondary strip |
| `mono-id` | 14 / 20 | 500 | Customer IDs |

- Numeric values use tabular figures where supported.
- Sentence case for headings; no all-caps sentences (label tokens may be uppercase with letter-spacing).

### 8.3 Spacing **[D]**

4-px base: `2, 4, 8, 12, 16, 24, 32, 48, 64`.
- Page top padding 24; between sections 32; within section 16; card padding 16–20; metric gap 12; inline gap 8; caption top 8.

### 8.4 Borders, radius, elevation **[D]**

- Border: 1 px `border`; focus 2 px `accent` (non-text indicator, ≥3:1 — remeasure in 11.8); divider 1 px `grid`.
- Radius: badges/pills 999; inputs/buttons 6; cards 8; panels 12; charts 8.
- Elevation: flat by default; cards use border only; optional `0 1px 2px rgba(23,43,77,0.06)`. No shadows >8 px blur. No nested bordered containers beyond two levels.

### 8.5 Content width and layout grid **[D]**

- `layout="wide"`; content max width 1440 px with ≥24 px gutters; long prose blocks max 75 ch.
- 12-column conceptual grid; page padding 24; card gaps 16.
- Charts span their column; full-width tables use `width="stretch"`.

### 8.6 Sidebar and navigation **[D]**

- Surface white; right border 1 px; brand block 72–88 px tall: mark 32 px + "CustomerLens" (18/600) + descriptor (12.5, `text-secondary`); tagline in the expanded brand block only, not repeated on pages.
- Navigation: **six** radio options after Stage 11.2, **seven** after Stage 11.4; 40 px rows, radius 8, active `accent-subtle` + `text-primary`; option captions 12/16 `text-secondary`.
- Dataset form below navigation or above status (keep current order: form → nav); primary button filled `accent-strong` with a white label (≈6:1); `accent` is not used behind normal-sized button text.
- Analysis-status card: success/neutral status pill, three model lines, compact KPI list — no raw four-metric grid.
- Sidebar remains collapsible (Streamlit default); collapsed state must not hide the page title context.

### 8.7 Chart containers **[D]**

- Cards with white surface, 1 px border, radius 8, padding 16; chart title via section header above the card (not inside chart), caption directly under chart.
- Minimum chart height 240 px; horizontal bars auto-height by category count; max 14 categories before "top N" note.
- Charts never inside a bordered container that also contains a table (separate concerns).

### 8.8 Tables **[D]**

- Humanized headers via `label()`, numeric right-aligned, thousands separators, percent 1 decimal, Brier 4 decimals, IDs as text.
- Height ≤ 450 px; "Showing N of M" caption; no essential data only in horizontal scroll; curate columns per view (≤10 columns for primary tables, full detail in an expander or lower section).
- Empty table → shared empty state, never an empty bordered box.

### 8.9 Metric cards **[D]**

- Standard card: label (metric-label, secondary), value (metric-value, primary), optional context line (caption); fixed min-height 96 px; no deltas unless a genuine comparison exists (none in this retrospective app).
- Wrapped textual card (Stage 10.7 pattern): label + bold text value; used for long categorical values ("Calibrated probability", "At-or-above threshold").
- Status card: status pill + value + one-line meaning.
- Never truncate a categorical value; wrap instead.

### 8.10 Status indicators **[D]**

- Pill: 24 px height, radius 999, 12/500 text, subtle background + strong text colour.
- States: Computed/Available (success), Unavailable/Uncalibrated (warning), Future measurement (neutral), Noise/Unassigned (neutral), At-or-above threshold (accent-subtle/accent-strong), Below threshold (neutral-subtle/text-primary), Error (danger).
- Every pill carries text; colour is never the only signal.

### 8.11 Empty, loading, error states **[D]**

- Loading: existing spinner copy (analysis) and stability spinner retained; no skeleton dependency.
- Empty: standard sentence pattern "No X available for this view/analysis." with a next action where relevant.
- Error: surface message + expander with technical detail (`st.exception`), preserving current behaviour.
- Unavailable: explanation plus reason (calibration), never zero.

---

## 9. Shared component contracts

Contracts are behavioural specifications; implementations may adapt existing `views/shared.py` helpers. **Compatibility rule [D]:** helper names used by tests (`metrics`, `show_table`, `horizontal_bar_chart`, `bar_chart`, `scatter_chart`, `histogram`, `selection_details`, `insight_details`, `segment_names`, `customer_id_text`, `label`, `model_label`, `kpi_label`, `priority_order`) must either keep their signatures or have tests updated in the same stage.

| # | Component | Purpose | Required content | Optional content | Hierarchy | Responsive | Accessibility |
|---|---|---|---|---|---|---|---|
| 1 | `brand_header` | Product identity in sidebar | Mark, wordmark "CustomerLens", descriptor | Tagline | Mark+wordmark on one line; descriptor below | Stacks under 260 px sidebar width | Text remains when mark hidden; mark decorative |
| 2 | `page_header` | Page identity | Title, purpose sentence | Context caption (cohort/period) | Title 32, purpose 15 secondary, caption 12.5 | Title wraps, no truncation | Single page `<h1>` per page |
| 3 | `section_header` | Section boundary | Section title | Short description | H2, 32 px above / 12 below | Wraps | Sequential heading order |
| 4 | `metric_card` | Single KPI | Label, value | Context line | Label above value; 96 px min height | 3→2→1 columns | Value readable, no ellipsis |
| 5 | `text_metric_card` | Long categorical value | Label, full text value | Context line | Bold wrapped text, not `st.metric` | Wraps at any width | Full text in DOM |
| 6 | `status_card` | Status + meaning | Status pill, value/state, one-line meaning | Action link | Pill top, value, caption | Stacks | Text equivalent for colour |
| 7 | `callout_panel` | Caveat/guardrail | Message | Tone (info/warning/success) | Tinted surface, left border optional | Full width | `role` semantics via text, not colour |
| 8 | `chart_container` | Chart framing | Section title, chart, caption | Legend note, data-table expander | Title → chart → caption | Full column; min height 240 | Caption doubles as description |
| 9 | `table_container` | Table framing | Title, table | "Showing N of M" caption, download-free note | Title → table → caption | Horizontal scroll only as last resort | Headers humanized; no colour encoding |
| 10 | `filter_summary` | Active filters + reset | Human-readable filter summary, Reset button | Threshold/noise caption | Summary chips above results | Chips wrap | Keyboard-operable; reset is a real button |
| 11 | `status_indicator` | Inline state | Text + semantic tone | Icon/glyph | Pill or inline text | Inline wrap | Never colour-only |
| 12 | `methodology_panel` | Explanation block | Title, explanation, source note | Expand/collapse | Collapsed by default when long | Full width | Proper heading; text selectable |
| 13 | `empty_state` | No-data state | Message | Suggested action | Centered text, neutral surface | Full width | Announced as text |
| 14 | `error_state` | Failure state | User message | Expander with technical detail | Error colour, message, expander | Full width | Error text readable; details optional |

Additional contracts:

- **Filter group** (Explorer): three multiselects + slider + search; defaults unchanged; empty selection semantics unchanged.
- **Insight card**: segment name (cluster), strategy/priority caption, description, characteristics bullets, objective, actions, risks/opportunities two-column, rationale, KPIs. Uses `insight_details` semantics.
- **Cohort caption**: `full_history_caption` and `historical_caption` remain the canonical context lines; do not fork their wording per page.

---

## 10. Visualization standards

### 10.1 Rendering standard **[D]**

- **Vega-Lite becomes the primary chart standard** for all new/refactored analytical charts (bars, grouped bars, scatter, binned histograms, heatmap via `rect`). Rationale: existing Vega helpers already test specs; consistent typography, legends, tooltips, and theming; no new dependency.
- **`st.bar_chart` may be replaced** in Data Laboratory with the shared Vega bar helper (C). No data change; labels/frames already exist.
- **matplotlib** remains acceptable only where Vega lacks a clear benefit (current stability heatmap); if retained, it must adopt the shared font sizes/colours/grid and hide top/right spines. Final heatmap decision **[O]**.
- **Tooltips:** enabled by default (Vega); tooltips must show the same formatted units as tables.
- **No chart may encode a value not computed by the backend.**

### 10.2 Chart conventions

| Chart | Convention |
|---|---|
| Vertical/horizontal bar | Single category → horizontal; sorted descending; labelLimit 0 (full labels); `accent` fill for marks (chart text uses `text-primary`/`accent-strong`, never `accent`); no 3-D; value axis starts at 0 |
| Grouped horizontal bar | Color = feature; `yOffset`; legend bottom; ≤9 series |
| Scatter | x/y quantitative with human titles; size = customers; color = segment; legend bottom, 1 column; full labels |
| Histogram | Fixed binning exactly as computed (EDA: pre-binned; matplotlib hist: 25 bins); counts on y; no smoothing; probability histograms clamped 0–1 |
| Heatmap | Rows = segments, columns = features; shown values 2 decimals; diverging only if values are signed (indices are centered on 1.00 — use sequential + annotation, not diverging colour without a defined midpoint rule) |
| Model comparison | Table first; optional ranked bar of PR-AUC (primary selection metric) with ROC-AUC/F1 context; must state F1 tie-breaker |
| Reliability | Table mandatory; optional plot of mean predicted vs observed fraction per bin with y=x reference line and bin counts; empty bins shown as gaps/"Not available", never zero |
| Confusion matrix | 2×2 with explicit active/inactive row/column labels; counts; optional intensity fill keyed to counts |

### 10.3 Formatting

- Percentages: 1 decimal in narrative/cards (format-only placeholder `NN.N%`; no measured example); reliability/table percentages 1 decimal.
- Probabilities: 3 decimals for metrics, 1 decimal for customer detail (format-only placeholder `NN.N%`); threshold 3 decimals.
- Brier: 4 decimals; indices/scores 2–3 decimals per existing `column_format`.
- Counts: thousands separators; IDs as text without decimal suffix (`customer_id_text`).
- Missing/unavailable: "Not available" (existing), never 0 or blank; empty reliability bins preserved.

### 10.4 Captions

Every chart carries a caption stating units, scope, and interpretation. Captions are part of the component, not optional page text. Existing caveat captions must not be deleted during restyling.

### 10.5 New-chart classification

| Proposed visual | Class | Basis |
|---|---|---|
| Reliability plot with y=x | C | Existing bin fields |
| Visual confusion matrix | C | Existing counts |
| Model comparison ranking bar | C | Existing comparison columns |
| EDA chart conversion to Vega | C | Existing frames |
| ROC/PR curves | **D** | Requires new computation |
| Threshold slider / what-if | **D** | Requires new computation and policy change |
| Score-explanation per customer | **D** | Not implemented |

---

## 11. Interaction and state conventions

1. **Page selection** — radio `key="page"`; renaming values requires updating tests in the same stage.
2. **Filters (Explorer)** — keep keys and semantics exactly (`explorer_segments`, `explorer_countries`, `explorer_decision_categories`, `explorer_probability`, `explorer_search`, `selected_customer`). An optional "Reset filters" button clears these keys only; it is C and must not clear the analysis bundle. Empty selections still mean "no customers".
3. **Row cap** — results view remains `head(100)` after sorting by score desc; selection remains limited to those rows; caption preserved.
4. **Stability** — remains explicit on demand, cached by `(analysis_fingerprint, stability config)`; no auto-run; keep outcomes (successful/failed, ARI summaries, DBSCAN context).
5. **Analysis run** — unchanged: explicit "Run analysis"; cached by path/size/mtime; stale-source clearing unchanged.
6. **Navigation while results exist** — pages must not recompute the pipeline (existing test).
7. **Reruns** — presentation-only recomputation; no backend calls except on explicit analysis/stability actions.
8. **Session state** — no new global state except presentation toggles (e.g., selected EDA tab). Any new state key must be prefixed and documented.
9. **Feedback** — long actions use the existing spinner copy; errors use the shared error contract; no silent failures.
10. **Empty states** — standardized wording; every empty table/chart has a message; no decorative empty cards.
11. **Unavailable calibration** — explicit warning and uncalibrated score labels; no neutral styling that implies success.
12. **No interaction may change analytical outputs** (threshold, categories, filters, cap, model selection).

---

## 12. Responsive specification

**Target verification widths:** 1440, 1280, 1024, 768, 638 px (638 is the only width achievable in the current harness; desktop widths require an environment where Chromium survives or an owner-run browser).

| Behavior | 1440 / 1280 | 1024 | 768 | 638 |
|---|---|---|---|---|
| Metric cards | 3 or 4 per row | 2–3 per row | 2 per row | 1 per row |
| Two-column chart pairs | Side by side | Side by side | Stacked | Stacked |
| Sidebar | Expanded by default | Expanded | Collapsible | Collapsed overlay |
| Tables | Full curated columns | Curated columns | Horizontal scroll for detail | Scroll; primary table ≤5 columns visible |
| Long labels | Full, wrapped | Wrapped | Wrapped | Wrapped, never ellipsized |
| Chart sizing | Column width | Column width | Full width | Full width |
| Filters | 3-column row | 2 columns + full-width slider | Stacked | Stacked |
| Detail grids | 3 columns | 2 columns | 1–2 columns | 1 column |

**Implementation note [V]/[R]:** Streamlit columns are percentage-based flex columns that stack at its mobile breakpoint (~640 px); arbitrary breakpoints (e.g., 3→2 at 1024) require scoped CSS media queries. In 11.2 either (a) accept Streamlit's stacking and design cards to read well at 2/3 widths, or (b) add a single approved CSS block with explicit breakpoints. Choice is **[O]**; default recommendation is (a) plus conservative column counts at the page level.

**Status of verification [V]:** no desktop-width visual verification exists. Stage 11.8 must attempt 1440/1280/1024 and record actual results or repeat the documented limitation. **Do not claim verification that did not happen.**

---

## 13. Accessibility specification

| Requirement | Specification |
|---|---|
| Contrast | WCAG 2.1 AA: 4.5:1 normal text, 3:1 large text/graphics. `accent-strong` is the default accent for normal-sized text on `surface` and `canvas`; `accent` is restricted to graphics and large text that meets 3:1, never normal text on canvas. No borderline ratio is accepted without remeasurement in 11.8. |
| Heading hierarchy | One `st.title` per page; `st.subheader` for sections; card titles as H3-style; no bold-only pseudo-headings for structural sections |
| Keyboard | All native Streamlit controls (radio, multiselect, slider, text input, button, expander) remain keyboard-operable; new reset control is a real button; focus visible via 2 px accent ring |
| Focus order | Sidebar brand → form → navigation → page content in visual order |
| Chart descriptions | Every chart has a caption describing scope/units; where Streamlit supports it, provide text alternatives; figures are not the sole carrier of a number (tables/values also present) |
| Non-colour encoding | Status pills include text; series legends include labels; heatmap cells annotated with numeric values; noise labelled textually |
| Touch targets | ≥32 px height for interactive controls (Streamlit defaults typically meet this; verify) |
| Zoom/text scaling | Layout remains usable at 200% zoom; avoid fixed-height text containers |
| Motion | No custom animation; Streamlit spinner only |
| Tables | `st.dataframe` has framework-level limitations for cell-level screen-reader navigation; keep primary numbers in metric cards/captions so tables are supplementary |
| Errors | Error text is adjacent to context; expander hides only technical trace, not the message |
| Limitations explicitly acknowledged | No automated accessibility test exists; 11.8 adds a manual checklist (not a compliance certification) |

---

## 14. ML methodology presentation rules

### 14.1 Immutable analytics

Presentation work must not alter: eligibility and cleaning; customer features; clustering algorithms/parameters/assignments; selection criteria; profiles; churn target, cutoffs, window boundaries; calibration; threshold; customer filtering; evaluation metrics; historical methodology.

### 14.2 Caveat preservation registry

The following statements (or stronger, equivalent wording) must remain visible in the indicated contexts. Exact strings may be re-styled but not weakened; wording changes require test updates.

| Caveat | Where it must appear |
|---|---|
| Validation metrics/Brier/reliability are **in-sample** fit diagnostics, not independent evidence | Churn Intelligence diagnostics and validation metrics; ML Workflow evaluation |
| Test snapshot is the independent **retrospective** evaluation, not live scoring | Churn Intelligence; Introduction/Overview captions |
| Threshold is selected on validation, **frozen before test**, and defines both decision categories | Churn Intelligence; ML Workflow |
| When calibration is unavailable, scores are **uncalibrated model scores**, never probabilities | Churn Intelligence; Overview/Explorer wherever the label appears |
| Churn = no qualifying purchase in the 90-day window (gross-purchase inactivity proxy) | Churn Intelligence; ML Workflow |
| Snapshots overlap; repeated observations are **not independent** | Churn Intelligence; ML Workflow |
| DBSCAN noise is not a business segment; retained in customer records, excluded from profiles/insights/shares; counts reconcile | Segmentation, Churn historical segments, Insights, Explorer, Overview |
| Cluster ID is the stable identity; labels are descriptive and non-unique | Every surface that names segments |
| Shares use assigned, non-noise customers as denominator | Segmentation, Overview, Insights |
| Strategies are descriptive hypotheses, not causal uplift/ROI | Business Insights; Overview priorities |
| Feature importance is model-specific association, not causal effect | Churn Intelligence |
| Monetary values are workbook price units, not profit/LTV | Overview, EDA |
| EDA reports data as-is; no imputation/deletion/rewriting | Data Laboratory |
| Customer selection is capped at the top 100 filtered rows | Explorer |
| Historical segment membership is independent of full-history segmentation | Explorer, Overview, Churn |
| PR-AUC has no skill above prevalence | Churn Intelligence |

### 14.3 No invented capabilities

No LLM/chatbot/copilot; no real-time or production scoring; no new models, tuning UI, curves, thresholds, scores, forecasts, CLV, ROI, uplift, causal claims, campaign data, exports, or auth. Any such request is class **D** and out of scope.

### 14.4 Evidence traceability

Every displayed number maps to a bundle field or table listed in §6. If a section cannot be populated, show an empty/unavailable state rather than placeholder data.

---

## 15. Stage 11.2–11.9 implementation roadmap

Global rules for every stage: no edits to `src/cbsi/{data,preprocessing,features,clustering,churn,profiling,eda}/**` or `app/pipeline.py`; no dependency changes; no README change unless the stage explicitly lists it; preserve uncommitted Stage 10.2/10.5/10.7 work; run `pytest -q -m "not slow"`, `ruff check .`, `uv lock --check`, `uv pip check`; report exact diff scope; stop for review.

### 11.2 — Design system, theme, shared components, brand

- **Scope:** `[theme]` block; tokens module; brand header/sidebar; the **six existing destinations** under their final labels with `captions=` (radio; the ML Workflow page is **not** created here and no placeholder destination is added); component refactors (metric/text/status cards, callout, chart/table containers, filter summary); shared chart theme; keep all copy semantics.
- **Exclusions:** no page content redesign; **no new pages** (ML Workflow arrives with its page in 11.4); no navigation-framework migration; no analytics.
- **Likely files:** `.streamlit/config.toml`, `src/cbsi/app/theme.py` (new), `views/shared.py`, `main.py`, optional `assets/logo.svg`, tests that assert navigation names/helpers.
- **Dependencies:** none beyond approved 11.1.
- **Risks:** global helper change affects every page; navigation rename breaks tests; contrast regressions; Streamlit theme limits.
- **Acceptance:** theme applied; brand block renders; **6 nav items** with captions and no ML Workflow placeholder; all existing pages still render; no chart data changes; suite green; no analytics diff.
- **Automated tests:** full suite; navigation/page-name tests updated; component unit tests for wrapping/status.
- **Manual checks:** 638 px harness; sidebar expanded/collapsed; no truncation of categorical values.
- **Approval:** owner visual acceptance of shell + components.

### 11.3 — Intelligence Overview

- **Scope:** restructure `overview.py` per §7.1; hero/secondary KPI rows; focus cards; priorities; data-assurance summary.
- **Exclusions:** no new metrics; no cross-page computation; no KPI registry.
- **Likely files:** `views/overview.py`, tests asserting overview content.
- **Dependencies:** 11.2.
- **Risks:** copy-coupled tests; accidental duplication of other pages.
- **Acceptance:** above-the-fold hierarchy implemented; all values traceable; caveats retained; suite green.
- **Tests:** overview render and metric assertions; caption checks.
- **Manual:** narrow-width stacking; no ellipsized values.

### 11.4 — ML Workflow and Customer Segmentation

- **Scope:** **create the actual ML Workflow page** from existing `AnalysisBundle` fields (§7.2) and **add its radio item in the same stage**, completing the seven-page navigation; segmentation redesign (§7.3); `PAGES` → 7.
- **Exclusions:** no new computations; stability interaction unchanged; no ROC/PR/threshold tools; no placeholder page before the real one.
- **Likely files:** `main.py`, `views/workflow.py` (new), `views/segmentation.py`, navigation/page-list tests.
- **Dependencies:** 11.2, 11.3.
- **Risks:** duplication with Segmentation; page-count tests; candidate table width.
- **Acceptance:** **the seventh navigation item exists and renders the workflow page**; workflow steps traceable to `pipeline.py`; segmentation outputs identical; tests green.
- **Tests:** new workflow render test; updated page list (**6 → 7**); profile/comparison tests.
- **Manual:** both pages at 638 px; no hidden data.

### 11.5 — Churn Intelligence

- **Scope:** §7.4 restructure; wrapped score status; grouped health cards; optional reliability/confusion/comparison visuals (C); caption preservation.
- **Exclusions:** no recalibration; no threshold changes; no new curves.
- **Likely files:** `views/churn.py`, churn-copy tests.
- **Dependencies:** 11.2.
- **Risks:** highest copy-coupling; risk of weakening caveats; chart migration drift.
- **Acceptance:** all churn values unchanged; caveat registry satisfied; suite green.
- **Tests:** churn AppTests updated minimally; calibration label tests preserved.
- **Manual:** reliability table readability; empty-bin display.

### 11.6 — Customer Intelligence Explorer

- **Scope:** §7.5; two-pane detail layout; filter summary/reset (optional C); preserve cap/semantics.
- **Exclusions:** no change to filters, cap, search, ordering, selection fallback; no export.
- **Likely files:** `views/explorer.py`, `views/shared.py`, explorer tests.
- **Dependencies:** 11.2.
- **Risks:** state-key regressions; accidentally changing cap; dense metric grid.
- **Acceptance:** filter/search/cap behaviour identical; detail complete; suite green.
- **Tests:** explorer filter/selection/noise tests.
- **Manual:** long customer IDs, empty results, noise customer.

### 11.7 — Business Insights and Data Laboratory

- **Scope:** §7.6 priority grouping and KPI panel; §7.7 tabbed Data Laboratory; chart consolidation.
- **Exclusions:** no new EDA analyses; no strategy changes; no KPI additions.
- **Likely files:** `views/insights.py`, `views/eda.py`, EDA/insights tests.
- **Dependencies:** 11.2.
- **Risks:** EDA chart spec changes; tab state; wide tables.
- **Acceptance:** every existing EDA section reachable; values unchanged; KPI statuses intact; suite green.
- **Tests:** EDA section tests; insights/KPI tests.
- **Manual:** tab navigation at 638 px; product/geography table overflow.

### 11.8 — Responsive, usability, and accessibility verification

- **Scope:** verification at 1440/1280/1024/768/638 where achievable; contrast measurement; keyboard pass; long-label wrapping; chart label collisions; fix in-scope presentation defects.
- **Exclusions:** no analytics; no new features.
- **Likely files:** presentation files only if fixes are needed.
- **Dependencies:** 11.3–11.7.
- **Risks:** desktop browser unavailable (known); fixing defects may touch multiple pages late.
- **Acceptance:** documented evidence per width or documented limitation; contrast table filled; checklist completed.
- **Tests:** full suite; no visual-regression framework exists (not added).
- **Manual:** the core of this stage.
- **Approval:** owner accepts evidence (or limitation) and residual issues.

### 11.9 — Full regression and ML methodology integrity audit

- **Scope:** full suite/ruff/lock/pip; verify no analytics diffs; deterministic output comparison against the pre-11.2 bundle; dataset hash; caveat registry audit; final report.
- **Exclusions:** no feature work.
- **Likely files:** verification only.
- **Dependencies:** 11.2–11.8.
- **Risks:** silent semantic drift; test coverage gaps in copy.
- **Acceptance:** identical analytical outputs; suite green; protected hashes unchanged; no unrelated files.
- **Tests:** `pytest -q -m "not slow"`; optionally the opt-in real-workbook test; ruff; lock/pip.
- **Manual:** diff-scope review; bundle equality script (read-only, fixture-based).

---

## 16. Acceptance criteria

### 16.1 Product-level

1. Six pages navigable after Stage 11.2 and seven after Stage 11.4, each with one clear purpose and above-the-fold answer; no placeholder destination exists at any point.
2. CustomerLens identity applied consistently (wordmark, palette, typography) without external assets or dependencies.
3. No categorical value truncated; long values wrap.
4. Every chart has units, scope, and caption; no chart data changed.
5. All caveats in §14.2 present and understandable.
6. No duplicated analytical content between pages beyond deliberate summaries.
7. ML Workflow contains no new computation and no implied orchestration engine.
8. Explorer cap, filters, and semantics unchanged.
9. Empty/unavailable/error states explicit and consistent.
10. No invented features or capabilities anywhere in the UI.

### 16.2 Technical

1. `pytest -q -m "not slow"` green (test count may grow; no removals of analytical assertions).
2. `ruff check .`, `uv lock --check`, `uv pip check` green.
3. No changes to protected analytics modules or `pipeline.py`.
4. Deterministic bundle outputs identical before/after presentation work (fixture comparison).
5. `pyproject.toml`, `uv.lock`, workbook, and README unchanged (unless README explicitly approved).
6. No staged/committed changes without owner instruction.

### 16.3 Accessibility/responsive

1. Contrast table verified; no failing text pair in production tokens.
2. Status never colour-only.
3. Keyboard path through sidebar and primary controls works.
4. Widths 1440/1280/1024/768/638 checked or limitation documented.
5. No horizontal page scroll at 1024+; tables scroll internally only when necessary.

---

## 17. Risks and mitigations

| ID | Risk | Mitigation |
|---|---|---|
| R1 | Desktop visual verification impossible (known) | Document; verify narrow harness; owner-run check; never claim unperformed verification |
| R2 | Copy-coupled AppTest failures | Per-stage test updates; preserve analytical assertions |
| R3 | Methodology drift via text edits | Caveat registry; 11.9 integrity audit; no backend diffs; bundle equality |
| R4 | Streamlit theming limitations (metric typography, breakpoints) | Component wrappers; accept limits; scoped CSS only if approved |
| R5 | Navigation rename/migration breakage | Radio retained; six-item rename and tests updated in 11.2; seventh item added with its page in 11.4; st.navigation deferred |
| R6 | Chart consolidation alters presentation or hides data | One chart at a time; specs tested; tables remain source of truth |
| R7 | Scope creep (curves, exports, threshold tools) | Class D gate; owner approval required |
| R8 | Duplicate content between Workflow and owning pages | Non-duplication map enforced in review |
| R9 | Accessibility regressions | Token contrast checks; non-colour encoding; 11.8 checklist |
| R10 | Performance regressions | Cached bundle; no computation in views; keep stability opt-in |
| R11 | Brand overreach | Portfolio-identity disclaimer; no legal/commercial claims |
| R12 | README ambiguity after UI changes | README updates only if explicitly approved; otherwise leave and note staleness |

---

## 18. Explicit non-goals

- LLM, chatbot, AI copilot, natural-language querying.
- Live, real-time, streaming, or production scoring/APIs.
- New models, algorithms, hyperparameters, tuning UI, feature selection.
- ROC/PR curves, threshold simulators, or any new derived metric.
- Forecasts, CLV, ROI, uplift, causal inference, campaign-response prediction.
- New composite scores (e.g., customer health).
- Exports, downloads, report generation, PDFs, notifications.
- Authentication, users, roles, databases, persistence.
- Geospatial maps, product recommendation engines.
- Dark mode in Stage 11.2 (light-only initial theme).
- Deployment, publication, or commercial-brand claims.
- Changes to README, dependencies, config beyond the approved theme block, or analytics code.
- Fabricated screenshots, benchmark numbers, or verification claims.

---

## 19. Open decisions requiring owner approval

1. **ML Workflow page — resolved by owner review:** create the real page in **Stage 11.4** from existing bundle fields and add its navigation item in the same stage; no placeholder destination is introduced in 11.2–11.3. **[D]**
2. **Navigation framework:** confirm radio + captions for Stage 11 (recommended) or approve a dedicated `st.navigation` migration sub-stage. **[O]**
3. **Breakpoint handling:** accept Streamlit stacking (recommended) or approve one scoped CSS media-query block for 3→2 at ~1100 px. **[O]**
4. **Chart consolidation scope:** confirm replacing `st.bar_chart`/matplotlib charts with Vega where beneficial, or keep matplotlib for heatmap/histograms. **[O]**
5. **Optional C visuals:** approve reliability plot, visual confusion matrix, and model-ranking chart (existing data only). **[O]**
6. **Priority counts** on Business Insights (trivial derived count) — include or omit. **[O]**
7. **Logo asset:** inline SVG vs `assets/logo.svg` + `st.logo`. **[O]**
8. **Page icon/favicon:** choose mark or defer. **[O]**
9. **README updates:** whether a later stage may update page names/methodology wording. **[O]**
10. **Explorer enhancements:** confirm the 100-row cap and absence of export for this iteration. **[O]**
11. **Dark mode:** confirm light-only for Stage 11. **[O]**
12. **CustomerLens naming in the browser tab** ("CustomerLens — Behavioural Segmentation & Predictive Customer Intelligence") vs retaining the current technical title. **[O]**

---

## Appendix A — Field-to-surface traceability (implementation reference)

| Displayed item | Source field | Owning page(s) |
|---|---|---|
| Category distribution (executive strip) | `bundle.decision_distribution` | Overview |
| Segment size/share | `profiles.summary[customer_count, customer_share]` | Overview, Segmentation |
| Monetary contribution | `profiles.summary[monetary_total]` | Overview, Segmentation |
| Highest-risk segment | `segment_churn` mean score | Overview |
| Priorities | `current.insights`, `PRIORITIES` | Overview, Insights |
| Eligibility/quality | `metadata`, `quality`, `eda.quality_*` | ML Workflow, Data Laboratory, Overview (summary) |
| Candidate comparison | `selection.comparison` | ML Workflow, Segmentation (expander) |
| Selection rationale | `selection.rationale`, `selected` | ML Workflow, Segmentation |
| Stability report | `build_stability_report` output | Segmentation |
| Profiles/details | `profiles.summary`, `customers` | Segmentation |
| Segment comparison | summary mean/median/index | Segmentation |
| Temporal design | `temporal_summary`, `customer_overlap`, `TARGET_*` | Churn, ML Workflow |
| Calibration/threshold | `churn_decision` | Churn, ML Workflow (summary) |
| Model comparison | `churn_selection.comparison` | Churn, ML Workflow |
| Test metrics/confusion | `test_metrics` | Churn |
| Reliability/Brier | `*_diagnostics` | Churn |
| Importance | `feature_importance` | Churn |
| Decision categories | `decision_distribution`, `predictions` | Churn |
| Historical segment churn | `segment_churn` | Churn |
| Customer records | `scored_customers` | Explorer |
| KPI definitions | `kpi_frame`, `KPI_REGISTRY` | Insights |

## Appendix B — State-key inventory (must remain stable unless a stage explicitly migrates)

`dataset_path`, `analysis_bundle`, `analysis_fingerprint`, `analysis_error`, `page`, `segment_statistic`, `segment_comparison_features`, `segmentation_histogram_feature`, `run_stability`, `stability_results`, `stability_key`, `current_candidate_algorithms`, `historical_candidate_algorithms`, `explorer_segments`, `explorer_countries`, `explorer_decision_categories`, `explorer_probability`, `explorer_search`, `selected_customer`.

## Appendix C — Test surfaces likely to change with presentation work

- Navigation/page names: `tests/test_app.py` (page radio values), `tests/test_app_stability_noise.py`.
- Copy assertions: `tests/test_app.py` (churn/overview/insights captions), `tests/test_app_presentation.py` (labels, chart specs, wrapped metrics).
- Page lists/counts: any test iterating `PAGES`.
- Unchanged: all analytics tests under `tests/test_{data_*,preprocessing,features,clustering*,churn*,profiling,insights,kpis,eda,selection,segment_identity,noise_handling,app_pipeline,real_workbook}.py`.

## Appendix D — Brand mark geometry description (no asset created here)

- 32×32 viewBox; rounded tile 32×32, radius 8, fill navy.
- Outer "C": white ring segment spanning ~270° (gap on the right), stroke width ~4.
- Lens: white circle of diameter ~10 centred slightly right of the C opening, with a 2 px navy inner ring to suggest an aperture.
- Accent dot: 3 px filled circle at the lens centre offset by 1 px, fill accent blue (or accent-strong for contrast).
- Clear space: 4 px minimum around the mark; wordmark baseline aligned to mark centre.
