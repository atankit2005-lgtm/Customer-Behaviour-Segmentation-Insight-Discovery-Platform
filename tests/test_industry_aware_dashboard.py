"""Stage 13.7 — Industry-aware dashboard tests.

Covers:
- Sidebar profile caption for Retail and Generic E-commerce profiles.
- Overview page profile caption for both profiles.
- Readiness screen no longer contains retail-specific sheet names.
- industry_profile_caption helper renders display_name and duplicate policy.
- Retail default behaviour is preserved (no regression).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from cbsi.app import state
from cbsi.app.pipeline import AnalysisBundle
from cbsi.app.views import shared
from cbsi.config import (
    DEFAULT_INDUSTRY_PROFILE,
    GENERIC_ECOMMERCE_PROFILE,
    ONLINE_RETAIL_II_PROFILE,
)

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "cbsi" / "app" / "main.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _dashboard(
    bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> AppTest:
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook for industry-aware dashboard tests")
    monkeypatch.setattr(state, "cached_analysis", lambda *args, **kwargs: deepcopy(bundle))
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    return app.run(timeout=30)


def _ecommerce_bundle(retail_bundle: AnalysisBundle) -> AnalysisBundle:
    """Return a copy of the retail bundle with the e-commerce profile injected."""
    ecommerce_config = replace(retail_bundle.config, profile=GENERIC_ECOMMERCE_PROFILE)
    return replace(retail_bundle, config=ecommerce_config)


# ---------------------------------------------------------------------------
# industry_profile_caption unit tests (no Streamlit runtime needed)
# ---------------------------------------------------------------------------


def test_industry_profile_caption_renders_retail_display_name(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captions: list[str] = []
    monkeypatch.setattr(shared.st, "caption", captions.append)

    shared.industry_profile_caption(analysis_bundle)

    assert len(captions) == 1
    assert ONLINE_RETAIL_II_PROFILE.display_name in captions[0]
    assert "collapse_exact" in captions[0]


def test_industry_profile_caption_renders_ecommerce_display_name(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captions: list[str] = []
    monkeypatch.setattr(shared.st, "caption", captions.append)
    bundle = _ecommerce_bundle(analysis_bundle)

    shared.industry_profile_caption(bundle)

    assert len(captions) == 1
    assert GENERIC_ECOMMERCE_PROFILE.display_name in captions[0]
    assert "preserve_all" in captions[0]


def test_industry_profile_caption_differs_between_profiles(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    retail_captions: list[str] = []
    ecommerce_captions: list[str] = []

    monkeypatch.setattr(shared.st, "caption", retail_captions.append)
    shared.industry_profile_caption(analysis_bundle)

    monkeypatch.setattr(shared.st, "caption", ecommerce_captions.append)
    shared.industry_profile_caption(_ecommerce_bundle(analysis_bundle))

    assert retail_captions[0] != ecommerce_captions[0]
    assert ONLINE_RETAIL_II_PROFILE.display_name in retail_captions[0]
    assert GENERIC_ECOMMERCE_PROFILE.display_name in ecommerce_captions[0]


# ---------------------------------------------------------------------------
# Sidebar profile caption — integration tests
# ---------------------------------------------------------------------------


def test_sidebar_shows_retail_profile_display_name(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    app = _dashboard(analysis_bundle, monkeypatch, tmp_path)

    captions = " ".join(caption.value for caption in app.caption)
    assert ONLINE_RETAIL_II_PROFILE.display_name in captions


def test_sidebar_shows_ecommerce_profile_display_name(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bundle = _ecommerce_bundle(analysis_bundle)
    app = _dashboard(bundle, monkeypatch, tmp_path)

    captions = " ".join(caption.value for caption in app.caption)
    assert GENERIC_ECOMMERCE_PROFILE.display_name in captions


def test_sidebar_profile_caption_uses_display_name_not_id(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    app = _dashboard(analysis_bundle, monkeypatch, tmp_path)

    captions = " ".join(caption.value for caption in app.caption)
    # display_name is shown, not the raw id
    assert "Online Retail II (UCI)" in captions
    # raw profile id should not appear as a standalone caption value
    assert "retail.online_retail_ii" not in captions


# ---------------------------------------------------------------------------
# Overview page profile caption — integration tests
# ---------------------------------------------------------------------------


def test_overview_page_shows_retail_profile_caption(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    app = _dashboard(analysis_bundle, monkeypatch, tmp_path)
    # Overview is the default landing page
    assert not app.exception
    captions = " ".join(caption.value for caption in app.caption)
    assert ONLINE_RETAIL_II_PROFILE.display_name in captions
    assert "collapse_exact" in captions


def test_overview_page_shows_ecommerce_profile_caption(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bundle = _ecommerce_bundle(analysis_bundle)
    app = _dashboard(bundle, monkeypatch, tmp_path)

    assert not app.exception
    captions = " ".join(caption.value for caption in app.caption)
    assert GENERIC_ECOMMERCE_PROFILE.display_name in captions
    assert "preserve_all" in captions


def test_overview_page_profile_caption_changes_with_profile(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    retail_app = _dashboard(analysis_bundle, monkeypatch, tmp_path)
    retail_captions = " ".join(caption.value for caption in retail_app.caption)

    ecommerce_app = _dashboard(_ecommerce_bundle(analysis_bundle), monkeypatch, tmp_path)
    ecommerce_captions = " ".join(caption.value for caption in ecommerce_app.caption)

    assert ONLINE_RETAIL_II_PROFILE.display_name in retail_captions
    assert GENERIC_ECOMMERCE_PROFILE.display_name in ecommerce_captions
    assert GENERIC_ECOMMERCE_PROFILE.display_name not in retail_captions
    assert ONLINE_RETAIL_II_PROFILE.display_name not in ecommerce_captions


# ---------------------------------------------------------------------------
# Readiness screen — no retail-specific sheet names
# ---------------------------------------------------------------------------


def _readiness_text(app: AppTest) -> str:
    """Collect all visible text from the readiness screen.

    st.write() renders as markdown in the AppTest API, so we collect
    app.title, app.info, app.caption and app.markdown.
    """
    return " ".join(
        element.value
        for collection in (app.title, app.info, app.caption, app.markdown)
        for element in collection
    )


def test_readiness_screen_does_not_mention_retail_sheet_names() -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)

    assert not app.exception
    all_text = _readiness_text(app)
    assert "Year 2009-2010" not in all_text
    assert "Year 2010-2011" not in all_text


def test_readiness_screen_mentions_import_preview_for_other_sources() -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)

    assert not app.exception
    all_text = _readiness_text(app)
    assert "Import" in all_text or "import" in all_text


def test_readiness_screen_still_mentions_online_retail_ii_as_default() -> None:
    """The sidebar default path is still the Online Retail II workbook; the readiness
    screen should acknowledge this so retail users know the default still works."""
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)

    assert not app.exception
    all_text = _readiness_text(app)
    assert "Online Retail II" in all_text


# ---------------------------------------------------------------------------
# Retail default behaviour preserved (regression)
# ---------------------------------------------------------------------------


def test_retail_default_profile_is_online_retail_ii() -> None:
    assert DEFAULT_INDUSTRY_PROFILE is ONLINE_RETAIL_II_PROFILE


def test_retail_bundle_config_uses_default_profile(analysis_bundle: AnalysisBundle) -> None:
    assert analysis_bundle.config.profile is DEFAULT_INDUSTRY_PROFILE


def test_all_pages_render_without_exception_for_retail_profile(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    app = _dashboard(analysis_bundle, monkeypatch, tmp_path)
    for page in app.radio(key="page").options:
        app.radio(key="page").set_value(page).run(timeout=30)
        assert not app.exception, f"Exception on page {page!r}: {app.exception}"


def test_all_pages_render_without_exception_for_ecommerce_profile(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bundle = _ecommerce_bundle(analysis_bundle)
    app = _dashboard(bundle, monkeypatch, tmp_path)
    for page in app.radio(key="page").options:
        app.radio(key="page").set_value(page).run(timeout=30)
        assert not app.exception, f"Exception on page {page!r}: {app.exception}"


def test_ecommerce_profile_duplicate_policy_is_preserve_all(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bundle = _ecommerce_bundle(analysis_bundle)
    app = _dashboard(bundle, monkeypatch, tmp_path)

    assert not app.exception
    captions = " ".join(caption.value for caption in app.caption)
    assert "preserve_all" in captions


def test_retail_profile_duplicate_policy_is_collapse_exact(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    app = _dashboard(analysis_bundle, monkeypatch, tmp_path)

    assert not app.exception
    captions = " ".join(caption.value for caption in app.caption)
    assert "collapse_exact" in captions
