# CustomerLens — Customer Behaviour Segmentation & Insight Discovery Platform

# LOVELY PROFESSIONAL UNIVERSITY

**CSE276 — ARTIFICIAL INTELLIGENCE FOUNDATIONS**

# CustomerLens

### Customer Behaviour Segmentation & Insight Discovery Platform

*Understand customers. Discover patterns. Predict what comes next.*

A project report submitted in partial fulfilment of the requirements of the course CSE276 — Artificial Intelligence Foundations

**Course Faculty:** Mrs/Ms Ramanjeet Kaur Dhaliwal

**Project Team:** Ankit Kumar (12522581), John Mathew S (12520767), Sumit Vishwakarma R (12521181)

November 2026

---

---

# Certificate

This is to certify that the project report entitled **CustomerLens — Customer Behaviour Segmentation and Insight Discovery Platform**, submitted in partial fulfilment of the requirements of the course **CSE276 — Artificial Intelligence Foundations** at Lovely Professional University, is a record of work carried out by the team listed below under my supervision and guidance.

The work presented in this report is original to the best of my knowledge. It has not been submitted elsewhere for the award of any other degree or diploma.

**Table 1.** Team members named on the certificate.

| Name | Registration number | Role in the project |
|---|---|---|
| Ankit Kumar | 12522581 | Team Leader |
| John Mathew S | 12520767 | Team Member |
| Sumit Vishwakarma R | 12521181 | Team Member |

Course Faculty: Mrs/Ms Ramanjeet Kaur Dhaliwal

# Declaration

We hereby declare that the project report entitled **CustomerLens — Customer Behaviour Segmentation and Insight Discovery Platform** is our own work. It has been prepared for the course CSE276 — Artificial Intelligence Foundations at Lovely Professional University.

We further declare that:

- the analysis reported here was produced by running the project code on the Online Retail II dataset described in Chapter 4;

- every number, table and figure in this report was generated from that run and is identified as such;

- material taken from published sources is acknowledged in the text and listed in the References;

- the report does not contain material previously published or written by another person, except where due acknowledgement is made.

**Table 2.** Team members included in the project declaration.

| Name | Registration number |
|---|---|
| Ankit Kumar | 12522581 |
| John Mathew S | 12520767 |
| Sumit Vishwakarma R | 12521181 |

# Acknowledgement

We express our sincere gratitude to **Mrs/Ms Ramanjeet Kaur Dhaliwal**, course faculty for CSE276 — Artificial Intelligence Foundations, for the guidance, structure and feedback that shaped this project. The emphasis on measurable evidence, explicit assumptions and honest reporting of limitations has influenced every chapter of this report.

We thank Lovely Professional University for providing the academic environment and computing facilities that made the work possible. We also acknowledge the UCI Machine Learning Repository for publishing the Online Retail II dataset under an open licence, which allowed the analysis to be reproduced end to end.

Finally, we thank each member of the team for the sustained collaboration across data engineering, modelling, interface development and documentation. The project was delivered as a single integrated codebase, and the contribution record in Chapter 2 reflects the agreed allocation.

# Abstract

Customer behaviour in retail is uneven: a small minority of buyers generates most of the revenue, a substantial minority of accounts purchase only once, and a large share of the customer base quietly stops buying. A manager cannot act on an abstract cluster identifier, and a churn probability without a segment context is difficult to operationalise. This project builds **CustomerLens**, an analytical prototype that converts raw transaction records into named customer segments, a calibrated inactivity-risk score, and a set of cost-aware recommended actions presented through an interactive dashboard.

The study uses the **Online Retail II** dataset published by the UCI Machine Learning Repository: 1,067,371 transaction rows covering 1 December 2009 to 9 December 2011 for a United Kingdom based online gift retailer. A documented classification order removes exact duplicates (34,335 rows), anonymous rows without a customer identifier (235,151), returns and cancellations (18,390) and rows with invalid prices (70), leaving 779,425 eligible purchase rows, 36,969 invoices, 5,878 identified customers and GBP 17,374,804.27 of monetary value. Nine numeric clustering features are engineered from recency, frequency, monetary value, quantity, basket composition, product breadth and purchase span. Return behaviour, tenure, lifecycle stage and country are retained as descriptive features.

Segmentation evaluates 46 candidate solutions across K-Means, agglomerative Ward clustering and DBSCAN, screens them for degenerate structure, and ranks the survivors on silhouette, Calinski–Harabasz and Davies–Bouldin criteria. The selected solution is K-Means with two clusters (silhouette 0.347, Calinski–Harabasz 4,226.1, Davies–Bouldin 1.074). A stability audit over ten 80% subsamples gives a mean Adjusted Rand Index of 0.980. The clusters separate a lower-value, infrequent group (49.7% of customers, 7.3% of revenue) from a higher-value, frequent group (50.3% of customers, 92.7% of revenue).

Churn is defined as 90 days of inactivity and modelled on three consecutive temporal snapshots. Gradient Boosting is selected on validation PR-AUC (0.897), calibrated with a Platt sigmoid, and operated at a validation-tuned threshold of 0.3436. On the untouched test snapshot the model reaches PR-AUC 0.820, ROC-AUC 0.797, recall 0.962 and precision 0.653, with a Brier score of 0.197 against a prevalence baseline of 0.246. The report is explicit that the repeated snapshots reuse largely the same customers, that segments are descriptive rather than causal, and that the system is an analytical prototype rather than a production service.

# Abbreviations

**Table 3.** Abbreviations used throughout the report.

| Abbreviation | Expansion |
|---|---|
| AOV | Average order value |
| ARI | Adjusted Rand Index |
| CH | Calinski–Harabasz index |
| DB | Davies–Bouldin index |
| DBSCAN | Density-Based Spatial Clustering of Applications with Noise |
| EDA | Exploratory data analysis |
| F1 | Harmonic mean of precision and recall |
| GB | Gradient Boosting |
| KPI | Key performance indicator |
| LR | Logistic Regression |
| PR-AUC | Area under the precision–recall curve |
| RF | Random Forest |
| RFM | Recency, Frequency, Monetary value |
| ROC-AUC | Area under the receiver operating characteristic curve |
| TN / FP / FN / TP | True negatives, false positives, false negatives, true positives |

---

## Table of Contents

- Certificate
- Declaration
- Acknowledgement
- Abstract
- Abbreviations
- 1. Introduction
    - 1.1 Background and Motivation
    - 1.2 Problem Statement
    - 1.3 Objectives
    - 1.4 Scope and Boundaries
    - 1.5 Report Organisation
- 2. Team and Responsibilities
    - 2.1 Team Composition
    - 2.2 Planned Allocation and Implemented System
    - 2.3 Working Method and Handoffs
    - 2.4 Contribution Statement
- 3. Requirements
    - 3.1 Business Requirements
    - 3.2 Functional Requirements
    - 3.3 Non-Functional Requirements
    - 3.4 Data Contracts
    - 3.5 Out of Scope
- 4. Dataset
    - 4.1 Source and Licence
    - 4.2 Structure
    - 4.3 Schema
    - 4.4 Analytical Scope
    - 4.5 Limitations of the Data
- 5. Data Quality and Preprocessing
    - 5.1 Classification Order
    - 5.2 Row Waterfall
    - 5.3 Returns
    - 5.4 Exploratory Findings
- 6. Feature Engineering
    - 6.1 Design Principle
    - 6.2 RFM Core
    - 6.3 Behavioural Features
    - 6.4 Distributions and Skew
    - 6.5 Correlation
    - 6.6 Transformation
- 7. Segmentation
    - 7.1 Approach
    - 7.2 Eligibility Screening
    - 7.3 Selection Criterion
    - 7.4 Selected Solution
    - 7.5 Stability Audit
    - 7.6 Segment Profiles
    - 7.7 Interpretation
- 8. Churn Prediction
    - 8.1 Problem Formulation
    - 8.2 Temporal Snapshot Design
    - 8.3 Features and Preprocessing
    - 8.4 Model Comparison
    - 8.5 Calibration
    - 8.6 Operating Threshold
    - 8.7 Test Evaluation
    - 8.8 Reliability
    - 8.9 Feature Importance
    - 8.10 What the Model Does and Does Not Say
- 9. Integrated Customer View
    - 9.1 Why Combine the Two Views
    - 9.2 Historical Segmentation
    - 9.3 Segment-Level Inactivity Risk
    - 9.4 Decision Distribution
    - 9.5 What the Integrated View Supports
    - 9.6 Boundaries of the Integrated View
- 10. System Architecture
    - 10.1 Overview
    - 10.2 Pipeline Stages
    - 10.3 Module Map
    - 10.4 The Analysis Bundle and Session Cache
    - 10.5 Determinism and Configuration
    - 10.6 Non-Goals
- 11. Dashboard and Presentation
    - 11.1 Purpose and Constraints
    - 11.2 The Six Destinations
    - 11.3 Interaction and State
    - 11.4 The Customer Explorer
    - 11.5 The Data Laboratory
    - 11.6 Graceful Degradation
    - 11.7 A Note on Figures
- 12. Segment Playbook and Strategy
    - 12.1 From Measurement to Strategy
    - 12.2 The Derivation Rule
    - 12.3 Playbook for the Higher-Value Segment
    - 12.4 Playbook for the Lower-Value Segment
    - 12.5 The KPI Registry
    - 12.6 Priority and Cost Discipline
    - 12.7 Evaluating a Strategy Honestly
- 13. Testing, Verification and Limitations
    - 13.1 Test Strategy
    - 13.2 Test Inventory
    - 13.3 What the Tests Guarantee, and What They Do Not
    - 13.4 Reproduction Procedure
    - 13.5 How This Report Was Verified
    - 13.6 Limitations
    - 13.7 Threats to Validity
- 14. Conclusion and Future Work
    - 14.1 Summary of Findings
    - 14.2 Contributions
    - 14.3 Future Work
    - 14.4 Closing Statement
- References
- Appendix A. Repository Map and Reproduction
    - A.1 Repository Layout
    - A.2 Reproduction Checklist
    - A.3 Environment
- Appendix B. Clustering Candidate Results
    - B.1 Leading Eligible Candidates
    - B.2 The DBSCAN Counter-Example
- Appendix C. Supplementary Figures
- Appendix D. Document Production Notes
    - D.1 Sources of Every Number
    - D.2 Figures
    - D.3 What Was Not Performed
    - D.4 Typesetting

---

## List of Figures

- Figure 1 — Planned allocation of responsibilities and the integration path. The diagram records the agreed 40/30/30 split and the shared data contracts through which the three workstreams were combined into one pipeline.
- Figure 2 — Row eligibility waterfall. Each floating bar removes the rows attributed to one quality rule; the dashed connectors carry the running total. The eligible base is 779,425 rows, or 73.0% of the raw workbook.
- Figure 3 — Monthly order volume and revenue. The November peaks and the partial final month are visible, and the two years follow a similar seasonal shape.
- Figure 4 — Cumulative revenue share by customer percentile. The curve rises steeply in the first decile and flattens thereafter.
- Figure 5 — Revenue by country for the largest markets. The United Kingdom dominates by an order of magnitude, and several smaller markets show high mean order values consistent with wholesale purchasing.
- Figure 6 — Feature engineering workflow. Transactions are classified, filtered to a pre-cutoff window, reduced to RFM and behavioural features, and transformed for clustering.
- Figure 7 — Distribution of the nine clustering features. The heavy right tails motivate the logarithmic transform applied before scaling.
- Figure 8 — Correlation matrix of the numeric features. The frequency, active-day and span block is almost collinear, and monetary value is closely tied to quantity.
- Figure 9 — Eligible clustering candidates ranked by silhouette, with the selected solution highlighted. Silhouette declines monotonically for K-Means as k increases, which is typical of a genuinely broad two-group structure.
- Figure 10 — Customer share and revenue share by segment. The two segments are almost equal in size but differ by a factor of thirteen in revenue contribution.
- Figure 11 — Relative index heatmap. Values above 1 indicate above-average behaviour and values below 1 indicate below-average behaviour; the two segments are close to mirror images.
- Figure 12 — Customers plotted on recency and monetary value, coloured by segment. The higher-value segment occupies the recent, high-spend region; the lower-value segment extends into the long-inactive tail.
- Figure 13 — Churn workflow. Observations are truncated at an exclusive cutoff, labelled from the following 90-day window, compared across three classifiers on validation data, calibrated, and evaluated once on the held-out test snapshot.
- Figure 14 — Timeline of the three temporal snapshots. Each observation window ends where the next prediction window begins, and the test snapshot is never used for selection.
- Figure 15 — Validation comparison of the three churn classifiers. Bars show PR-AUC, ROC-AUC and F1 side by side; the differences are small, and the default threshold is used for this comparison only.
- Figure 16 — Validation precision, recall and F1 as a function of the decision threshold. The selected threshold of 0.3436 sits just past the point where recall begins to fall, which is why recall is high and precision is moderate.
- Figure 17 — Confusion matrix on the historical test snapshot at the frozen threshold. Most inactive customers are correctly flagged; the cost is a large false-positive block among active customers.
- Figure 18 — Distribution of calibrated scores on the test snapshot, split by observed outcome. The two distributions overlap substantially between 0.2 and 0.6, which is where threshold choice actually matters.
- Figure 19 — Reliability diagram for the validation and test snapshots. The validation curve tracks the diagonal closely; the test curve sits below it in the mid-range, showing the effect of the lower test prevalence.
- Figure 20 — Impurity-based feature importance of the selected Gradient Boosting model. Purchase recency and the number of active days dominate, which is consistent with an inactivity target defined on recency.
- Figure 21 — Observed inactivity rate and mean predicted risk by historical segment. The lower-value segment carries both the higher predicted risk and the higher observed churn rate.
- Figure 22 — Layered architecture of the CustomerLens package. Each layer depends only on the layers below it, and the two modelling sub-packages are independent of each other, which is what allows segmentation and churn to be validated separately.
- Figure 23 — End-to-end analysis workflow. The workbook is ingested and classified, features are built as of a cutoff, candidate segmentations are screened and ranked, the winner is audited for stability, churn snapshots are constructed and modelled, and the outputs are assembled into one bundle for the dashboard.
- Figure 24 — Repeat-purchase status and lifecycle mix of the eligible customer base, as presented in the Data Laboratory and referenced on the overview page.
- Figure 25 — Return behaviour across the customer base. Returns are a normal part of trading for a large minority of customers rather than a marker of a small problem group.
- Figure 26 — Revenue by product for the highest-earning stock codes. The catalogue is broad and no single product dominates, which is why customer behaviour rather than assortment is the segmentation basis.
- Figure 27 — Box plots of Recency, order frequency and monetary value on the raw scale (top) and after the log1p transform (bottom). The raw scale crowds almost every customer into the first few per cent of each axis; after the transform the spread becomes visible, which is why the pipeline transforms before scaling.

---

## List of Tables

- Table 1 — Team members named on the certificate.
- Table 2 — Team members included in the project declaration.
- Table 3 — Abbreviations used throughout the report.
- Table 4 — Team composition and the agreed contribution allocation.
- Table 5 — Functional requirements and the module that implements each one.
- Table 6 — Worksheet coverage of the Online Retail II workbook.
- Table 7 — Canonical transaction schema with missing-value counts measured on the raw input.
- Table 8 — Eligible purchase scope and usable return scope.
- Table 9 — Row classification waterfall from raw input to the eligible purchase base.
- Table 10 — Largest countries by customer-level revenue.
- Table 11 — Repeat-purchase behaviour and lifecycle composition of the eligible customer base.
- Table 12 — Customer-level features and the role each plays in the analysis.
- Table 13 — Skewness and interquartile-range outlier counts for the numeric features.
- Table 14 — Eligibility screening criteria applied before any candidate is ranked.
- Table 15 — Eligible clustering candidates ranked by the equal-weight metric rank sum.
- Table 16 — Selection stability across ten 80% subsamples.
- Table 17 — Selected segment profiles at the full-history cutoff.
- Table 18 — Relative indices for the selected segments; 1.0 equals the customer-base average.
- Table 19 — Temporal snapshot construction. The windows abut but do not overlap; prevalence rises in validation and falls in test. *Obs.* and *Pred.* refer to the observation and prediction windows; *tx* counts transactions and *Prev.* is the inactive share.
- Table 20 — Customer overlap between consecutive snapshots. Every training customer reappears later, so the snapshots are not independent cohorts.
- Table 21 — Validation comparison of the three churn classifiers at the default 0.5 probability cut.
- Table 22 — Calibrated Gradient Boosting at the selected validation threshold of 0.3436.
- Table 23 — Historical test performance of the calibrated model at the frozen threshold.
- Table 24 — Confusion-matrix counts on the historical test snapshot.
- Table 25 — Reliability bins: mean predicted probability against the observed inactive fraction.
- Table 26 — Impurity-based feature importance for the selected Gradient Boosting model.
- Table 27 — Selection summary for the historical segmentation fitted at the test observation cutoff.
- Table 28 — Historical segment profiles at the 10 September 2011 cutoff.
- Table 29 — Inactivity risk by historical segment on the test snapshot.
- Table 30 — Decision distribution of the 5,281 test customers at the frozen threshold.
- Table 31 — Module map of the cbsi package.
- Table 32 — Determinism and configuration parameters.
- Table 33 — The six dashboard destinations and what each presents.
- Table 34 — Strategy derivation rule. The conditions are tested in order and the first match determines the category.
- Table 35 — Recommended actions, risks and measures for the higher-value segment.
- Table 36 — Recommended actions, risks and measures for the lower-value segment.
- Table 37 — KPI registry. Thirteen indicators are computed from the workbook; four are marked *Future* because they require future measurement.
- Table 38 — Test modules and the number of tests each contributes.
- Table 39 — Consolidated limitations, their consequence for the claims made here, and where each is addressed.
- Table 40 — Top-level repository layout.
- Table 41 — The ten highest-ranked eligible candidates. The selected solution is rank 1.
- Table 42 — The highest-silhouette DBSCAN candidate, rejected on structural grounds.

---

# 1. Introduction


## 1.1 Background and Motivation

Retail transactions are one of the richest records a business produces, yet they are rarely used as decision inputs. A transaction log records what was bought, when, by whom and at what price; aggregated over two years it describes how a customer relationship evolved. The analytical problem is not the absence of data but the absence of structure: thousands of individual purchase histories must be reduced to a small number of groups that a commercial team can name, discuss and act upon.

Two questions dominate customer analytics in this setting. The first is descriptive: which kinds of customers exist, and what distinguishes them? The second is predictive: which customers are about to stop buying? Both questions are usually answered separately, by separate teams, with separate definitions. The consequence is familiar. A segmentation model produces clusters labelled 0, 1 and 2; a churn model produces a probability between zero and one. Neither output tells a manager what to do on Monday morning.

CustomerLens was built to close that gap. It treats segmentation, churn prediction and business strategy as one pipeline with shared definitions, shared data contracts and a single presentation layer. Every customer receives a segment, a calibrated inactivity-risk score, a decision category and a recommended action, and every one of those quantities can be traced back to the transaction rows that produced it.

## 1.2 Problem Statement

The dataset describes an online gift retailer whose revenue is highly concentrated and whose customer base is largely inactive by the end of the observation period. Three specific problems follow.

First, **the customer base is heterogeneous in a way that averages hide**. The mean monetary value per customer is GBP 2,955.90 while the median is GBP 867.74, and the top ten percent of customers account for 63.9% of customer monetary value. A single "average customer" description is therefore misleading; the business needs segments with measurable, comparable profiles.

Second, **inactivity is the dominant outcome**. Of 5,878 eligible customers, 2,401 (40.8%) are classified as Dormant by the project's lifecycle rule and 1,623 (27.6%) purchased only once. Any retention effort that treats all customers identically will spend most of its budget on customers who will not respond.

Third, **model output is not a decision**. A probability of 0.62 is not an action. To be useful, the score must be calibrated, converted into a decision at an explicit threshold, and paired with a strategy whose cost is proportionate to the value at stake.

The project therefore asks: can a reproducible analytical pipeline produce segments that are stable and interpretable, an inactivity score that is calibrated and honestly evaluated, and a strategy layer that a non-technical manager can use without misreading the evidence?

## 1.3 Objectives

The project pursues six objectives.

- Build a reproducible transaction pipeline that classifies every raw row into exactly one category and documents the order of classification.

- Engineer customer-level behavioural features that describe value, intensity, breadth and return behaviour without leaking future information.

- Compare clustering algorithms systematically, screen degenerate solutions, and select a partition using explicit internal criteria and a stability audit.

- Predict 90-day inactivity with a temporal train–validation–test design, calibrate the selected model and choose an operating threshold on validation data only.

- Translate statistical output into named segments, priorities and recommended actions, each linked to the measurement that justified it.

- Present the results in an interactive dashboard that works with any number of segments and degrades gracefully when data are missing.

## 1.4 Scope and Boundaries

The scope of the report is the analysis that the repository actually performs. The system reads one workbook, builds one feature table, fits one selected segmentation, fits one selected churn model and serves six dashboard destinations. It does not include customer acquisition data, marketing campaign history, product cost, competitor information or demographic attributes, because the dataset does not contain them.

Several boundaries are stated at the outset and are repeated wherever the corresponding result appears, because removing them would misrepresent the evidence.

> **Boundaries of the evidence.** The temporal snapshots overlap heavily: all 4,611 training customers appear in validation and in test. The metrics therefore describe performance on later behaviour of largely the same customers, not on a genuinely independent cohort. Segmentation is descriptive and is not used as a causal instrument. Strategies are hypotheses derived from measured associations, not proven interventions. No uplift, return on investment or production-readiness claim is made anywhere in this report.

The system is an analytical prototype. It runs locally, requires a manual action to start the analysis, stores results in a session cache, and has no authentication, no export facility, no live scoring service and no forecasting component.

## 1.5 Report Organisation

Chapter 2 records the team structure and the relationship between the planned allocation and the delivered system. Chapter 3 defines requirements. Chapter 4 describes the dataset and its limitations. Chapter 5 documents data quality and preprocessing, and Chapter 6 documents feature engineering. Chapters 7 and 8 present the segmentation and churn methodologies and results. Chapter 9 integrates the two views. Chapters 10 and 11 describe the system architecture and the dashboard. Chapter 12 converts the analysis into a segment playbook. Chapter 13 reports testing, verification and limitations, and Chapter 14 concludes. References and four appendices follow.

# 2. Team and Responsibilities


## 2.1 Team Composition

The project was delivered by three students. The contribution percentages below are the allocation agreed at the start of the project and recorded in the team briefing; they describe planned responsibility, not a measured audit of lines of code or commit counts.

**Table 4.** Team composition and the agreed contribution allocation.

| Member | Registration number | Role | Agreed contribution |
|---|---|---|---|
| Ankit Kumar | 12522581 | Team Leader | 40% |
| John Mathew S | 12520767 | Team Member — data engineering | 30% |
| Sumit Vishwakarma R | 12521181 | Team Member — business intelligence | 30% |

## 2.2 Planned Allocation and Implemented System

The original plan divided the work into a data-engineering stream, a modelling and validation stream led by the team leader, and a business-intelligence stream covering profiling, strategy and the dashboard. The delivered repository follows that division of concerns but consolidates the code into a single installable package, `cbsi`, with sub-packages for ingestion, preprocessing, features, clustering, churn, profiling and the application.

The plan and the implementation differ in three respects, and the difference is recorded here rather than smoothed over. The briefing anticipated four to five clusters and mentioned gradient-boosted libraries beyond scikit-learn; the data supported a two-cluster solution under the project's own selection criteria, and the churn benchmark used scikit-learn's Gradient Boosting implementation. The briefing also anticipated separate top-level `src/profiling` and `src/app` packages, whereas the final code organises the same responsibilities under `src/cbsi/profiling` and `src/cbsi/app`. Finally, the product specification drafted during the project describes a seven-page future information architecture that includes an ML Workflow page; the implemented application exposes six destinations, and this report describes only those six.

![Figure 1](report_assets/fig_team_workflow.png)

**Figure 1.** Planned allocation of responsibilities and the integration path. The diagram records the agreed 40/30/30 split and the shared data contracts through which the three workstreams were combined into one pipeline.

## 2.3 Working Method and Handoffs

Work proceeded through four artefacts that acted as contracts between members. The first was the canonical transaction schema, which fixed column names, data types and the classification order applied to raw rows. The second was the customer feature schema, which fixed the nine numeric clustering features and the descriptive columns. The third was the cluster identity convention, which fixed the meaning of a cluster identifier and the treatment of the noise label −1. The fourth was the churn score table, which fixed the columns describing probability, threshold decision and observed outcome.

Because each artefact was specified before the dependent work began, the three streams could proceed in parallel. Data engineering could refine cleansing rules without changing the feature contract; modelling could compare algorithms without changing the presentation contract; and the dashboard could be developed against a stable schema. Integration consisted of wiring the streams together in a single orchestration function and verifying that the numbers produced by the integrated pipeline matched the numbers each stream had reported in isolation.

## 2.4 Contribution Statement

The team confirms that all three members contributed to the design, review and documentation of the final system, and that the allocation above reflects the primary responsibility of each member. The report does not attempt to apportion authorship of specific files or commits, because the repository history is a shared integration history rather than a per-author record.

# 3. Requirements


## 3.1 Business Requirements

The system must answer four questions for a commercial audience.

- How large is the customer base, how much revenue does it generate, and how is that revenue distributed?

- Which customer groups exist, how do they differ, and which groups carry the most value or the most risk?

- Which customers are likely to become inactive in the next 90 days, and how confident is that estimate?

- For each group, what action is proportionate, what should be measured, and what could go wrong?

Each question implies a presentation requirement: the answer must be visible without reading code, and the evidence behind it must be inspectable.

## 3.2 Functional Requirements

**Table 5.** Functional requirements and the module that implements each one.

| Identifier | Requirement | Where implemented |
|---|---|---|
| FR-1 | Ingest the two-sheet workbook and validate expected sheets and columns | Ingestion module |
| FR-2 | Classify every raw row into exactly one quality category | Transaction split |
| FR-3 | Build one feature row per identified customer as of a cutoff | Feature builder |
| FR-4 | Evaluate K-Means, agglomerative and DBSCAN candidates and screen degenerate solutions | Clustering selection |
| FR-5 | Select a partition using explicit internal metrics and report ranks | Clustering selection |
| FR-6 | Audit selection stability on repeated subsamples | Stability module |
| FR-7 | Build three temporal churn snapshots with exclusive observation cutoffs | Churn dataset |
| FR-8 | Compare three classifiers, select on validation PR-AUC, and calibrate the winner | Churn models and calibration |
| FR-9 | Choose an operating threshold on validation data and evaluate once on test | Threshold policy |
| FR-10 | Profile each segment, including relative indices and dominant categories | Profiling module |
| FR-11 | Derive a strategy category, priority, actions, risks and KPIs per segment | Insight engine |
| FR-12 | Serve six dashboard destinations from one cached analysis bundle | Application |
| FR-13 | Fall back to clearly labelled synthetic data when no workbook is present | Demo data module |

## 3.3 Non-Functional Requirements

**Reproducibility.** Every stochastic step uses a fixed seed. K-Means uses `random_state = 42` and twenty initialisations; the stability audit uses ten repetitions of 80% subsampling with seed 42; the churn split is derived from dates rather than random sampling.

**Determinism of selection.** Ties in the ranking are broken by explicit, ordered criteria rather than by iteration order, so the same input always yields the same selected model.

**Graceful degradation.** Missing files produce an explanatory message rather than a traceback. When no workbook is available, the application runs on generated demo data and displays a visible banner.

**Segment-count independence.** No component hard-codes the number of clusters. Profiling, naming, colour assignment and the dashboard iterate over whatever identifiers the selected partition contains.

**Traceability.** Every reported metric is produced by a named function and stored in a table or JSON artefact. The dashboard displays the same values that the report quotes.

**Performance.** A full analysis of the 1.07 million row workbook completes in approximately one hundred seconds on a standard laptop, and the result is cached by workbook path, size and modification time.

## 3.4 Data Contracts

Three contracts govern the interface between components.

The **transaction contract** requires the columns `invoice`, `stock_code`, `description`, `quantity`, `invoice_date`, `price`, `customer_id` and `country`, with a canonical order applied after ingestion.

The **customer feature contract** requires one row per customer and the columns `customer_id`, `recency_days`, `frequency`, `monetary`, `total_quantity`, `active_days`, `avg_order_value`, `avg_items_per_invoice`, `unique_products`, `purchase_span_days`, `tenure_days`, `return_rate`, `lifecycle_stage` and `country`. The first nine are the numeric clustering features.

The **prediction contract** requires one row per scored customer with the columns `customer_id`, `segment_label`, `cluster`, `churn_probability`, `decision_category` and the observed outcome indicator used for evaluation.

## 3.5 Out of Scope

The following capabilities are explicitly excluded and are not claimed anywhere in the report: generative assistants or natural-language interfaces; live or streaming scoring; demand or revenue forecasting; customer lifetime value estimation; campaign execution; authentication and role management; data export; and production deployment, monitoring or service-level commitments.

# 4. Dataset


## 4.1 Source and Licence

The analysis uses the **Online Retail II** dataset distributed by the UCI Machine Learning Repository [1]. The dataset was donated in 2012 and is published under a Creative Commons Attribution 4.0 licence, which permits reuse with attribution. It records the transactions of a United Kingdom based online retailer that sells giftware and household items, principally to wholesalers and to individual customers.

The dataset is well suited to this project for three reasons. It contains a genuine customer identifier for most rows, which is a prerequisite for customer-level segmentation; it covers two full years, which permits temporal validation; and it contains cancellations and returns, which permits a realistic treatment of negative quantities rather than silent deletion.

It is also limited in ways that shape the analysis. There is no cost or margin column, so revenue is gross value and profit cannot be computed. There is no marketing exposure, so no campaign response can be modelled. There are no demographics, so segments cannot be described by age, income or household structure. And there is no explicit churn event: a customer who stops buying simply stops appearing, which is why inactivity must be defined operationally.

## 4.2 Structure

The workbook contains two worksheets, one per accounting year. Together they hold 1,067,371 rows.

**Table 6.** Worksheet coverage of the Online Retail II workbook.

| Worksheet | Rows | First invoice timestamp | Last invoice timestamp |
|---|---|---|---|
| Year 2009-2010 | 525,461 | 2009-12-01 07:45 | 2010-12-09 20:01 |
| Year 2010-2011 | 541,910 | 2010-12-01 08:26 | 2011-12-09 12:50 |

The two sheets overlap for the first nine days of December 2010. Because the ingestion layer concatenates the sheets and duplicate detection is applied to the combined table, transactions that appear in both sheets are removed exactly once. This is one reason the duplicate count in Chapter 5 is larger than a per-sheet count would suggest.

## 4.3 Schema

After ingestion, the eight source columns are renamed to the canonical transaction schema used throughout the codebase.

**Table 7.** Canonical transaction schema with missing-value counts measured on the raw input.

| Column | Type | Missing rows | Share of input | Comment |
|---|---|---|---|---|
| invoice_no | text | 0 | 0.00% | Invoice identifier; a leading C marks a cancellation |
| stock_code | text | 0 | 0.00% | Product identifier; special codes identify postage, manual entries and adjustments |
| description | text | 4,382 | 0.41% | Free-text product description; not used by any model |
| quantity | integer | 0 | 0.00% | Signed; negative for cancellations and returns |
| invoice_date | timestamp | 0 | 0.00% | Date and time of the transaction |
| unit_price | decimal | 0 | 0.00% | Price per unit in GBP; may be zero or negative in adjustment rows |
| customer_id | decimal | 243,007 | 22.77% | Anonymous rows cannot enter customer-level analysis |
| country | text | 0 | 0.00% | Customer country as recorded on the invoice |

Two schema facts matter downstream. First, 22.77% of rows carry no customer identifier; these rows contribute revenue in principle but cannot be attributed to a customer, so every customer-level statistic in this report is computed on identified rows only. Second, `quantity` is signed, so a naive sum would mix purchases with reversals. The preprocessing layer separates the two scopes explicitly.

## 4.4 Analytical Scope

Two scopes are maintained throughout. **Eligible purchases** are rows with a positive quantity, a positive price, a valid timestamp and an identified customer. **Usable returns** are cancellation or negative-quantity rows that also have a valid timestamp, a finite magnitude and an identified customer.

**Table 8.** Eligible purchase scope and usable return scope.

| Scope | Rows | Invoices | Customers | Units | Value (GBP) |
|---|---|---|---|---|---|
| Eligible purchases | 779,425 | 36,969 | 5,878 | 10,513,952 | 17,374,804.27 |
| Usable returns | 18,390 | 7,901 | 2,572 | 472,976 | 1,084,812.98 |

The return scope is used for measurement rather than for netting. Customer monetary value is defined as the sum of eligible purchase value, and return behaviour enters the feature set separately as a return-rate feature. This choice keeps the revenue figures interpretable and makes the treatment of returns visible instead of hiding it inside a net total.

## 4.5 Limitations of the Data

- **Anonymous revenue.** Because 22.77% of rows have no customer identifier, the customer-level revenue of GBP 17.37 million is a lower bound on total trading value, not the company's full revenue.

- **Wholesale mixture.** The retailer sells both to businesses and to individuals. Volume-based segments therefore partly reflect customer type rather than behaviour alone.

- **Returns recorded as negative quantities.** A return is not linked to its original invoice by an identifier, so return rates are computed at customer level over the observation window rather than matched to specific purchases.

- **No cost data.** Monetary value is gross. A high-revenue customer is not necessarily a high-margin customer.

- **Calendar effects.** November dominates both years because of Christmas trading. Any comparison across months must account for seasonality.

These limitations do not prevent segmentation or churn modelling, but they bound the claims that can be made from either.

# 5. Data Quality and Preprocessing


## 5.1 Classification Order

Every raw row is assigned to exactly one category. The order is fixed and documented because the categories overlap: a row can be an exact duplicate and also lack a customer identifier, or be a cancellation and also have a negative price.

The implemented precedence is:

1. exact duplicate of an earlier row in the same workbook;

2. missing customer identifier;

3. return or cancellation;

4. invalid invoice date;

5. invalid quantity;

6. invalid price;

7. eligible purchase.

The order has two consequences that are easy to miss. First, 243,007 raw rows have no customer identifier, but only 235,151 rows are classified as missing-customer, because 7,856 of those rows are exact duplicates and are counted as duplicates instead. Second, a cancellation that also lacks a customer identifier is classified as anonymous rather than as a return. Both consequences are deliberate: each row is counted once, under the first rule that applies.

## 5.2 Row Waterfall

The waterfall in Figure 2 tracks the row count from the raw workbook to the eligible purchase base.

![Figure 2](report_assets/fig_data_quality_waterfall.png)

**Figure 2.** Row eligibility waterfall. Each floating bar removes the rows attributed to one quality rule; the dashed connectors carry the running total. The eligible base is 779,425 rows, or 73.0% of the raw workbook.

**Table 9.** Row classification waterfall from raw input to the eligible purchase base.

| Category | Rows | Share of input |
|---|---|---|
| Input rows | 1,067,371 | 100.00% |
| Exact duplicates | 34,335 | 3.22% |
| Missing customer identifier | 235,151 | 22.03% |
| Returns and cancellations | 18,390 | 1.72% |
| Invalid invoice dates | 0 | 0.00% |
| Invalid quantities | 0 | 0.00% |
| Invalid prices | 70 | 0.01% |
| Eligible purchases | 779,425 | 73.02% |

Excluded rows total 287,946, or 27.0% of the workbook. The dominant exclusion is the missing customer identifier, which is a property of the dataset rather than a defect introduced by the pipeline. Records that are anonymous by design cannot support customer-level analysis, and the honest response is to exclude them explicitly rather than to impute an identity.

## 5.3 Returns

Returns and cancellations account for 18,390 rows, 7,901 invoices and 472,976 units with a recorded value of GBP 1,084,812.98. All 18,390 rows are usable: they have a valid timestamp and a finite magnitude. The return-to-purchase ratio by units is 472,976 divided by 10,513,952, or 4.50%. In customer terms, 2,511 of 5,878 customers (42.7%) have at least one returned unit recorded, and among those customers the mean individual return rate is 5.08%.

The asymmetry between the 4.50% portfolio rate and the 42.7% participation rate is itself informative. Returns are not concentrated in a small group of problem customers; they are a normal part of trading for a large minority of the base. The feature set therefore treats return rate as a behavioural descriptor rather than as an anomaly flag.

## 5.4 Exploratory Findings

**Seasonality.** Revenue peaks in November of both years: GBP 1,166,460 in November 2010 and GBP 1,156,206 in November 2011. October is the second strongest month in both years. December 2011 is partial, ending on 9 December with 778 orders and GBP 517,208, so its apparent decline is an artefact of the cutoff rather than a trading result.

![Figure 3](report_assets/fig_monthly_activity.png)

**Figure 3.** Monthly order volume and revenue. The November peaks and the partial final month are visible, and the two years follow a similar seasonal shape.

**Concentration.** Customer value is extremely concentrated. The top 1% of customers by monetary value account for 31.96% of customer monetary value; the top 5% account for 52.00%; the top 10% for 63.93%; the top 20% for 77.25%; and the top half for 93.57%. The concentration curve in Figure 4 is close to the diagonal only in its final segment, which means the bottom half of the customer base contributes less than seven percent of value.

![Figure 4](report_assets/fig_revenue_concentration.png)

**Figure 4.** Cumulative revenue share by customer percentile. The curve rises steeply in the first decile and flattens thereafter.

**Geography.** The United Kingdom accounts for 82.82% of eligible purchase revenue (GBP 14,389,234.92) and 91.0% of customers. The next largest markets are EIRE (3.55%), the Netherlands (3.19%), Germany (2.45%) and France (2.01%). Forty-one countries appear in total, but the long tail is small and should not be over-interpreted: several countries have fewer than twenty customers.

**Table 10.** Largest countries by customer-level revenue.

| Country | Customers | Orders | Revenue (GBP) | Revenue share | Mean order value (GBP) |
|---|---|---|---|---|---|
| United Kingdom | 5,350 | 33,541 | 14,389,234.92 | 82.82% | 429.00 |
| EIRE | 5 | 567 | 616,570.54 | 3.55% | 1,087.43 |
| Netherlands | 22 | 228 | 554,038.09 | 3.19% | 2,429.99 |
| Germany | 107 | 789 | 425,019.71 | 2.45% | 538.68 |
| France | 95 | 614 | 348,768.96 | 2.01% | 568.03 |
| Australia | 15 | 95 | 169,283.46 | 0.97% | 1,781.93 |
| Spain | 41 | 154 | 108,332.49 | 0.62% | 703.46 |
| Switzerland | 22 | 90 | 100,061.94 | 0.58% | 1,111.80 |

![Figure 5](report_assets/fig_country_revenue.png)

**Figure 5.** Revenue by country for the largest markets. The United Kingdom dominates by an order of magnitude, and several smaller markets show high mean order values consistent with wholesale purchasing.

**Repeat behaviour and lifecycle.** 4,255 customers (72.4%) purchased on more than one invoice; 1,623 (27.6%) purchased exactly once. Repeat customers average 8.31 orders and GBP 3,951.71 of monetary value, against GBP 345.21 for one-time customers. The lifecycle rule places 2,401 customers (40.8%) in the Dormant stage, 2,292 (39.0%) in Active, 597 (10.2%) in New and 588 (10.0%) in Lapsing.

**Table 11.** Repeat-purchase behaviour and lifecycle composition of the eligible customer base.

| Group | Customers | Share | Mean monetary value (GBP) |
|---|---|---|---|
| One-time customers | 1,623 | 27.61% | 345.21 |
| Repeat customers | 4,255 | 72.39% | 3,951.71 |
| New lifecycle stage | 597 | 10.16% | 674.86 |
| Active lifecycle stage | 2,292 | 38.99% | 5,925.19 |
| Lapsing lifecycle stage | 588 | 10.00% | 1,793.49 |
| Dormant lifecycle stage | 2,401 | 40.85% | 973.27 |

**Product concentration.** The catalogue contains 4,631 distinct products. The ten highest-revenue products account for only 8.8% of revenue, and 992 products (21.4% of the catalogue) are required to reach 80% of revenue. Product assortment is therefore broad, and segmentation on customer behaviour is more useful than assortment-based grouping.

**Data-quality observations recorded by the EDA layer.** Several checks confirm that the eligible base is internally consistent: zero eligible rows with non-positive quantity, zero with non-positive price, zero without a customer identifier and zero exact duplicates. The only residual issue is the 4,382 rows with a missing description, which are retained because the description is not used by any model.

# 6. Feature Engineering


## 6.1 Design Principle

A customer feature must describe what was knowable at a defined observation time. If a feature uses information from the period it is meant to predict, the resulting model will look accurate and fail in practice. The feature layer therefore takes an explicit cutoff and includes only rows strictly before it.

For the full-history analysis the cutoff is midnight on 10 December 2011, one day after the last recorded transaction, so that every transaction is included. For the historical analysis used in Chapter 9 the cutoff is the observation end of the test snapshot, 10 September 2011, so that the resulting segments contain no information from the prediction window.

## 6.2 RFM Core

Recency, frequency and monetary value remain the most compact description of a purchase relationship [2].

- **Recency** is the number of days between the cutoff and the customer's last eligible purchase. Lower is better.

- **Frequency** is the number of distinct invoices in the observation window.

- **Monetary value** is the sum of quantity multiplied by unit price over eligible purchase rows.

Distinct invoices are used instead of row counts because a single invoice can contain many lines; counting lines would reward basket size rather than visit frequency.

## 6.3 Behavioural Features

RFM alone cannot distinguish a customer who buys one large wholesale order from a customer who buys many small retail orders. Six further numeric features and three descriptive columns complete the profile.

**Table 12.** Customer-level features and the role each plays in the analysis.

| Feature | Definition | Role |
|---|---|---|
| recency_days | Days from last eligible purchase to the cutoff | Clustering |
| frequency | Distinct eligible invoices before the cutoff | Clustering |
| monetary | Sum of quantity × price on eligible purchases | Clustering |
| total_quantity | Units purchased before the cutoff | Clustering |
| active_days | Distinct calendar days with an eligible purchase | Clustering |
| avg_order_value | Monetary value divided by frequency | Clustering |
| avg_items_per_invoice | Units divided by frequency | Clustering |
| unique_products | Distinct stock codes purchased | Clustering |
| purchase_span_days | Days between first and last purchase | Clustering |
| tenure_days | Days from first purchase to the cutoff | Descriptive |
| return_rate | Returned units divided by purchased units | Descriptive |
| lifecycle_stage | New, Active, Lapsing or Dormant by tenure and recency | Descriptive |
| country | Customer country | Descriptive |

The lifecycle rule is deterministic: a customer with tenure of at most 90 days is **New**; otherwise a customer with recency of at most 90 days is **Active**; otherwise recency of at most 180 days is **Lapsing**; otherwise the customer is **Dormant**. The thresholds are policy choices, not estimates, and they are documented so that a reader can disagree with them explicitly.

![Figure 6](report_assets/fig_rfm_workflow.png)

**Figure 6.** Feature engineering workflow. Transactions are classified, filtered to a pre-cutoff window, reduced to RFM and behavioural features, and transformed for clustering.

## 6.4 Distributions and Skew

Retail features are strongly right-skewed. Skewness is 25.07 for monetary value, 57.13 for average order value and 47.91 for items per invoice, against 0.89 for recency and −0.62 for tenure.

**Table 13.** Skewness and interquartile-range outlier counts for the numeric features.

| Feature | Skewness | IQR outliers | Outlier share |
|---|---|---|---|
| recency_days | 0.89 | 0 | 0.00% |
| frequency | 12.64 | 427 | 7.26% |
| monetary | 25.07 | 633 | 10.77% |
| total_quantity | 21.85 | 603 | 10.26% |
| active_days | 10.00 | 500 | 8.51% |
| avg_order_value | 57.13 | 387 | 6.58% |
| avg_items_per_invoice | 47.91 | 359 | 6.11% |
| unique_products | 6.22 | 451 | 7.67% |
| purchase_span_days | 0.39 | 0 | 0.00% |
| tenure_days | −0.62 | 0 | 0.00% |
| return_rate | 8.07 | 832 | 14.15% |

![Figure 7](report_assets/fig_feature_distributions.png)

**Figure 7.** Distribution of the nine clustering features. The heavy right tails motivate the logarithmic transform applied before scaling.

Outliers are not removed. In this domain an extreme monetary value usually represents a genuine wholesale account, not a measurement error, and deleting it would delete exactly the customers the business most needs to identify. The IQR flags in Table 13 are therefore descriptive: they show how much of the base sits far from the median, and they justify a robust transformation rather than a trimming step.

## 6.5 Correlation

The features overlap substantially, which is expected in transactional data. Frequency and active days correlate at 0.990, monetary value and total quantity at 0.941, frequency and purchase span at 0.882, and frequency and monetary value at 0.858. Recency correlates negatively with frequency (−0.561), which is the familiar pattern in which frequent buyers have bought more recently.

![Figure 8](report_assets/fig_correlation_heatmap.png)

**Figure 8.** Correlation matrix of the numeric features. The frequency, active-day and span block is almost collinear, and monetary value is closely tied to quantity.

Collinearity does not invalidate distance-based clustering, because the transform and scaling treat each feature as a dimension of equal weight; but it does mean that a cluster difference should be described in terms of a block of related features rather than as nine independent effects. Chapter 7 follows that convention.

## 6.6 Transformation

Each of the nine clustering features is transformed with log(1 + x) and then standardised to zero mean and unit variance, fitted on the full customer base for the primary analysis and refitted inside every stability subsample. The logarithmic step reduces the influence of the extreme tail; the standardisation prevents monetary value, measured in thousands, from dominating recency, measured in days.

The transform requires non-negative inputs. Recency is guaranteed to be at least one day because a customer exists only if a purchase occurred before the cutoff, and the pipeline rejects any zero or negative recency rather than silently shifting it. After transformation, every value is checked to be finite before the clustering models are fitted.

# 7. Segmentation


## 7.1 Approach

Segmentation is treated as a model-selection problem rather than as a single algorithm choice. Three families are evaluated because they make different assumptions: K-Means [3] assumes convex, roughly spherical clusters of similar size; agglomerative Ward clustering [4] builds a hierarchy by minimising within-cluster variance and does not require a centroid initialisation; DBSCAN [5] finds dense regions separated by sparse space and labels the remainder as noise.

The candidate space contains 46 solutions: K-Means for k from 2 to 10 with twenty initialisations and seed 42; Ward agglomeration for k from 2 to 10; and DBSCAN over a grid of seven epsilon values from 0.30 to 1.00 and four minimum-sample settings of 5, 10, 15 and 20.

## 7.2 Eligibility Screening

Internal metrics can reward degenerate solutions. A DBSCAN configuration that isolates thirteen customers in one cluster and places 5,522 in another can produce an excellent silhouette while being commercially useless. Screening is therefore applied before ranking.

**Table 14.** Eligibility screening criteria applied before any candidate is ranked.

| Criterion | Threshold | Rationale |
|---|---|---|
| Minimum clusters | 2 | A one-cluster solution is not a segmentation |
| Maximum noise fraction | 0.10 | More than 10% unassigned customers is not actionable |
| Minimum cluster fraction | 0.02 | A cluster below 2% of the base is too small to serve |
| Maximum cluster size ratio | 10.0 | A ratio above 10 indicates extreme imbalance |
| Valid metrics | Required | Non-finite or undefined metrics disqualify a candidate |

Of the 46 candidates, 15 pass: all nine K-Means solutions and six agglomerative solutions. Three agglomerative solutions with eight, nine and ten clusters are rejected for an undersized cluster, two of them additionally for extreme imbalance. All 28 DBSCAN configurations are rejected, 26 for excessive noise and the remaining two for producing a single cluster.

The rejected DBSCAN configurations illustrate why screening is necessary. The configuration with epsilon 1.00 and minimum samples 10 produces two clusters, 5.84% noise, a silhouette of 0.489 — the highest of any candidate — and a cluster-size ratio of 424.8, because one cluster contains thirteen customers. Ranking it against K-Means would have selected a partition that cannot support a marketing decision.

## 7.3 Selection Criterion

Eligible candidates are ranked separately on silhouette [6], Calinski–Harabasz [7] and Davies–Bouldin [8], and the three ranks are summed. The lowest rank sum wins. Ties are broken by lower noise fraction, then better balance, then fewer clusters, then a fixed model order.

The equal-weight rank sum is a deliberate choice. The three indices measure different properties — cohesion and separation relative to distance, variance ratio, and worst-case cluster similarity — and there is no validated way to weight them for this dataset. Equal weights make the decision rule transparent, and the near-identical ranks of the winning solution show that the choice is not sensitive to weighting in this instance.

![Figure 9](report_assets/fig_clustering_candidates.png)

**Figure 9.** Eligible clustering candidates ranked by silhouette, with the selected solution highlighted. Silhouette declines monotonically for K-Means as k increases, which is typical of a genuinely broad two-group structure.

## 7.4 Selected Solution

K-Means with two clusters ranks first on all three metrics, with a rank sum of three.

**Table 15.** Eligible clustering candidates ranked by the equal-weight metric rank sum.

| Rank | Model | k | Silhouette | Calinski–Harabasz | Davies–Bouldin | Balance |
|---|---|---|---|---|---|---|
| 1 | K-Means | 2 | 0.3468 | 4,226.11 | 1.0739 | 0.987 |
| 2 | Agglomerative (Ward) | 2 | 0.3242 | 3,733.44 | 1.0924 | 0.622 |
| 3 | K-Means | 3 | 0.2821 | 3,439.00 | 1.2114 | 0.545 |
| 4 | K-Means | 4 | 0.2802 | 3,065.53 | 1.1511 | 0.383 |
| 5 | K-Means | 5 | 0.2499 | 2,780.46 | 1.2726 | 0.483 |
| 6 | K-Means | 6 | 0.2443 | 2,564.42 | 1.2399 | 0.399 |

A silhouette of 0.347 indicates moderate separation: the two groups are real and reproducible, but they are not sharply divided. That is the honest reading. The dataset contains a continuum of purchasing intensity, and any partition of that continuum will have a soft boundary. The cluster balance of 0.987 confirms that the partition is not an artefact of one dominant group absorbing the base.

## 7.5 Stability Audit

A single partition can be stable by accident. The audit refits the entire pipeline — transform, scale, model — on ten random 80% subsamples drawn without replacement, and compares each resulting partition with the full-data partition using the Adjusted Rand Index [9].

**Table 16.** Selection stability across ten 80% subsamples.

| Model | Successful repetitions | Mean ARI | Standard deviation | Median ARI | Tenth percentile |
|---|---|---|---|---|---|
| K-Means (selected) | 10 of 10 | 0.9802 | 0.0153 | 0.9797 | 0.9602 |
| Agglomerative | 10 of 10 | 0.4021 | 0.2542 | 0.4054 | 0.1211 |
| DBSCAN (eps 1.0, min 10) | 10 of 10 | 0.9208 | 0.0173 | 0.9174 | 0.9038 |

The selected K-Means partition is highly stable: even the tenth percentile of agreement is 0.960, which means that the worst subsample still reproduced almost the same partition. Agglomerative clustering is markedly less stable, with a tenth percentile of 0.121; small changes in the sample produce materially different hierarchies. DBSCAN is stable in its noise-free core, but it assigns an average of 6.78% of customers to noise and covers only 93.22% of the base on average, which is a different kind of instability — the partition is reproducible but leaves customers unassigned.

## 7.6 Segment Profiles

The two clusters differ by an order of magnitude in value and by a factor of six in frequency.

**Table 17.** Selected segment profiles at the full-history cutoff.

| Measure | Cluster 0 | Cluster 1 |
|---|---|---|
| Descriptive label | Lower-Value, Infrequent Customers | Higher-Value, Frequent Customers |
| Customers | 2,920 | 2,958 |
| Share of customers | 49.68% | 50.32% |
| Revenue (GBP) | 1,269,144.76 | 16,105,659.51 |
| Share of customer revenue | 7.30% | 92.70% |
| Dominant country | United Kingdom (92.0%) | United Kingdom (90.0%) |
| Mean recency (days) | 311.46 | 93.68 |
| Mean frequency (orders) | 1.76 | 10.76 |
| Mean monetary value (GBP) | 434.64 | 5,444.78 |
| Mean quantity (units) | 227.62 | 3,329.72 |
| Mean active days | 1.68 | 9.53 |
| Mean order value (GBP) | 276.64 | 492.33 |
| Mean items per order | 152.16 | 341.73 |
| Mean unique products | 25.85 | 137.40 |
| Mean purchase span (days) | 85.76 | 457.88 |

Relative indices make the contrast easier to read than raw averages. An index of 1.0 means the segment equals the overall average; 2.0 means double; 0.5 means half.

**Table 18.** Relative indices for the selected segments; 1.0 equals the customer-base average.

| Feature | Cluster 0 index | Cluster 1 index |
|---|---|---|
| Recency (days) | 1.543 | 0.464 |
| Frequency | 0.280 | 1.711 |
| Monetary value | 0.147 | 1.842 |
| Total quantity | 0.127 | 1.862 |
| Active days | 0.299 | 1.692 |
| Average order value | 0.718 | 1.278 |
| Items per invoice | 0.615 | 1.380 |
| Unique products | 0.315 | 1.676 |
| Purchase span | 0.314 | 1.677 |

![Figure 10](report_assets/fig_segment_size_revenue.png)

**Figure 10.** Customer share and revenue share by segment. The two segments are almost equal in size but differ by a factor of thirteen in revenue contribution.

![Figure 11](report_assets/fig_segment_profile_heatmap.png)

**Figure 11.** Relative index heatmap. Values above 1 indicate above-average behaviour and values below 1 indicate below-average behaviour; the two segments are close to mirror images.

![Figure 12](report_assets/fig_segment_scatter.png)

**Figure 12.** Customers plotted on recency and monetary value, coloured by segment. The higher-value segment occupies the recent, high-spend region; the lower-value segment extends into the long-inactive tail.

## 7.7 Interpretation

Cluster 1 describes the commercial core: roughly half the customers, most of them United Kingdom based, buying more than ten times on average, across 137 distinct products, over a span of more than fifteen months, and generating 92.7% of customer revenue. Cluster 0 describes the long tail: the other half of the base, buying fewer than two invoices on average, with a last purchase more than ten months before the cutoff and a purchase span of under three months.

Neither group is a marketing archetype in the sense of the briefing's Champions or At-Risk Loyalists. With two clusters, the data support a broad value split rather than a fine behavioural typology, and inventing archetype names for two groups would overstate the resolution of the evidence. The report therefore uses the descriptive labels produced by the profiling module and maps each to a strategy category — LOYALTY for the higher-value group and REACTIVATION for the lower-value group — in Chapter 12.

One further check supports the interpretation. The same procedure applied at the test-snapshot cutoff, on 5,281 customers with no post-cutoff information, again selects K-Means with two clusters, with a silhouette of 0.361, Calinski–Harabasz of 3,794.66 and Davies–Bouldin of 1.068. The structure is therefore not an artefact of using the full history; it reappears when the data are truncated.

# 8. Churn Prediction


## 8.1 Problem Formulation

The dataset contains no churn flag. A customer who stops buying simply stops appearing in the transaction log, and nothing distinguishes a customer who has left from a customer who is between orders. Churn must therefore be defined operationally, and the definition must be stated precisely enough to be reproduced.

The project defines churn as **90 days of inactivity**: a customer is labelled churned for a snapshot if they record no eligible purchase in the 90-day prediction window that begins at the observation cutoff, and not-churned otherwise. The probability that the model estimates is therefore the probability of that specific event, not the probability that the customer has ended the relationship. A customer labelled churned may return in month four; a customer labelled active may stop the following week. The report uses the term *inactivity risk* wherever the narrower meaning matters, and reserves the word churn for the label itself.

Two consequences follow. First, the score is only meaningful together with the horizon: a 0.62 from this model means a 62% estimated probability of no purchase in the next 90 days from the stated cutoff, and nothing else. Second, because the label is derived from the same dataset the features are derived from, the observation and prediction windows must be strictly separated, which is the subject of the next section.

![Figure 13](report_assets/fig_churn_workflow.png)

**Figure 13.** Churn workflow. Observations are truncated at an exclusive cutoff, labelled from the following 90-day window, compared across three classifiers on validation data, calibrated, and evaluated once on the held-out test snapshot.

## 8.2 Temporal Snapshot Design

Three consecutive snapshots are constructed, each moving the pair of cutoffs forward by 90 days. Within a snapshot the observation window ends at an exclusive cutoff and the prediction window is the 90 days that follow it. A transaction exactly at the cutoff belongs to the prediction window, not the observation window, so a customer cannot be described by the very purchase that proves they were still active.

**Table 19.** Temporal snapshot construction. The windows abut but do not overlap; prevalence rises in validation and falls in test. *Obs.* and *Pred.* refer to the observation and prediction windows; *tx* counts transactions and *Prev.* is the inactive share.

| Snapshot | Obs. end | Pred. end | Obs. tx | Pred. tx | Cust. | Active | Inactive | Prev. |
|---|---|---|---|---|---|---|---|---|
| Train | 2011-03-14 12:50 | 2011-06-12 12:50 | 463,621 | 77,152 | 4,611 | 1,623 | 2,988 | 64.80% |
| Validation | 2011-06-12 12:50 | 2011-09-10 12:50 | 540,773 | 79,799 | 4,977 | 1,598 | 3,379 | 67.89% |
| Test | 2011-09-10 12:50 | 2011-12-09 12:50 | 620,572 | 158,853 | 5,281 | 2,292 | 2,989 | 56.60% |

![Figure 14](report_assets/fig_churn_timeline.png)

**Figure 14.** Timeline of the three temporal snapshots. Each observation window ends where the next prediction window begins, and the test snapshot is never used for selection.

The windows abut exactly rather than overlap: the training prediction window ends where the validation observation window ends, which is where the validation prediction window begins. This design means that every transaction is used at most once as a feature and at most once as an outcome, but it does not mean that the customers are independent across snapshots.

**Table 20.** Customer overlap between consecutive snapshots. Every training customer reappears later, so the snapshots are not independent cohorts.

| Pair | Left customers | Right customers | Overlap | Share of left | Share of right |
|---|---|---|---|---|---|
| Train → Validation | 4,611 | 4,977 | 4,611 | 100.00% | 92.65% |
| Train → Test | 4,611 | 5,281 | 4,611 | 100.00% | 87.31% |
| Validation → Test | 4,977 | 5,281 | 4,977 | 100.00% | 94.24% |

All 4,611 training customers reappear in validation and in test. The snapshots are repeated observations of a largely fixed customer base, not independent cohorts. This is the single most important boundary in the chapter, and it is repeated wherever a metric could be read as an out-of-sample generalisation claim. The test snapshot is a later observation of almost the same customers; it is a genuine forward-in-time holdout, but it is not a new population.

## 8.3 Features and Preprocessing

The churn features are produced by the same customer feature builder used for segmentation, evaluated at the observation cutoff of each snapshot rather than at the analysis cutoff. Recency, frequency, monetary value and the six behavioural features described in Chapter 6 are therefore computed from observation-window rows only. Recency is measured backwards from the observation cutoff, so a customer whose last purchase was in the prediction window has a recency value that reflects only pre-cutoff activity.

Nine numeric features enter the classifier. Categorical descriptors — country, lifecycle stage — are not used in the churn model, because a categorical identity adds little temporal signal beyond the behavioural measures and complicates calibration. Missing values do not arise, because every feature is derived from an identified customer who has at least one eligible purchase before the cutoff.

Two preprocessing choices matter. First, the churn models are fitted on the training snapshot and never refitted on validation or test; the validation snapshot is used only for model selection, calibration and threshold choice. Second, the feature transforms are the ones defined in Chapter 6, applied per snapshot, so the model sees the same scale at training and scoring time.

## 8.4 Model Comparison

Three classifiers are compared on the validation snapshot: Logistic Regression [15], Random Forest [14] and Gradient Boosting [13]. Selection is on validation PR-AUC, the area under the precision–recall curve [11]. PR-AUC is chosen over ROC-AUC because the positive class (inactive) is the majority class in two of the three snapshots, so the question is not whether the model can separate two balanced groups but how precisely it can identify the inactive majority at useful recall.

**Table 21.** Validation comparison of the three churn classifiers at the default 0.5 probability cut.

| Model | ROC-AUC | PR-AUC | Precision | Recall | F1 | Selection rank |
|---|---|---|---|---|---|---|
| Gradient Boosting | 0.8245 | 0.8970 | 0.8550 | 0.7680 | 0.8092 | 1 |
| Logistic Regression | 0.8156 | 0.8905 | 0.8435 | 0.7706 | 0.8054 | 2 |
| Random Forest | 0.8150 | 0.8872 | 0.8287 | 0.8491 | 0.8388 | 3 |

The three models are close. Gradient Boosting has the highest PR-AUC by a margin of 0.0065 over Logistic Regression, and the comparison metrics are reported at the default 0.5 probability cut, which is not the operating threshold. The metrics in this table therefore describe ranking quality and default behaviour, not the deployed decision rule. Gradient Boosting is selected, and its advantage is modest enough that the selection should be described as a preference among near-equivalent candidates rather than as evidence that the model is decisively better.

![Figure 15](report_assets/fig_churn_model_comparison.png)

**Figure 15.** Validation comparison of the three churn classifiers. Bars show PR-AUC, ROC-AUC and F1 side by side; the differences are small, and the default threshold is used for this comparison only.

Random Forest has the highest F1 at the 0.5 cut, driven by higher recall, but a lower PR-AUC and ROC-AUC. This is the familiar precision–recall trade: Random Forest is more willing to flag customers as inactive, which raises recall and lowers precision. The selection rule uses PR-AUC rather than F1 at an arbitrary cut, because the operating threshold is chosen separately and deliberately in Section 8.6.

## 8.5 Calibration

A classifier's raw score is an ordering, not a probability. If a model assigns 0.7 to a group of customers, the business needs that about seventy percent of that group to become inactive. Without calibration that statement is unsupported, and a threshold expressed as a probability has no operational meaning.

The selected Gradient Boosting model is therefore calibrated with a Platt sigmoid [10], fitted on the validation snapshot. The calibration set contains 4,977 customers, of whom 3,379 are inactive and 1,598 are active. The Brier score [12] — the mean squared error of the probability — falls from 0.21799 for the uncalibrated baseline to 0.15165 after calibration on validation data. On the test snapshot the calibrated model reaches a Brier score of 0.19685 against a prevalence baseline of 0.24565.

The test Brier score is higher than the validation Brier score, which is expected: validation prevalence is 67.9% and test prevalence is 56.6%, and a model calibrated on the higher prevalence over-predicts inactivity on the less-inactive test snapshot. The gap is reported rather than smoothed. It is direct evidence that calibration does not transfer across a shift in base rate, and it is the reason the test metrics are described as the performance of a model calibrated on an earlier period rather than as an unbiased estimate of future calibration.

## 8.6 Operating Threshold

The decision threshold is chosen on the validation snapshot by maximising F1, and then frozen. The selected threshold is 0.3436. A customer at or above it is placed in the *at-or-above threshold* decision category; a customer below it is not.

**Table 22.** Calibrated Gradient Boosting at the selected validation threshold of 0.3436.

| Quantity | Validation at 0.3436 |
|---|---|
| Threshold | 0.3436 |
| Precision | 0.7675 |
| Recall | 0.9553 |
| F1 | 0.8512 |
| True negatives | 620 |
| False positives | 978 |
| False negatives | 151 |
| True positives | 3,228 |

The threshold is deliberately below 0.5 because the cost of a missed at-risk customer was judged higher than the cost of a spurious retention message. At 0.3436 the model catches 3,228 of the 3,379 inactive validation customers and misses 151, at the price of 978 false alarms among the 1,598 active customers. This is a policy choice, not a statistical optimum: maximising F1 happens to produce a recall-heavy operating point on this snapshot, but a business that finds retention messages expensive would choose a higher threshold.

![Figure 16](report_assets/fig_threshold_curve.png)

**Figure 16.** Validation precision, recall and F1 as a function of the decision threshold. The selected threshold of 0.3436 sits just past the point where recall begins to fall, which is why recall is high and precision is moderate.

The threshold is tuned only on validation data. It is not re-tuned on test. This discipline is what makes the test evaluation in the next section a genuine one-shot estimate rather than a second round of fitting.

## 8.7 Test Evaluation

The calibrated model is applied once to the test snapshot, at the frozen threshold, with no further adjustment.

**Table 23.** Historical test performance of the calibrated model at the frozen threshold.

| Metric | Test value |
|---|---|
| ROC-AUC | 0.7971 |
| PR-AUC | 0.8196 |
| Precision | 0.6533 |
| Recall | 0.9622 |
| F1 | 0.7782 |
| Brier score | 0.1969 |
| Brier baseline | 0.2456 |

**Table 24.** Confusion-matrix counts on the historical test snapshot.

| Outcome | Count |
|---|---|
| True negatives | 766 |
| False positives | 1,526 |
| False negatives | 113 |
| True positives | 2,876 |

Performance degrades from validation to test, and the report states the cause plainly. PR-AUC falls from 0.897 to 0.820, precision from 0.767 to 0.653, and F1 from 0.851 to 0.778, while recall rises slightly to 0.962. The shift is consistent with the change in prevalence: the test snapshot has fewer inactive customers (56.6% against 67.9%), so the same threshold flags proportionally more active customers, which lowers precision. Recall stays high because the threshold is low.

![Figure 17](report_assets/fig_confusion_matrix.png)

**Figure 17.** Confusion matrix on the historical test snapshot at the frozen threshold. Most inactive customers are correctly flagged; the cost is a large false-positive block among active customers.

![Figure 18](report_assets/fig_churn_score_distribution.png)

**Figure 18.** Distribution of calibrated scores on the test snapshot, split by observed outcome. The two distributions overlap substantially between 0.2 and 0.6, which is where threshold choice actually matters.

Recall of 0.962 is high, and it is not universal. It is the recall of this model, on this snapshot, at this threshold. A different threshold would trade it for precision; a different customer population could change it entirely. The report does not claim that the model will catch ninety-six percent of churners in deployment, only that it caught 2,876 of the 2,989 inactive test customers when the frozen rule was applied.

## 8.8 Reliability

Calibration is checked by binning the predicted probabilities into ten bins and comparing the mean predicted probability with the observed inactive fraction in each bin.

**Table 25.** Reliability bins: mean predicted probability against the observed inactive fraction.

| Bin | Predicted (validation) | Observed (validation) | Predicted (test) | Observed (test) |
|---|---|---|---|---|
| 0.0–0.1 | 0.085 | 0.063 | 0.084 | 0.026 |
| 0.1–0.2 | 0.131 | 0.124 | 0.131 | 0.091 |
| 0.2–0.3 | 0.251 | 0.239 | 0.252 | 0.182 |
| 0.3–0.4 | 0.352 | 0.446 | 0.348 | 0.291 |
| 0.4–0.5 | 0.450 | 0.447 | 0.453 | 0.359 |
| 0.5–0.6 | 0.551 | 0.559 | 0.554 | 0.384 |
| 0.6–0.7 | 0.653 | 0.622 | 0.654 | 0.453 |
| 0.7–0.8 | 0.757 | 0.757 | 0.758 | 0.572 |
| 0.8–0.9 | 0.862 | 0.852 | 0.863 | 0.719 |
| 0.9–1.0 | 0.938 | 0.952 | 0.941 | 0.883 |

On validation the calibration is close: most bins sit within a few percentage points of the diagonal. On test every mid-range bin is above the diagonal — the model predicts more inactivity than it observes — which is exactly the base-rate shift described in Section 8.5. The top and bottom bins remain approximately calibrated, but the model is over-confident in the middle of the score range on the test snapshot.

![Figure 19](report_assets/fig_reliability.png)

**Figure 19.** Reliability diagram for the validation and test snapshots. The validation curve tracks the diagonal closely; the test curve sits below it in the mid-range, showing the effect of the lower test prevalence.

This finding shapes how the score should be used. A customer's score should be read as a relative risk ranking that is approximately calibrated within the snapshot it was fitted on, and the absolute probability should be treated as indicative rather than exact when the base rate has moved.

## 8.9 Feature Importance

Gradient Boosting provides an impurity-based importance for each input feature.

**Table 26.** Impurity-based feature importance for the selected Gradient Boosting model.

| Rank | Feature | Importance |
|---|---|---|
| 1 | active_days | 0.3843 |
| 2 | recency_days | 0.2419 |
| 3 | total_quantity | 0.1286 |
| 4 | monetary | 0.1218 |
| 5 | frequency | 0.0877 |
| 6 | purchase_span_days | 0.0186 |
| 7 | avg_order_value | 0.0088 |
| 8 | unique_products | 0.0044 |
| 9 | avg_items_per_invoice | 0.0040 |

![Figure 20](report_assets/fig_feature_importance.png)

**Figure 20.** Impurity-based feature importance of the selected Gradient Boosting model. Purchase recency and the number of active days dominate, which is consistent with an inactivity target defined on recency.

Active days and recency together account for 62.6% of the importance. This is not surprising given that the label is defined by a recency-like condition, and it is a caution rather than a triumph: the model is largely learning that customers who were buying recently and often continue to buy. Quantity and monetary value add a secondary signal about intensity.

The importance values carry no direction. Impurity-based importance says that a feature was used, not whether high values raise or lower the risk, and the pipeline records the direction as *not available* rather than guessing it. A directional explanation — for example, a SHAP contribution per customer — is a natural extension but is not implemented, and the report does not present one.

## 8.10 What the Model Does and Does Not Say

The model says that, for a customer observed up to a stated cutoff, it can estimate, with moderate discrimination and approximate calibration, the probability of no purchase in the following 90 days, and that a frozen threshold converts that estimate into a repeatable decision. It says this on a forward-in-time snapshot of a largely fixed customer base.

It does not say that a customer has churned permanently. It does not say that a retention action will change the outcome: no uplift experiment was run, and the score is a description of risk, not a causal lever. It does not promise that precision and recall measured on the 2011 test snapshot will hold for a different period, a different country mix, or a different retailer. And it does not claim that the small advantage of Gradient Boosting over Logistic Regression would survive a refit on new data. These are the limits that the numbers themselves impose, and Chapter 13 returns to them when it discusses the evidence as a whole.

# 9. Integrated Customer View


## 9.1 Why Combine the Two Views

Segmentation and churn answer different questions, and neither is sufficient alone. A segment profile says what a customer's history looks like; a churn score says how likely that history is to continue. Used together, they turn a probability into a priority: a high-risk customer inside a high-value segment is a different business problem from a high-risk customer inside a low-value segment, even if the two scores are identical.

The combination is only honest if the two views are aligned in time. A segmentation fitted on the full two years includes purchases that the churn label is trying to predict, so joining a full-history segment to a test-snapshot churn score would mix future information into the description of a customer who is being scored at an earlier date. The project therefore refits the segmentation at the test observation cutoff before joining it to the test churn scores.

## 9.2 Historical Segmentation

The historical segmentation uses the same procedure as Chapter 7 — the same nine features, the same transform, the same 46-candidate comparison, the same rank sum — but the customer feature table is built as of 10 September 2011, the end of the test observation window. The result is 5,281 customers.

**Table 27.** Selection summary for the historical segmentation fitted at the test observation cutoff.

| Quantity | Value |
|---|---|
| Model | K-Means |
| Clusters | 2 |
| Silhouette | 0.3612 |
| Calinski–Harabasz | 3,794.66 |
| Davies–Bouldin | 1.0682 |
| Balance | 0.8615 |
| Customers | 5,281 |

The historical population contains 5,281 customers, compared with 5,878 in the full-history population. This difference of 597 customers arises because their first eligible purchase occurred after the 10 September 2011, 12:50 observation cutoff. These customers therefore do not appear in the historical observation population. Together, they contribute GBP 402,890.43, representing 2.32% of full-history eligible revenue.

The structure is the same two-group split found on full history, with slightly stronger separation on the smaller, truncated customer base. That the partition reappears when the data are cut at an earlier date is a useful robustness check: the two-group result is not an artefact of the full observation window.

One detail must be stated explicitly, because it is exactly the kind of error that silently corrupts a joined table. Cluster identifiers are assigned by the clustering library, not by meaning. In the full-history fit, **cluster 0 is the lower-value group**; in the historical fit, **cluster 0 is the higher-value group**. The identifiers are inverted. Any code, table or reader that assumes cluster 0 means the same thing in both fits will be wrong. The integrated view therefore joins on the segment label, which the profiling module derives from the measured profile, and never on the raw cluster number.

**Table 28.** Historical segment profiles at the 10 September 2011 cutoff.

| Measure | Historical cluster 0 | Historical cluster 1 |
|---|---|---|
| Descriptive label | Higher-Value, Frequent Customers | Lower-Value, Infrequent Customers |
| Customers | 2,444 | 2,837 |
| Share of customers | 46.28% | 53.72% |
| Revenue (GBP) | 12,691,787.76 | 1,238,768.25 |
| Mean recency (days) | 111.31 | 292.81 |
| Mean frequency (orders) | 10.40 | 1.73 |
| Mean monetary value (GBP) | 5,193.04 | 436.65 |
| Monetary index | 1.969 | 0.166 |
| Frequency index | 1.811 | 0.302 |

## 9.3 Segment-Level Inactivity Risk

Joining the historical segments to the test churn scores produces the segment-level risk view. The scores come from the calibrated Gradient Boosting model at the frozen threshold, and the segments are the historical two-group partition.

**Table 29.** Inactivity risk by historical segment on the test snapshot.

| Segment | Customers | Mean churn probability | Observed churn rate | At or above threshold | Share above threshold |
|---|---|---|---|---|---|
| Higher-Value, Frequent | 2,444 | 0.4728 | 36.66% | 1,565 | 64.03% |
| Lower-Value, Infrequent | 2,837 | 0.8663 | 73.78% | 2,837 | 100.00% |

![Figure 21](report_assets/fig_segment_churn.png)

**Figure 21.** Observed inactivity rate and mean predicted risk by historical segment. The lower-value segment carries both the higher predicted risk and the higher observed churn rate.

The two segments separate sharply on risk. The lower-value segment has a mean predicted probability of 0.866 and an observed churn rate of 73.8%, and every one of its 2,837 customers sits above the threshold. The higher-value segment has a mean probability of 0.473, an observed rate of 36.7%, and 64% of its customers above the threshold.

The near-perfect separation is partly a consequence of how the model works. Active days and recency dominate importance, and those same features define the low-value segment's profile, so the model is largely restating the segment definition. This is association, not independent corroboration. The value of the join is prioritisation, not evidence that the two models agree for independent reasons.

## 9.4 Decision Distribution

Applying the frozen threshold to the 5,281 test customers yields the operating decision split.

**Table 30.** Decision distribution of the 5,281 test customers at the frozen threshold.

| Decision category | Customers | Share |
|---|---|---|
| At or above threshold | 4,402 | 83.36% |
| Below threshold | 879 | 16.64% |

Eighty-three percent of the test cohort sits above the threshold. That is a high proportion, and it follows from two facts already stated: the threshold was chosen to favour recall, and the test cohort is dominated by customers who were already inactive-prone. A business deploying this rule would face a large flagged population, which is why the strategy layer in Chapter 12 attaches a priority and a cost level to each segment rather than treating all flagged customers identically.

## 9.5 What the Integrated View Supports

The integrated view supports three operational statements, each of which is a measured association rather than a causal claim.

- The higher-value segment is smaller, older, and less at risk by both prediction and observation; protecting it is a value-retention problem.

- The lower-value segment is larger, less recent, and almost entirely flagged; reactivating it is a cost-efficiency problem, because most of its members will not respond to a costly intervention.

- A single threshold does not produce a workable prioritisation on its own; the segment context is what makes the flag actionable.

## 9.6 Boundaries of the Integrated View

Four boundaries apply to everything in this chapter. The segments are **descriptive**: they summarise measured behaviour and do not identify a cause of that behaviour. The churn score is **not leakage-free historical prediction of a future population**: it is evaluated on a later snapshot of largely the same customers. The strategies in Chapter 12 are **hypotheses**, not proven interventions, and no uplift or return on investment is estimated. And the full-history segmentation used elsewhere in the report is **not the partition** shown here; the two differ in cutoff and, as noted, in cluster numbering.

# 10. System Architecture


## 10.1 Overview

CustomerLens is a single installable Python package, `cbsi`, organised into layers that mirror the analysis. Data ingestion and schema handling sit at the base; preprocessing and feature engineering build the customer table; clustering and churn are independent modelling sub-packages that both consume the feature table; profiling and the insight engine convert model output into named segments and strategies; and the Streamlit application presents everything through six destinations.

![Figure 22](report_assets/fig_architecture.png)

**Figure 22.** Layered architecture of the CustomerLens package. Each layer depends only on the layers below it, and the two modelling sub-packages are independent of each other, which is what allows segmentation and churn to be validated separately.

The layering is deliberate. The clustering sub-package never imports the churn sub-package, and neither imports the application. This separation is what allows the segmentation to be refitted at an earlier cutoff for Chapter 9 without dragging the churn pipeline with it, and what allows the application to be tested against synthetic bundles without a workbook.

## 10.2 Pipeline Stages

A full analysis runs seven stages in sequence.

![Figure 23](report_assets/fig_clustering_workflow.png)

**Figure 23.** End-to-end analysis workflow. The workbook is ingested and classified, features are built as of a cutoff, candidate segmentations are screened and ranked, the winner is audited for stability, churn snapshots are constructed and modelled, and the outputs are assembled into one bundle for the dashboard.

1. **Ingestion.** Both worksheets are read, concatenated, renamed to the canonical schema and type-checked.

2. **Preprocessing.** Every row is classified into exactly one quality category under the documented precedence, and the eligible purchase and usable return scopes are separated.

3. **Features.** The customer feature table is built as of the analysis cutoff, with nine numeric clustering features and four descriptive columns.

4. **Segmentation.** Forty-six candidates are fitted, screened, ranked and audited; the selected partition and its stability record are retained.

5. **Churn.** Three temporal snapshots are constructed, three classifiers are compared on validation, the winner is calibrated, and the threshold is chosen on validation and frozen.

6. **Profiling and insight.** Each segment is profiled with relative indices and a dominant-category description, and the insight engine derives a strategy category, priority, actions, risks, opportunities and KPIs.

7. **Assembly.** All of the above is packed into a single `AnalysisBundle` that the application reads.

## 10.3 Module Map

**Table 31.** Module map of the cbsi package.

| Layer | Module | Responsibility |
|---|---|---|
| Data | `cbsi.data.ingestion` | Read workbooks, concatenate sheets, canonicalise columns |
| Data | `cbsi.data.schema` | Column names, types and validation rules |
| Preprocessing | `cbsi.preprocessing.transactions` | Row classification, purchase and return scopes |
| Features | `cbsi.features.customer` | Customer feature table as of a cutoff |
| Clustering | `cbsi.clustering.preprocessing` | Transform, scale and finite-value checks |
| Clustering | `cbsi.clustering.models` | K-Means, agglomerative and DBSCAN wrappers |
| Clustering | `cbsi.clustering.validation` | Internal metrics and eligibility screening |
| Clustering | `cbsi.clustering.selection` | Rank-sum selection with ordered tie-breaks |
| Clustering | `cbsi.clustering.stability` | Subsample audit and Adjusted Rand Index |
| Churn | `cbsi.churn.dataset` | Three temporal snapshots and labels |
| Churn | `cbsi.churn.models` | Trainer, comparison and model selection |
| Churn | `cbsi.churn.calibration` | Platt sigmoid calibration and threshold choice |
| Churn | `cbsi.churn.analysis` | Validation and test evaluation with confusion matrices |
| Profiling | `cbsi.profiling.segments` | Segment profiles and relative indices |
| Profiling | `cbsi.profiling.insights` | Strategy, priority, actions, risks and KPIs |
| Profiling | `cbsi.profiling.kpis` | KPI registry used by the dashboard |
| EDA | `cbsi.eda.*` | Dataset overview, quality, geography, products, statistics |
| Application | `cbsi.app.pipeline` | Orchestration into an `AnalysisBundle` |
| Application | `cbsi.app.state` | Session cache keyed by path, size and modification time |
| Application | `cbsi.app.views.*` | Six dashboard destinations |
| Application | `cbsi.app.theme` | Visual tokens and shared presentation helpers |

## 10.4 The Analysis Bundle and Session Cache

The application does not recompute the analysis on every interaction. `cbsi.app.pipeline` builds an `AnalysisBundle` once, and `cbsi.app.state` caches it under a fingerprint of the workbook path, size and modification time. If the file is unchanged, the cache is reused; if it changes, the bundle is rebuilt. The fingerprint is re-checked after the build, so a workbook edited mid-analysis raises an error rather than producing a bundle that does not match its source.

The bundle is the single contract between the pipeline and the views. It carries the metadata, the quality breakdown, the current and historical selections, the churn selection and split, the segment profiles and insights, and the EDA tables. Because every view reads from the same bundle, the numbers on one page cannot drift from the numbers on another.

## 10.5 Determinism and Configuration

**Table 32.** Determinism and configuration parameters.

| Parameter | Value | Where it is set |
|---|---|---|
| K-Means initialisations | 20 | Clustering candidate grid |
| Random seed | 42 | Clustering, stability and churn |
| K range | 2 to 10 | K-Means and agglomerative grids |
| DBSCAN epsilon grid | 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 1.00 | DBSCAN grid |
| DBSCAN minimum samples | 5, 10, 15, 20 | DBSCAN grid |
| Minimum clusters | 2 | Eligibility screen |
| Maximum noise fraction | 0.10 | Eligibility screen |
| Minimum cluster fraction | 0.02 | Eligibility screen |
| Maximum size ratio | 10.0 | Eligibility screen |
| Stability repetitions | 10 | Stability audit |
| Stability subsample fraction | 0.80 | Stability audit |
| Churn horizon | 90 days | Snapshot construction |
| Threshold policy | Validation F1 maximum | Threshold choice |

Every stochastic step is seeded, and the DBSCAN grid is enumerated rather than searched randomly, so a rerun on the same workbook produces the same candidate set, the same ranks and the same selected models.

## 10.6 Non-Goals

The architecture intentionally omits several components that a production system would need: no persistent database, no scoring service, no scheduler, no authentication, no export, and no logging beyond console output. These omissions are recorded as scope, not presented as simplifications to be corrected later. The system is an analytical prototype whose purpose is to make the evidence inspectable, and each omitted component would add operational surface without adding analytical value for that purpose.

# 11. Dashboard and Presentation


## 11.1 Purpose and Constraints

The dashboard exists to make the analysis legible to a commercial reader without requiring them to read code. Its constraint is that it must not distort the analysis to make it prettier: it must show the same numbers the report quotes, must label every fallback, and must not present a segment or a score without the caveats that qualify it.

The application is built with Streamlit [16] on top of the scikit-learn models [17] and runs locally. It does not start analysis until the user selects *Run analysis*, and it displays an explicit notice to that effect, so a reader cannot mistake an empty dashboard for a failed analysis.

## 11.2 The Six Destinations

The application exposes exactly six destinations. A seven-page future architecture that includes a dedicated ML Workflow page was specified during design but is not implemented, and this report describes only what exists.

**Table 33.** The six dashboard destinations and what each presents.

| Destination | Caption | What it shows |
|---|---|---|
| Intelligence Overview | Executive customer and risk view | Customer and revenue headline figures, value concentration, segment share and the highest-risk segment |
| Customer Segmentation | Segments, profiles and validation | Segment summary, behavioural heatmap, segment comparison, candidate ranking and stability record |
| Churn Intelligence | Calibration, threshold and test quality | Temporal design, snapshot overlap, calibration and threshold, validation comparison, test performance and confusion matrix |
| Customer Intelligence Explorer | Customer-level inspection | Filterable historical cohort and a per-customer panel of behaviour as of the test cutoff, segment and strategy |
| Business Insights | Testable segment strategies | Per-segment objective, recommended actions, risks, opportunities, KPIs and rationale |
| Data Laboratory | Dataset, quality and exploration | Sheet coverage, missingness, row eligibility, purchase and return flows, monthly activity, lifecycle and geography |

![Figure 24](report_assets/fig_repeat_lifecycle.png)

**Figure 24.** Repeat-purchase status and lifecycle mix of the eligible customer base, as presented in the Data Laboratory and referenced on the overview page.

## 11.3 Interaction and State

The sidebar carries the workbook location, the analysis status and a summary of the selected models. Running the analysis populates the session state with the bundle and its fingerprint. Moving between destinations does not recompute anything; each view reads the cached bundle. The sidebar reports the selected segmentation model, the historical segmentation model, the churn model, the customer count, the segment count and the test-cohort prevalence, so the models in force are always visible regardless of which page is open.

An error during analysis is captured and displayed as a message rather than a traceback. If the workbook changes during a run, the fingerprint mismatch is surfaced as an explicit instruction to rerun, not silently ignored.

## 11.4 The Customer Explorer

The explorer is the only destination that works at the customer level. It filters the historical cohort — by segment, by decision category, by risk band — and then shows a single customer's behaviour as of the test observation cutoff, their historical segment, and the strategy attached to that segment. It deliberately shows historical rather than full-history features, because showing full-history features next to a churn score computed at an earlier cutoff would present the customer's future to the reader as though it were known at scoring time.

## 11.5 The Data Laboratory

The Data Laboratory presents the evidence behind the headline numbers. It shows the two worksheets and their date ranges, the column missingness table, the row-eligibility waterfall, the purchase and return scopes, the monthly activity series, the repeat and lifecycle composition, and the country revenue table. It is the page a sceptical reader should open first, because it is where the exclusions and the sampling boundaries are visible rather than summarised.

![Figure 25](report_assets/fig_return_analysis.png)

**Figure 25.** Return behaviour across the customer base. Returns are a normal part of trading for a large minority of customers rather than a marker of a small problem group.

## 11.6 Graceful Degradation

When no workbook is present, the application runs on generated demo data and displays a visible banner stating that the data are synthetic. When a worksheet is malformed, the ingestion layer raises a typed error that the application catches and displays. When the segment count changes — because a different workbook supports a different number of clusters — the profiling, naming, colour assignment and every view iterate over whatever identifiers the bundle contains. No destination hard-codes two segments.

## 11.7 A Note on Figures

Every figure in this report is generated from the project's own pipeline outputs. They are computed charts and drawn diagrams, not screenshots of the running dashboard. The dashboard was exercised during development, but no screenshot of it is reproduced here, because a screenshot taken from a session with different data would not correspond to the numbers in this report, and a recreated mock-up would misrepresent itself as a capture of the running application. The figures show the analysis; the dashboard presents the same analysis interactively.

# 12. Segment Playbook and Strategy


## 12.1 From Measurement to Strategy

A segment profile is a description; a strategy is a proposal. The step between them is a decision rule, and a rule that lives only in a presenter's head cannot be audited. CustomerLens derives the strategy mechanically from measured relative indices, using fixed thresholds and a fixed decision order, so the same profile always produces the same recommendation.

## 12.2 The Derivation Rule

Relative indices express a segment's mean against the customer-base mean: 1.0 is average, 1.20 or above is treated as a high signal, and 0.80 or below as a low signal. The rule then tests the signals in a fixed order and stops at the first match.

**Table 34.** Strategy derivation rule. The conditions are tested in order and the first match determines the category.

| Order | Condition | Category | Priority rule |
|---|---|---|---|
| 1 | Monetary high and recency high (less recent) | RETENTION | High |
| 2 | Monetary high and frequency high | LOYALTY | High |
| 3 | Frequency low and recency high | REACTIVATION | Medium |
| 4 | Monetary low or frequency low | VALUE_DEVELOPMENT | Medium |
| 5 | Monetary high | LOYALTY | High |
| 6 | Product breadth low | CROSS_SELL | Medium |
| 7 | Otherwise | ENGAGEMENT | Low |

Two features of the rule matter. First, it is monotone and total: every profile receives exactly one category, and the category does not depend on processing order. Second, the thresholds are policy, not estimates; changing the constant in one place regenerates every playbook consistently.

## 12.3 Playbook for the Higher-Value Segment

The higher-value segment has a monetary index of 1.842 and a frequency index of 1.711, and it matches rule 2: **LOYALTY**, priority **High**, objective *protect existing value*.

**Table 35.** Recommended actions, risks and measures for the higher-value segment.

| Element | Content |
|---|---|
| Segment | Higher-Value, Frequent Customers (2,958 customers, 50.3% of the base, 92.7% of customer revenue) |
| Strategy | LOYALTY; priority High; objective: protect existing value |
| Actions | Loyalty recognition proportionate to established activity; personalisation from observed product history; complementary-product cross-sell tested with monitoring |
| Primary risk | No strong relative risk signal; the exposure is erosion, not collapse, so the segment must be monitored rather than rescued |
| Measured evidence | Monetary index 1.84, frequency index 1.71, recency index 0.46, product-breadth index 1.68 |
| KPIs to watch | Monetary value, frequency, recency, average order value |
| Observed inactivity context | Mean predicted risk 0.473; observed churn rate 36.7% on the test snapshot |

The measured evidence supports the category, and nothing more. The segment spends more, buys more often and buys more recently than average, so protecting that behaviour is the highest-value use of attention. Whether a loyalty programme would protect it is unmeasured, and the report does not assert that it would.

## 12.4 Playbook for the Lower-Value Segment

The lower-value segment has a frequency index of 0.280 and a recency index of 1.543, and it matches rule 3: **REACTIVATION**, priority **Medium**, objective *reactivate inactive customers*.

**Table 36.** Recommended actions, risks and measures for the lower-value segment.

| Element | Content |
|---|---|
| Segment | Lower-Value, Infrequent Customers (2,920 customers, 49.7% of the base, 7.3% of customer revenue) |
| Strategy | REACTIVATION; priority Medium; objective: reactivate inactive customers |
| Actions | Low-cost reactivation messaging focused on the next purchase; modest return offers tested with a control group; monitor recency and repeat activity before spending more |
| Primary risk | Purchasing is less recent (recency index 1.54), less frequent (frequency index 0.28) and lower in value (monetary index 0.15) than the base |
| Measured evidence | Frequency index 0.28, recency index 1.54, monetary index 0.15, product-breadth index 0.32 |
| KPIs to watch | Recency, frequency, active days, repeat purchase rate |
| Observed inactivity context | Mean predicted risk 0.866; observed churn rate 73.8% on the test snapshot |

The priority is Medium rather than High because the numbers say so: the segment is large, largely inactive and worth 7.3% of revenue, so a costly intervention would spend a great deal to chase a small share of value. The playbook is therefore built around low-cost contact and controlled testing.

## 12.5 The KPI Registry

Every recommended measure is drawn from a registry that records the formula, numerator, denominator, window, unit and limitations of each indicator, and marks whether it is computed from the workbook or awaits future measurement. The distinction is the point: a KPI cannot silently migrate from "we can compute this today" to "here is a number".

**Table 37.** KPI registry. Thirteen indicators are computed from the workbook; four are marked *Future* because they require future measurement.

| Key | Indicator | Status | Unit |
|---|---|---|---|
| customer_count | Customers | Computed | customers |
| customer_share | Share of assigned customers | Computed | proportion |
| frequency | Orders per customer | Computed | orders |
| monetary | Monetary value per customer | Computed | price units |
| avg_order_value | Average order value per customer | Computed | price units per order |
| recency_days | Recency | Computed | days |
| active_days | Active purchase days | Computed | days |
| unique_products | Product breadth | Computed | stock codes |
| avg_items_per_invoice | Items per order | Computed | units per order |
| return_rate | Return rate | Computed | proportion |
| tenure_days | Tenure | Computed | days |
| historical_inactivity_prevalence | Historical inactivity prevalence | Computed | proportion |
| above_threshold_share | Share at/above threshold | Computed | proportion |
| repeat_purchase_rate | Repeat purchase rate | Future | proportion |
| campaign_response_rate | Campaign response rate | Future | proportion |
| retention_rate_after_intervention | Retention rate after intervention | Future | proportion |
| incremental_revenue | Incremental revenue | Future | price units |

The four future-measurement indicators are the ones a strategy evaluation would need. Marking them as future rather than estimated is deliberate: the project can describe who is at risk but cannot report a response rate it never measured.

## 12.6 Priority and Cost Discipline

Three principles govern how the playbook is meant to be used.

- **Match treatment cost to value at stake.** The higher-value segment justifies a higher-touch intervention; the lower-value segment does not.

- **Test before scaling.** Every recommended action is framed as a test with a control group, because the association that justified the action is not evidence that the action works.

- **Measure with the registry, not with anecdotes.** A KPI is evidence only if its definition was fixed before the result was seen.

## 12.7 Evaluating a Strategy Honestly

If a business ran one of these playbooks, the honest evaluation would have four properties. It would compare treated and untreated customers from the same segment, measure the four future KPIs rather than the thirteen descriptive ones, report the incremental difference rather than the treated group's absolute outcome, and state the cost alongside the benefit. None of these steps is performed in this project; they are described so that the boundary between what is measured here and what would be measured later is unmistakable.

No strategy in this chapter is proven to work. No uplift, incremental revenue or return on investment is estimated. The categories are derived from measured descriptions and the actions are proportionate hypotheses; the report does not claim that acting on them would change customer behaviour, and it does not claim that the cost of the recommended actions is known, because the dataset contains no cost data.

# 13. Testing, Verification and Limitations


## 13.1 Test Strategy

The test suite is organised around contracts rather than around implementation details. Each test asserts a property that the rest of the system relies on: that the schema is canonical, that every row is classified once, that selection is deterministic, that no feature leaks across a cutoff, that calibration is bounded, and that the dashboard reads the same bundle the report describes.

Tests fall into four groups. Unit tests cover schema, ingestion, preprocessing, features and statistics. Property tests cover the invariants that must hold for any input — one classification per row, partition of the row set, monotone thresholds. Integration tests cover the pipeline from workbook to bundle. Interface tests cover the views against synthetic bundles, including the noise-handling and stability-display paths.

## 13.2 Test Inventory

**Table 38.** Test modules and the number of tests each contributes.

| Module | Tests | Focus |
|---|---|---|
| `test_data_schema.py` | 1 | Canonical column names and types |
| `test_data_ingestion.py` | 9 | Sheet concatenation, renaming, type conversion |
| `test_data_quality.py` | 15 | Classification precedence and reconciliation |
| `test_preprocessing.py` | 25 | Scope separation and invalid-row handling |
| `test_returns_pipeline.py` | 1 | Returns reach profiles but not the purchase ledger |
| `test_features.py` | 25 | Feature definitions, as-of cutoffs, finite checks |
| `test_customer_snapshot.py` | 28 | Customer snapshot construction |
| `test_clustering.py` | 31 | Candidate grid, metrics and scaling |
| `test_clustering_stability.py` | 46 | Subsample audit and ARI |
| `test_selection.py` | 13 | Screening, rank sum, deterministic tie-breaks |
| `test_noise_handling.py` | 10 | DBSCAN noise treatment downstream |
| `test_churn.py` | 21 | Snapshot construction and model comparison |
| `test_churn_as_of.py` | 6 | Cutoff exclusivity and leakage guards |
| `test_churn_calibration.py` | 29 | Calibration bounds and threshold policy |
| `test_profiling.py` | 44 | Profile and relative-index correctness |
| `test_insights.py` | 61 | Strategy derivation and rationale text |
| `test_kpis.py` | 12 | KPI registry structure and status rules |
| `test_segment_identity.py` | 3 | Duplicate labels remain distinct segments |
| `test_app.py` | 28 | Application structure and page routing |
| `test_app_pipeline.py` | 14 | Bundle assembly and caching |
| `test_app_presentation.py` | 34 | Presentation helpers and formatting |
| `test_app_stability_noise.py` | 4 | Stability and noise display paths |
| `test_eda.py` | 27 | Overview, quality, geography and product EDA |
| `test_real_workbook.py` | 6 | End-to-end reconciliation on the real workbook |

The suite collects 493 tests. A full run on the development machine completed with **487 passed and 6 skipped** in approximately 62 seconds. The six skipped tests are precisely the real-workbook reconciliation tests, which require the environment variable `CBSI_REAL_WORKBOOK` to point at the workbook and are skipped when it is absent. They are not silently passing; they are not running, and the report says so.

## 13.3 What the Tests Guarantee, and What They Do Not

The tests guarantee that the code does what the contracts say on the inputs they exercise. They do not guarantee that the statistical choices are the right ones, that the two-cluster solution is the best possible description of the business, or that the model will behave the same way on a different dataset. Those are analytical judgements, and they are argued in Chapters 5 to 9 rather than tested.

One guarantee is worth naming because it is the kind of error that ruins a churn model silently. The `test_churn_as_of.py` tests assert that a transaction exactly on a cutoff is excluded from the observation window and included in the prediction window, and that a feature table built at a cutoff cannot contain a value derived from a later date. If that invariant failed, every churn metric in this report would be inflated and nothing else in the pipeline would notice.

## 13.4 Reproduction Procedure

The analysis is reproducible from the repository without modification.

1. Install the package and its development dependencies from the lockfile.

2. Place the Online Retail II workbook at the path the application expects, or set the dataset path in the sidebar.

3. Run the test suite to confirm the environment; the six real-workbook tests run if the workbook variable is set.

4. Run the analysis through the application, or through the pipeline entry point, which produces the bundle and the tables.

5. Compare the resulting metadata — 1,067,371 raw rows, 779,425 eligible rows, 5,878 customers, 36,969 invoices and GBP 17,374,804.27 of monetary value — with the figures in Chapter 4.

Every stochastic step is seeded, and the candidate grid is enumerated, so the same workbook produces the same selection and the same profiles. The only non-determinism a user should see is timing.

## 13.5 How This Report Was Verified

The numbers in this report were not retyped from memory. They were read from the artefacts produced by a single run of the pipeline and stored in the report asset directory: the analysis bundle in `results.json`, and the accompanying CSV tables for profiles, churn comparison, temporal snapshots, overlap, reliability bins, stability, feature importance and the EDA. Each chapter quotes values that appear in one of those files. Where a figure was needed, it was generated from the same tables rather than drawn by hand.

## 13.6 Limitations

**Table 39.** Consolidated limitations, their consequence for the claims made here, and where each is addressed.

| Area | Limitation | Consequence | Addressed in |
|---|---|---|---|
| Sampling | All 4,611 training customers reappear in validation and test | Metrics describe later behaviour of largely the same customers, not an independent cohort | 8.2, 8.10 |
| Temporal | A single three-snapshot split from one retailer | No estimate of variance across periods or businesses | 8.7, 8.10 |
| Classification | Recall of 0.962 depends on a low, policy-chosen threshold | High recall is not a property of the model in general | 8.6, 8.7 |
| Threshold | Chosen to maximise F1 on one validation snapshot | Sensitive to base rate; precision falls when prevalence falls | 8.5, 8.6 |
| Segmentation scope | Full-history segmentation includes all two years | It is a description, not a leakage-free historical predictor | 9.1, 9.6 |
| Segmentation timing | The historical refit inverts cluster numbering | Joins must use the label, never the raw cluster id | 9.2 |
| Strategy | No uplift experiment, no cost data | Strategies are hypotheses; no ROI is claimed | 12.6–12.8 |
| Data | 22.77% of rows are anonymous; no cost or margin column | Revenue is a lower bound and gross, not profit | 4.5 |
| Deployment | Local Streamlit prototype, no auth, no export, no service | Not production-ready and not claimed to be | 3.5, 10.6 |

## 13.7 Threats to Validity

Three threats deserve separate mention because they would be easy to overlook.

**Construct validity.** Inactivity is defined as 90 days without an eligible purchase. A customer who moved to a different channel, or who buys annually by design, will be labelled inactive even though the relationship continues. The label measures the behaviour that the data can see, not the behaviour that the business cares about in every case.

**External validity.** The dataset is a single United Kingdom giftware wholesaler observed between 2009 and 2011. Its seasonality, its wholesale mix and its return behaviour are properties of that business. Nothing in this report establishes that the two-cluster structure or the churn model would transfer to a different retailer, a different country or a different period.

**Conclusion validity.** Several results rest on thresholds that were chosen rather than estimated: the 90-day inactivity horizon, the 1.20 and 0.80 index bands, the 2% minimum cluster fraction and the 0.10 noise ceiling. Each is documented and each could reasonably be set differently. The report's defence is transparency: a reader can see every threshold, disagree with it, and know exactly which results would change.

# 14. Conclusion and Future Work


## 14.1 Summary of Findings

The project set out to convert two years of retail transactions into segments a manager can name and a risk score a manager can act on, without overstating what the evidence supports. It did so, and the results are modest in exactly the way the data are modest.

The eligible base is 779,425 purchase rows, 5,878 identified customers and GBP 17.37 million of gross customer value, after removing 27.0% of the workbook for duplication, anonymity and returns. The base is highly concentrated: the top decile of customers holds 63.9% of value and the top half holds 93.6%, while 72.4% of customers buy more than once and 40.8% are dormant by the project's lifecycle rule.

Across 46 candidate partitions, the evidence supports a two-group solution. K-Means with two clusters ranks first on silhouette (0.347), Calinski–Harabasz (4,226) and Davies–Bouldin (1.074), and its partition survives ten subsample refits with a mean Adjusted Rand Index of 0.980. The two groups are almost equal in size and differ by a factor of thirteen in revenue. The same two-group structure reappears when the data are truncated at an earlier cutoff, which is the strongest evidence in the report that it is not an artefact of the full observation window.

The churn model estimates 90-day inactivity with moderate discrimination and approximate calibration. Gradient Boosting is selected on validation PR-AUC (0.897), calibrated with a Platt sigmoid, and operated at a frozen threshold of 0.3436. On the one-shot test snapshot it reaches PR-AUC 0.820 and ROC-AUC 0.797, with recall 0.962 and precision 0.653 at the operating point and a Brier score of 0.197 against a prevalence baseline of 0.246. Precision falls and calibration drifts when the base rate falls, and the report states both rather than hiding them behind the headline recall.

## 14.2 Contributions

The project makes five contributions, each of which is a piece of engineering or reporting that can be inspected.

- A documented, single-pass row classification that accounts for every one of the 1,067,371 raw rows under a fixed precedence, with the overlapping conditions reconciled explicitly.

- A segmentation procedure that treats model selection as a screening problem, refuses degenerate partitions before ranking them, and audits the winner's stability rather than assuming it.

- A temporal churn design that separates observation from prediction at every cutoff, tunes the threshold on validation data only, and evaluates once on test.

- An integrated customer view that refits the segmentation at the prediction cutoff so that the segment joined to a churn score contains no information from the prediction window.

- A strategy layer that derives recommendations mechanically from measured indices, labels every KPI with its computation status, and refuses to convert an association into a claimed effect.

## 14.3 Future Work

Six extensions would materially strengthen the evidence, and each addresses a specific limitation rather than adding capability for its own sake.

- **An independent cohort.** Recruiting a held-out set of customers — rather than a later snapshot of the same customers — would convert the current metrics into a genuine generalisation estimate.

- **A controlled retention test.** Running one playbook against a randomly assigned control group would allow the four future-measurement KPIs to become measured ones, and would be the first real evidence about whether the strategies work.

- **Cost and margin data.** Adding cost would let the analysis distinguish high-revenue from high-margin customers and price the recommended interventions.

- **Directional explanations.** Per-customer contribution values would let the dashboard explain why a specific customer is at risk, not only that they are.

- **A finer partition with a different family.** Gaussian mixtures or a deeper hierarchy might resolve sub-structure inside the higher-value group that two K-Means clusters necessarily merge; the current selection framework could screen and rank them without change.

- **Monitoring for drift.** A deployed version would need to watch prevalence, calibration and segment composition over time, because the report has already shown that calibration does not transfer when the base rate moves.

## 14.4 Closing Statement

CustomerLens is an analytical prototype. It runs locally, reads one workbook, produces one segmentation and one churn model, and presents them through six dashboard destinations. It has no authentication, no export, no scoring service and no forecasting component, and it does not claim to. What it does have is a traceable chain from every reported number back to the transaction rows that produced it, an explicit account of every exclusion and every assumption, and a set of results that are reported at the strength the evidence supports. For a project whose subject is customer behaviour, that discipline — describing what is measured, separating it from what is inferred, and refusing to claim what was not tested — is the most transferable result.

# References

[1] D. Chen, "Online Retail II," UCI Machine Learning Repository, 2012. doi: 10.24432/C5CG6D.

[2] A. M. Hughes, *Strategic Database Marketing*. Chicago, IL, USA: Probus Publishing, 1994.

[3] J. MacQueen, "Some methods for classification and analysis of multivariate observations," in *Proc. 5th Berkeley Symp. on Mathematical Statistics and Probability*, Berkeley, CA, USA, 1967, pp. 281–297.

[4] J. H. Ward, "Hierarchical grouping to optimize an objective function," *Journal of the American Statistical Association*, vol. 58, no. 301, pp. 236–244, 1963.

[5] M. Ester, H.-P. Kriegel, J. Sander, and X. Xu, "A density-based algorithm for discovering clusters in large spatial databases with noise," in *Proc. 2nd Int. Conf. on Knowledge Discovery and Data Mining (KDD-96)*, Portland, OR, USA, 1996, pp. 226–231.

[6] P. J. Rousseeuw, "Silhouettes: a graphical aid to the interpretation and validation of cluster analysis," *Journal of Computational and Applied Mathematics*, vol. 20, pp. 53–65, 1987.

[7] T. Caliński and J. Harabasz, "A dendrite method for cluster analysis," *Communications in Statistics*, vol. 3, no. 1, pp. 1–27, 1974.

[8] D. L. Davies and D. W. Bouldin, "A cluster separation measure," *IEEE Transactions on Pattern Analysis and Machine Intelligence*, vol. PAMI-1, no. 2, pp. 224–227, 1979.

[9] L. Hubert and P. Arabie, "Comparing partitions," *Journal of Classification*, vol. 2, no. 1, pp. 193–218, 1985.

[10] J. Platt, "Probabilistic outputs for support vector machines and comparisons to regularized likelihood methods," in *Advances in Large Margin Classifiers*, A. J. Smola, P. Bartlett, B. Schölkopf, and D. Schuurmans, Eds. Cambridge, MA, USA: MIT Press, 1999, pp. 61–74.

[11] T. Saito and M. Rehmsmeier, "The precision-recall plot is more informative than the ROC plot when evaluating binary classifiers on imbalanced datasets," *PLoS ONE*, vol. 10, no. 3, e0118432, 2015.

[12] G. W. Brier, "Verification of forecasts expressed in terms of probability," *Monthly Weather Review*, vol. 78, no. 1, pp. 1–3, 1950.

[13] J. H. Friedman, "Greedy function approximation: a gradient boosting machine," *Annals of Statistics*, vol. 29, no. 5, pp. 1189–1232, 2001.

[14] L. Breiman, "Random forests," *Machine Learning*, vol. 45, no. 1, pp. 5–32, 2001.

[15] D. W. Hosmer, S. Lemeshow, and R. X. Sturdivant, *Applied Logistic Regression*, 3rd ed. Hoboken, NJ, USA: Wiley, 2013.

[16] Streamlit Inc., "Streamlit documentation," 2024. [Online]. Available: https://docs.streamlit.io

[17] F. Pedregosa *et al.*, "Scikit-learn: machine learning in Python," *Journal of Machine Learning Research*, vol. 12, pp. 2825–2830, 2011.

[18] W. McKinney, "Data structures for statistical computing in Python," in *Proc. 9th Python in Science Conference*, Austin, TX, USA, 2010, pp. 56–61.

[19] C. R. Harris *et al.*, "Array programming with NumPy," *Nature*, vol. 585, pp. 357–362, 2020.

[20] Python Software Foundation, "Python 3 documentation," 2024. [Online]. Available: https://docs.python.org/3/

[21] pytest-dev, "pytest documentation," 2024. [Online]. Available: https://docs.pytest.org

[22] ReportLab Europe Ltd., "ReportLab PDF library user guide," 2024. [Online]. Available: https://docs.reportlab.com

[23] J. D. Hunter, "Matplotlib: a 2D graphics environment," *Computing in Science & Engineering*, vol. 9, no. 3, pp. 90–95, 2007.

# Appendix A. Repository Map and Reproduction


## A.1 Repository Layout

**Table 40.** Top-level repository layout.

| Path | Contents |
|---|---|
| `src/cbsi/` | The installable analysis package: data, preprocessing, features, clustering, churn, eda, profiling and app sub-packages |
| `tests/` | Twenty-five test modules collecting 493 tests |
| `data/` | Dataset location; the raw workbook is not redistributed with the report |
| `config/` | Reserved for runtime configuration; the analysis itself is configured by documented constants in the package |
| `docs/` | Project documentation, including the product specification described in Chapter 2 |
| `notebooks/` | Exploratory notebooks |
| `reports/university_submission/` | This report and its generated assets |
| `pyproject.toml`, `uv.lock` | Package metadata and the locked dependency set |
| `LICENSE` | Project licence |

## A.2 Reproduction Checklist

The following sequence reproduces every number in this report.

1. Create a Python environment from `uv.lock` and install the package in editable mode.

2. Run `pytest -q`; expect 487 passed and 6 skipped unless the real-workbook variable is set.

3. Point the application at `online_retail_II.xlsx`, or set `CBSI_REAL_WORKBOOK`.

4. Select *Run analysis*; wait for the bundle to build (approximately one hundred seconds on a laptop).

5. Inspect the Data Laboratory for the row counts in Chapter 4, the Churn Intelligence page for the metrics in Chapter 8, and the Customer Segmentation page for the profiles in Chapter 7.

6. Compare against the tables in this report; they were produced from the same bundle.

## A.3 Environment

The analysis was run on Python 3 with pandas, NumPy and scikit-learn [17]–[20]. The figures were produced with Matplotlib [23]. The dashboard is Streamlit [16]. Tests use pytest [21]. The report PDF was produced with ReportLab [22]. No component of the report generation touches the analysis code or the dataset.

# Appendix B. Clustering Candidate Results


## B.1 Leading Eligible Candidates

**Table 41.** The ten highest-ranked eligible candidates. The selected solution is rank 1.

| Rank | Model | k | Silhouette | Calinski–Harabasz | Davies–Bouldin | Balance |
|---|---|---|---|---|---|---|
| 1 | K-Means | 2 | 0.3468 | 4,226.11 | 1.0739 | 0.987 |
| 2 | Agglomerative (Ward) | 2 | 0.3242 | 3,733.44 | 1.0924 | 0.622 |
| 3 | K-Means | 3 | 0.2821 | 3,439.00 | 1.2114 | 0.545 |
| 4 | K-Means | 4 | 0.2802 | 3,065.53 | 1.1511 | 0.383 |
| 5 | K-Means | 5 | 0.2499 | 2,780.46 | 1.2726 | 0.483 |
| 6 | K-Means | 6 | 0.2443 | 2,564.42 | 1.2399 | 0.399 |
| 7 | Agglomerative (Ward) | 4 | 0.2457 | 2,533.96 | 1.2456 | 0.343 |
| 8 | Agglomerative (Ward) | 3 | 0.2377 | 2,901.16 | 1.3833 | 0.772 |
| 9 | K-Means | 7 | 0.2278 | 2,360.36 | 1.2728 | 0.190 |
| 10 | K-Means | 9 | 0.2217 | 2,131.89 | 1.2591 | 0.234 |

## B.2 The DBSCAN Counter-Example

The best DBSCAN configuration on internal metrics — epsilon 1.00, minimum samples 10 — does not appear in the ranking at all, because it was screened out before ranking. Its numbers are worth recording because they show why screening is not optional.

**Table 42.** The highest-silhouette DBSCAN candidate, rejected on structural grounds.

| Metric | Value |
|---|---|
| Clusters | 2 |
| Noise fraction | 5.84% |
| Coverage | 94.16% |
| Silhouette | 0.4893 |
| Calinski–Harabasz | 85.39 |
| Davies–Bouldin | 0.4416 |
| Smallest cluster | 13 customers |
| Cluster size ratio | 424.8 |
| Rejection reasons | Undersized cluster; extreme imbalance |

A silhouette of 0.489 is higher than the selected solution's 0.347, and a reader who ranked on silhouette alone would pick this configuration. It separates thirteen customers from the remaining 5,522 and calls that a segmentation. The screening rules reject it, which is the entire argument for having them.

# Appendix C. Supplementary Figures

![Figure 26](report_assets/fig_product_revenue.png)

**Figure 26.** Revenue by product for the highest-earning stock codes. The catalogue is broad and no single product dominates, which is why customer behaviour rather than assortment is the segmentation basis.

![Figure 27](report_assets/fig_feature_outliers.png)

**Figure 27.** Box plots of Recency, order frequency and monetary value on the raw scale (top) and after the log1p transform (bottom). The raw scale crowds almost every customer into the first few per cent of each axis; after the transform the spread becomes visible, which is why the pipeline transforms before scaling.

# Appendix D. Document Production Notes


## D.1 Sources of Every Number

Every quantitative statement in this report traces to one of two places: a table or JSON artefact produced by the analysis pipeline and stored with the report assets, or a value computed from one of those artefacts by arithmetic that is shown in the text. No figure was estimated, interpolated or rounded from a different value to make a comparison look closer.

## D.2 Figures

All twenty-seven figures are generated programmatically. Five are drawn diagrams of workflows and architecture; the remainder are charts computed from the pipeline's own outputs. None is a screenshot, and none is a mock-up of the running dashboard. This is stated again here because a reader is entitled to know what a figure is before trusting what it shows.

## D.3 What Was Not Performed

Three things that a reader might assume were done were not. No screenshot of the running dashboard is included, for the reasons given in Section 11.7. No visual inspection of a rendered dashboard against the report was performed; the dashboard was exercised during development, but that is not the same claim. And no independent cohort, uplift test or cost analysis was run, because the dataset does not contain the information those would require.

## D.4 Typesetting

The report is set in DejaVu Serif for body text and DejaVu Sans for headings, with fonts embedded in the PDF so that the document renders identically on a machine that lacks them. It is typeset at A4 with symmetric margins, running headers and footers, a generated table of contents, a list of figures and a list of tables. All figures are embedded at a resolution high enough to remain legible in print, and every table is set with repeating header rows so that a table broken across pages remains readable.
