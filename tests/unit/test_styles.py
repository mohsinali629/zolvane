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
