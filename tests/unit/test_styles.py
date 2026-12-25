"""Styling tests: the design-token contract of frontend/src/index.css.

* Every colour/shadow token exists in BOTH the light and dark themes
  (a component styled from tokens can never lose its colours on a flip).
* Every ``var(--zv-*)`` referenced anywhere is actually defined.
* No raw colour values (hex / rgb()) appear outside the token blocks —
  components must be styled from tokens only.
"""

import re
from pathlib import Path

CSS_PATH = Path(__file__).resolve().parents[2] / "frontend" / "src" / "index.css"


def _block(css: str, pattern: str) -> str:
    match = re.search(pattern, css, re.S)
    assert match, f"token block not found: {pattern}"
    return match.group(1)


def _tokens(block: str) -> set[str]:
    return set(re.findall(r"(--zv-[a-z0-9-]+)\s*:", block))


def _themed_tokens(block: str) -> set[str]:
    return {t for t in _tokens(block) if "--zv-color-" in t or "--zv-shadow-" in t}


def test_both_themes_define_the_same_colour_and_shadow_tokens() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    light = _block(css, r':root,\s*\[data-theme="light"\]\s*\{(.*?)\n\}')
    dark = _block(css, r'\[data-theme="dark"\]\s*\{(.*?)\n\}')
    assert _themed_tokens(light) == _themed_tokens(dark)
    assert len(_themed_tokens(dark)) >= 20  # a real token set, not a stub


def test_every_referenced_token_is_defined() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    defined = _tokens(css)
    used = set(re.findall(r"var\((--zv-[a-z0-9-]+)\)", css))
    assert used <= defined, f"tokens used but never defined: {sorted(used - defined)}"
    assert len(used) >= 20


def test_no_raw_colours_outside_token_blocks() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    without_blocks = re.sub(r':root,\s*\[data-theme="light"\]\s*\{.*?\n\}', "", css, flags=re.S)
    without_blocks = re.sub(r'\[data-theme="dark"\]\s*\{.*?\n\}', "", without_blocks, flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", without_blocks), (
        "hex colour outside the token definitions — style from tokens instead"
    )
    assert "rgb(" not in without_blocks, "rgb() colour outside the token definitions"
    assert "hsl(" not in without_blocks, "hsl() colour outside the token definitions"


# --- Small-screen overflow guards -------------------------------------
# Page-wide horizontal overflow at 320/390px (reviewer finding B03).
# jsdom cannot prove layout, so these pin the guard rules whose
# absence caused the overflow; the layout proof is a real-browser
# retest at 320/390px and 200% text.


def _rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\n\}", css, re.S)
    assert match, f"rule not found: {selector}"
    return match.group(1)


def test_border_box_everywhere() -> None:
    # Without this, width: 100% controls overflow by padding+border.
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "box-sizing: border-box" in _rule(css, "*,\n*::before,\n*::after")


def test_long_words_wrap_instead_of_overflowing() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "overflow-wrap: break-word" in _rule(css, "body")
    # Tables opt out: wide data scrolls inside .zv-table-wrap.
    assert "overflow-wrap: normal" in _rule(css, ".zv-table")


def test_table_wrap_can_shrink_inside_flex_and_grid() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    wrap = _rule(css, ".zv-table-wrap")
    assert "overflow-x: auto" in wrap
    assert "min-width: 0" in wrap
    assert "max-width: 100%" in wrap


def test_row_and_grid_children_can_shrink() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "min-width: 0" in _rule(css, ".zv-row > *,\n.zv-grid > *")


def test_tab_headers_and_dataframe_footer_wrap() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "flex-wrap: wrap" in _rule(css, ".zv-tab-headers")
    assert "flex-wrap: wrap" in _rule(css, ".zv-dataframe-footer")


def test_small_screen_layout_stretches() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    media = css[css.index("@media (max-width: 640px)") :]
    assert "align-items: stretch" in _rule(media, "  .zv-layout")


# --- Motion & geometry tokens (M1c) -------------------------------------
# The design brief's motion scale (90/150/200 ms) lives in tokens, and
# every component that transitions/animates must be silenced under
# prefers-reduced-motion. jsdom cannot run media queries, so these pin
# the CSS contract; the visual proof is a real-browser check.


def test_motion_tokens_match_design_brief() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    light = _block(css, r':root,\s*\[data-theme="light"\]\s*\{(.*?)\n\}')
    assert "--zv-motion-fast: 90ms" in light
    assert "--zv-motion-medium: 150ms" in light
    assert "--zv-motion-slow: 200ms" in light
    assert "--zv-control-height: 2.5rem" in light


def test_no_hardcoded_transition_or_animation_durations() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    without_blocks = re.sub(r':root,\s*\[data-theme="light"\]\s*\{.*?\n\}', "", css, flags=re.S)
    without_blocks = re.sub(r'\[data-theme="dark"\]\s*\{.*?\n\}', "", without_blocks, flags=re.S)
    # Every transition/animation declaration (multi-line ones joined)
    # must take its duration from a motion token — the spinner's
    # continuous rotation is the one deliberate exception.
    for declaration in re.findall(r"(?:transition|animation):[^;]+;", without_blocks):
        assert (
            "var(--zv-motion-" in declaration or "none" in declaration or "zv-spin" in declaration
        ), f"hardcoded motion duration outside tokens: {declaration.strip()}"


def test_reduced_motion_silences_every_motion_consumer() -> None:
    css = CSS_PATH.read_text(encoding="utf-8")
    media = css[css.index("@media (prefers-reduced-motion: reduce)") :]
    for selector in (
        ".zv-spinner",
        ".zv-toast",
        ".zv-modal",
        ".zv-progress-bar",
        ".zv-button",
        ".zv-input",
        ".zv-textarea",
        ".zv-select",
        ".zv-tab-header",
        ".zv-theme-toggle",
    ):
        assert selector in media, f"{selector} not silenced under reduced motion"
    assert "animation: none" in media
    assert "transition: none" in media
