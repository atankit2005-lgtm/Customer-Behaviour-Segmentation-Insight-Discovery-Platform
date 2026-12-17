# Stage 13.7 — Industry-Aware Dashboard: Execution Report

Status: **Complete.** All 18 new tests pass; full suite 683/683 passed; ruff clean.

Baseline: branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`. Stage 13.1
and 13.6 work was already in the working tree.

---

## 1. Objective and scope

Make the Streamlit dashboard surface the active industry profile identity so users can
see which profile produced the displayed results. Preserve all existing retail behaviour
and default profile. No analytics calculations, KPIs, or feature labels were changed.

---

## 2. Files modified

| File | Change |
|---|---|
| `src/cbsi/app/main.py` | `_sidebar_status()`: added profile display name caption. `_readiness()`: removed retail-specific sheet names; made generic while retaining Online Retail II as the named default. |
| `src/cbsi/app/views/shared.py` | Added `industry_profile_caption(bundle)` helper. |
| `src/cbsi/app/views/overview.py` | Imported and called `industry_profile_caption` in `render()`. |

### Created

| File | Purpose |
|---|---|
| `tests/test_industry_aware_dashboard.py` | 18 focused tests for both industry profiles. |

---

## 3. Implementation details

### 3.1 Sidebar profile caption (`main.py`)

`_sidebar_status()` now emits:

```python
st.caption(f"Industry profile: {bundle.config.profile.display_name}")
```

immediately after the source-verified/session caption, before the model captions.
Retail users see "Online Retail II (UCI)"; e-commerce users see "E-commerce (generic)".

### 3.2 Readiness screen (`main.py`)

`_readiness()` previously contained:

```
1. Enter an existing Online Retail II .xlsx workbook path.
2. Include both sheets: Year 2009-2010 and Year 2010-2011.
3. Run analysis, then explore the workspace using the sidebar.
```

Replaced with:

```
1. Enter an existing transaction .xlsx workbook path,
   or use Import & preview for CSV/XLSX files.
2. Run analysis, then explore the workspace using the sidebar.
```

Caption updated to: "The sidebar defaults to the Online Retail II workbook. For other
sources, use Import & preview to map columns and select a profile."

The sheet names `Year 2009-2010` and `Year 2010-2011` are removed from the readiness
screen. The Online Retail II workbook is still named as the default so retail users
know the default path still works.

### 3.3 `industry_profile_caption` helper (`shared.py`)

```python
def industry_profile_caption(bundle: AnalysisBundle) -> None:
    """Render a one-line caption identifying the active industry profile."""
    profile = bundle.config.profile
    st.caption(
        f"Industry profile: {profile.display_name} · "
        f"duplicate policy: {profile.duplicate_policy.policy}"
    )
```

Renders on the Executive Overview page immediately after `full_history_caption`.

### 3.4 Overview page (`overview.py`)

`industry_profile_caption(bundle)` is called in `render()` after `full_history_caption`.
The Executive Overview is the natural landing page, so the profile is visible
immediately after analysis completes.

---

## 4. What was deliberately not changed

- No analytics calculations, KPI formulas, or feature labels were changed.
- No other pages (Segmentation, Churn, Insights, Explorer, EDA) were modified — the
  overview is the natural landing page and the sidebar is always visible.
- The import page already showed `profile.id/profile.version` in a caption (unchanged).
- The default profile remains `ONLINE_RETAIL_II_PROFILE`; retail behaviour is unchanged.

---

## 5. Test coverage

| Category | Tests |
|---|---|
| `industry_profile_caption` unit tests | Retail display name; e-commerce display name; differs between profiles |
| Sidebar integration | Shows retail display name; shows e-commerce display name; uses display name not raw id |
| Overview page integration | Shows retail profile caption with `collapse_exact`; shows e-commerce caption with `preserve_all`; caption changes with profile |
| Readiness screen | No retail sheet names; mentions Import & preview; still mentions Online Retail II as default |
| Regression | Default profile is `ONLINE_RETAIL_II_PROFILE`; retail bundle uses default; all pages render without exception for both profiles; duplicate policy labels correct |

---

## 6. Tests executed and actual results

| Command | Result |
|---|---|
| `pytest tests/test_industry_aware_dashboard.py -q` | **18 passed** |
| `pytest -q --ignore=tests/test_real_workbook.py` | **683 passed** |
| `ruff check .` | **All checks passed** |

---

## 7. Known limitations

- Only the sidebar and overview page surface the profile. Other pages do not repeat it —
  this is intentional; the overview is the natural landing page.
- No analytics, KPI calculations, feature labels, or insight engine logic were changed.
- Stages 13.2–13.5 remain deferred.
