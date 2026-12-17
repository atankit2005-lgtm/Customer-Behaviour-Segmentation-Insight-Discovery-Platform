# Report Validation Record

**Deliverable:** CustomerLens — Customer Behaviour Segmentation & Insight Discovery Platform
**Course:** CSE276 — Artificial Intelligence Foundations, Lovely Professional University
**Generated:** 27 November 2026
**Output directory:** `reports/university_submission/`

---

## 1. Deliverables

| File | Size | Notes |
|---|---|---|
| `CustomerLens_University_Project_Report.pdf` | 3,671,730 bytes | Final PDF, A4, 66 pages |
| `CustomerLens_University_Project_Report.md` | 133,127 bytes | Markdown twin of the PDF body |
| `report_assets/` | 68 files | 28 PNG charts/diagrams, 38 CSV tables, 2 JSON result files |
| `REPORT_VALIDATION.md` | this file | Validation record |

## 2. Generation Method

- **Typesetting:** ReportLab Platypus (`reportlab` 5.1.2) with a custom Markdown-subset parser
  (`build/make_report.py`). Body text is DejaVu Serif, headings DejaVu Sans, code DejaVu Sans Mono;
  all fonts are embedded in the PDF.
- **Page furniture:** running header, footer with university/course on the left and month on the right,
  centred page number; suppressed on the cover.
- **Cross-references:** figure, table and heading numbers are assigned in a pre-pass over the source
  (`build/src/part1.md`–`part4.md`), so numbering is identical in the PDF and the Markdown twin.
  Page numbers for the table of contents, list of figures and list of tables are resolved by invisible
  page markers and a repeated render loop; the build reports *"page map stable after 2 passes"*.
- **Figures:** all charts are computed from the pipeline's own outputs (`build/analyze.py`) or drawn
  programmatically as diagrams (`build/diagrams.py`). No screenshot of the running dashboard is
  included and no figure is presented as a screenshot.
- **Data provenance:** every quantitative claim traces to `results.json` / CSV artefacts in
  `report_assets/` produced by running the repository's analysis bundle on the real workbook.

## 3. Automated Validation Results

| Check | Result |
|---|---|
| PDF opens and parses (PyMuPDF) | Pass |
| Page count | 66 |
| File size | 3,671,730 bytes (3.67 MB) |
| Page size | A4 (595.28 × 841.89 pt) |
| Embedded font check | Pass — every visible glyph uses an embedded DejaVu Serif/Sans/Mono subset; no Helvetica-rendered spans remain (one unused Helvetica entry persists in a resource dictionary but draws nothing) |
| PDF metadata | Title and author (three team members) present |
| Text extraction | Pass — all pages return extractable text, no U+FFFD replacement characters |
| Unresolved template tokens (`[[...]]`) | None |
| Chapters present | 1–14, References, Appendices A–D |
| Preliminary pages present | Cover, Certificate, Declaration, Acknowledgement, Abstract, Table of Contents, List of Figures, List of Tables, Abbreviations |
| University / course / faculty / team strings | Present (checked in extracted text) |
| Key figures cross-checked against evidence | 1,067,371 raw rows; 46 candidates; silhouette 0.347; ARI 0.980; frozen threshold 0.3436; test PR-AUC 0.820; recall 0.962; precision 0.653; 5,281 customers; 83.36% / 16.64% decision split; Brier 0.197 vs 0.246 baseline |
| Population reconciliation | Pass — §9.2 states 5,878 full-history versus 5,281 historical customers, the 597 difference, and GBP 402,890.43 (2.32% of full-history eligible revenue); both counts are unchanged elsewhere in the report |
| Abstract wording | Pass — "a substantial minority of accounts purchase only once" replaces the earlier blanket claim; nine numeric **clustering** features are separated from the descriptive return-behaviour/tenure/lifecycle/country fields |
| Faculty title consistency | Pass — all three mentor references (cover, certificate, acknowledgement) read "Mrs/Ms Ramanjeet Kaur Dhaliwal"; no untitled occurrence remains in the PDF or the Markdown twin |
| Figure captions | 27, numbered 1–27 without gaps |
| Table captions | 42, numbered 1–42 without gaps |
| Markdown asset links | 27 references, all resolve to files in `report_assets/` |
| TOC page numbers | Spot-checked against rendered headings — match (e.g. Chapter 9 → 44, References → 62, Appendix C → 65) |
| List of Figures page numbers | Spot-checked — match (Figure 17 → 40, Figure 27 → 65) |
| List of Tables page numbers | Spot-checked — match (Table 19 → 36, Table 42 → 64) |
| Citations | [1]–[23] all cited in body text (including the range citation [17]–[20] in Appendix A.3) |
| Signature / signing placeholders | None — full-text search of all 66 pages finds no signature field, signature line, signing block or blank signing date; the only matches for "signed" are ordinary uses such as "quantity is signed" and "assigned" |

## 4. Visual Inspection Performed

Pages rendered at 100–110 dpi and inspected directly. Layout defects found were corrected and the
document was re-rendered; the page numbers below refer to the final 66-page build.

| Page | Content | Result |
|---|---|---|
| 1 | Cover | Pass — balanced layout; all cover elements legible, faculty line reads "Mrs/Ms Ramanjeet Kaur Dhaliwal" on one line without wrapping |
| 2 | Certificate | Pass — signature line and signing date removed; certification text, team table and "Course Faculty: Mrs/Ms Ramanjeet Kaur Dhaliwal" preserved |
| 3 | Declaration | Pass — two-column table (Name, Registration number), caption "Team members included in the project declaration.", no date line |
| 4 | Acknowledgement | Pass — mentor named as "Mrs/Ms Ramanjeet Kaur Dhaliwal"; paragraph reflows cleanly, no spacing or wrap defect |
| 5 | Abstract | Pass — both corrections present and reflow cleanly ("a substantial minority of accounts purchase only once"; the clustering/descriptive feature split) |
| 8 | Table of Contents (continuation) | Pass — dot leaders and page numbers aligned |
| 10 | List of Figures | **Corrected** — page numbers no longer wrap or print as placeholders |
| 11 | List of Tables | Pass — 42 entries with aligned numbers; Table 2 caption updated and still points to page 3 |
| 12 | Chapter 1 opening | Pass |
| 14 | Team and Responsibilities | Pass — 40/30/30 allocation with "agreed, not measured" caveat |
| 15 | Section 2.4 Contribution Statement | Pass — signature-block sentence removed, paragraph reflows cleanly |
| 36 | Table page + timeline figure (Chapter 8.2) | Pass — headers not broken, figure legible |
| 40 | Churn test tables + confusion matrix | Pass — no clipping, caption correct |
| 41 | Test score distribution + reliability table | Pass |
| 44 | Chapter 9 opening and §9.2 | Pass — new population reconciliation paragraph (5,878 vs 5,281, 597 difference, GBP 402,890.43) sits between Table 27 and the segment discussion; no clipping, table intact |
| 56 | KPI registry (compact 16-row table) | Pass — 7 pt table fits the frame |
| 60 | Chapter 14 Conclusion | Pass |
| 62 | References | Pass — IEEE style, hanging indents, 23 entries |
| 65 | Appendix C supplementary figures | **Corrected** — Figure 27 caption rewritten to describe what the chart shows; product labels re-rendered with word-boundary ellipses |
| 66 | Appendix D production notes | Pass |

## 5. Corrections Made During Validation

1. **List of Figures page numbers** were printing as an en dash on a second line. Cause: the list
   builder looked up page markers without the `F:` / `T:` prefix and measured text at 8.5 pt while
   rendering at 8.7 pt. Both were fixed; the lists now fit one line per entry and the document
   shortened from 67 to 66 pages.
2. **Table spacing.** All tables now carry a 6 pt spacer so the following paragraph no longer starts
   against the table's bottom rule.
3. **Figure 27 caption** described an "IQR outlier share" chart, but the figure is a raw-versus-log1p
   box-plot comparison. The caption was rewritten to match the actual chart.
4. **Figure 26 labels** were cut mid-word at a fixed 28-character slice. The figure was re-rendered
   from the cached bundle with word-boundary truncation and an ellipsis.
5. **Appendix D.2** claimed six drawn diagrams; the assets contain five (architecture, RFM workflow,
   clustering workflow, churn workflow, team workflow). The count was corrected. Notably, 27 of the 28
   PNG files are used; `fig_histogram_bins.png` is a redundant duplicate of the histogram figure and is
   not referenced by the report or the Markdown twin.
6. **Signature fields removed** on request: the faculty signature and signing date on the certificate,
   the Signature column and signing date in the declaration, and the cross-reference to signature
   blocks in Section 2.4. Table 2 is now two columns and its List of Tables entry was regenerated.
   Pagination was unchanged at 66 pages; only front-matter and Section 2.4 text changed.
7. **Bullet glyphs** were being drawn with non-embedded Helvetica. The bullet and numbered-list styles
   now use the embedded DejaVu Sans subset, so every visible glyph in the document is embedded.
8. **Population reconciliation paragraph** added to §9.2 on request: the report now states that the
   historical population contains 5,281 customers versus 5,878 in the full-history population, that the
   difference of 597 customers arises because their first eligible purchase occurred after the
   10 September 2011, 12:50 observation cutoff, and that together they contribute GBP 402,890.43,
   representing 2.32% of full-history eligible revenue. No count, metric, figure or table changed;
   the document remains 66 pages and every table/figure/page reference is unchanged.
9. **Abstract wording corrected** on request: "most accounts purchase only once" became
   "a substantial minority of accounts purchase only once", and the single sentence that folded
   return behaviour into the numeric features was split so that nine numeric **clustering** features
   (recency, frequency, monetary value, quantity, basket composition, product breadth, purchase span)
   are distinguished from the descriptive features (return behaviour, tenure, lifecycle stage, country).
   No count, metric, figure or table changed; the document remains 66 pages.
10. **Faculty title applied** on request: the plain name was replaced with "Mrs/Ms Ramanjeet Kaur
    Dhaliwal" in all three places the mentor is named — the cover, the certificate faculty line and the
    acknowledgement. No other text, figure, table or page reference changed; the document remains
    66 pages.

## 6. Claims Deliberately Not Made

- No dashboard screenshots were captured, and no figure is described as one.
- No AI chatbot, LLM copilot, live scoring, forecasting, CLV prediction, proven ROI, production
  deployment, authentication or export capability is claimed.
- Repeated observations are not described as independent cohorts; the single temporal split, high
  recall's non-universality, the threshold methodology, and the descriptive-not-causal nature of the
  strategies are stated in the body text.
- The full-history segmentation is not presented as a leakage-free historical prediction.
- The 597 customers absent from the historical population are described only as having a first eligible
  purchase after the cutoff; they are not described as having been acquired at that date, because the
  dataset records no acquisition date.

## 7. Repository Integrity

- No application source, test, dataset, dependency or lockfile was modified during report generation.
- No Git operation (stage, commit, push, branch change) was performed.
- Report tooling lives in `build/` outside the repository; all generated deliverables are new,
  untracked files under `reports/university_submission/`.

## 8. Known Minor Limitations

- Section 8.8's reliability table and Section 12.5's KPI registry use 7 pt type to fit wide tables;
  both remain legible in print but are at the small end of the scale.
- Chapter-end pages may run short before the next chapter's page break, which is intentional.