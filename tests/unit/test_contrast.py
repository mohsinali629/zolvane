"""WCAG contrast check for the design tokens (Phase 6 accessibility).

This is a *computed* check, not a claim: it parses the token values out
of ``frontend/src/index.css``, computes the WCAG 2.x contrast ratio for
every foreground/background token pair the components actually use for
text, and asserts each pair meets the AA threshold for normal text
(>= 4.5:1) in BOTH themes.

The pairs mirror the component CSS: body/muted text on the page and
surface backgrounds, button labels on their button backgrounds (normal
and hover), badge text on the soft badge backgrounds, field-error
text on the backgrounds it renders over, and the metric-delta
direction colours (success/danger) on the surfaces a metric renders
over. The measured ratios are recorded in docs/PERFORMANCE.md's
companion table in docs/DECISIONS/0009 and in PROJECT_STATUS.md.
"""

import re
from pathlib import Path

CSS_PATH = Path(__file__).resolve().parents[2] / "frontend" / "src" / "index.css"

AA_NORMAL_TEXT = 4.5
AA_NON_TEXT = 3.0  # WCAG 1.4.11: essential boundaries / focus indicators

# (description, foreground token, background token) — the token pairs
# used for text by the components in index.css.
TEXT_PAIRS: list[tuple[str, str, str]] = [
    ("body text on page background", "--zv-color-text", "--zv-color-bg"),
    ("body text on surface", "--zv-color-text", "--zv-color-surface"),
    ("body text on raised surface", "--zv-color-text", "--zv-color-surface-raised"),
    ("muted text on page background", "--zv-color-text-muted", "--zv-color-bg"),
    ("muted text on surface", "--zv-color-text-muted", "--zv-color-surface"),
    ("muted text on raised surface", "--zv-color-text-muted", "--zv-color-surface-raised"),
    ("primary button label", "--zv-color-on-accent", "--zv-color-accent"),
    ("primary button label (hover)", "--zv-color-on-accent", "--zv-color-accent-hover"),
    ("danger button label", "--zv-color-on-accent", "--zv-color-danger"),
    ("danger button label (hover)", "--zv-color-on-accent", "--zv-color-danger-hover"),
    ("secondary button label", "--zv-color-text", "--zv-color-surface-raised"),
    ("secondary button label (hover)", "--zv-color-text", "--zv-color-surface-hover"),
    ("badge info text", "--zv-color-accent", "--zv-color-accent-soft"),
    ("badge success text", "--zv-color-success", "--zv-color-success-soft"),
    ("badge warning text", "--zv-color-warning", "--zv-color-warning-soft"),
    ("badge danger text", "--zv-color-danger", "--zv-color-danger-soft"),
    ("badge neutral text", "--zv-color-text-muted", "--zv-color-surface"),
    ("warning text on page background", "--zv-color-warning", "--zv-color-bg"),
    ("field error on page background", "--zv-color-danger", "--zv-color-bg"),
    ("field error on raised surface", "--zv-color-danger", "--zv-color-surface-raised"),
    ("toast text", "--zv-color-text", "--zv-color-surface-raised"),
    ("metric delta up on raised surface", "--zv-color-success", "--zv-color-surface-raised"),
    ("metric delta up on surface", "--zv-color-success", "--zv-color-surface"),
    ("metric delta down on raised surface", "--zv-color-danger", "--zv-color-surface-raised"),
    ("metric delta down on surface", "--zv-color-danger", "--zv-color-surface"),
    # M1c: alert/empty-state/summary text on the soft backgrounds.
    ("alert info text", "--zv-color-text", "--zv-color-accent-soft"),
    ("alert success text", "--zv-color-text", "--zv-color-success-soft"),
    ("alert warning text", "--zv-color-text", "--zv-color-warning-soft"),
    ("alert error text", "--zv-color-text", "--zv-color-danger-soft"),
    ("error summary link", "--zv-color-danger", "--zv-color-danger-soft"),
    ("empty state description", "--zv-color-text-muted", "--zv-color-surface"),
    ("selected button label", "--zv-color-text", "--zv-color-accent-soft"),
]

# (description, foreground token, background token) — non-text pairs
# whose boundary/indicator must be identifiable (WCAG 1.4.11, M1c).
# Decorative borders (--zv-color-border on cards/tables) are
# deliberately absent: that content is identifiable without them.
NON_TEXT_PAIRS: list[tuple[str, str, str]] = [
    ("focus ring on page background", "--zv-color-focus-ring", "--zv-color-bg"),
    ("focus ring on surface", "--zv-color-focus-ring", "--zv-color-surface"),
    ("focus ring on raised surface", "--zv-color-focus-ring", "--zv-color-surface-raised"),
    ("control border on page background", "--zv-color-border-strong", "--zv-color-bg"),
    ("control border on surface", "--zv-color-border-strong", "--zv-color-surface"),
    ("control border on raised", "--zv-color-border-strong", "--zv-color-surface-raised"),
    ("control border on hover", "--zv-color-border-strong", "--zv-color-surface-hover"),
    ("primary button fill on page", "--zv-color-accent", "--zv-color-bg"),
    ("danger button fill on page", "--zv-color-danger", "--zv-color-bg"),
    ("selected button edge", "--zv-color-accent", "--zv-color-surface-raised"),
    ("dirty dot on page background", "--zv-color-warning", "--zv-color-bg"),
]


def _block(css: str, pattern: str) -> str:
    match = re.search(pattern, css, re.S)
    assert match, f"token block not found: {pattern}"
    return match.group(1)


def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--zv-[a-z0-9-]+)\s*:\s*([^;]+);", block))


def _theme_tokens(css: str) -> dict[str, dict[str, str]]:
    light = _tokens(_block(css, r':root,\s*\[data-theme="light"\]\s*\{(.*?)\n\}'))
    dark_overrides = _tokens(_block(css, r'\[data-theme="dark"\]\s*\{(.*?)\n\}'))
    # The dark block overrides colour/shadow tokens; everything else is
    # inherited from the :root/light block (same cascade as the CSS).
    return {"light": light, "dark": {**light, **dark_overrides}}


def _parse_colour(value: str) -> tuple[float, float, float, float]:
    """Parse a token colour (#rrggbb or rgb(r g b / a)) to sRGB + alpha."""
    value = value.strip()
    hex_match = re.fullmatch(r"#([0-9a-fA-F]{6})", value)
    if hex_match:
        digits = hex_match.group(1)
        return (
            int(digits[0:2], 16) / 255,
            int(digits[2:4], 16) / 255,
            int(digits[4:6], 16) / 255,
            1.0,
        )
    rgb_match = re.fullmatch(r"rgb\((\d+) (\d+) (\d+) / ([\d.]+)\)", value)
    if rgb_match:
        return (
            int(rgb_match.group(1)) / 255,
            int(rgb_match.group(2)) / 255,
            int(rgb_match.group(3)) / 255,
            float(rgb_match.group(4)),
        )
    raise AssertionError(f"unrecognised colour value in tokens: {value!r}")


def _luminance(red: float, green: float, blue: float) -> float:
    def linearise(channel: float) -> float:
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    return 0.2126 * linearise(red) + 0.7152 * linearise(green) + 0.0722 * linearise(blue)


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast ratio of a (possibly translucent) fg over an opaque bg."""
    f_r, f_g, f_b, f_a = _parse_colour(foreground)
    b_r, b_g, b_b, _ = _parse_colour(background)
    composited = (
        f_a * f_r + (1 - f_a) * b_r,
        f_a * f_g + (1 - f_a) * b_g,
        f_a * f_b + (1 - f_a) * b_b,
    )
    fg_lum = _luminance(*composited)
    bg_lum = _luminance(b_r, b_g, b_b)
    lighter, darker = max(fg_lum, bg_lum), min(fg_lum, bg_lum)
    return (lighter + 0.05) / (darker + 0.05)


def test_text_token_pairs_meet_wcag_aa_in_both_themes() -> None:
    themes = _theme_tokens(CSS_PATH.read_text(encoding="utf-8"))
    failures: list[str] = []
    for theme_name, tokens in themes.items():
        for description, fg_token, bg_token in TEXT_PAIRS:
            ratio = contrast_ratio(tokens[fg_token], tokens[bg_token])
            if ratio < AA_NORMAL_TEXT:
                failures.append(
                    f"{theme_name}: {description} ({fg_token} on {bg_token}) "
                    f"= {ratio:.2f}:1 < {AA_NORMAL_TEXT}:1"
                )
    assert not failures, "WCAG AA contrast failures:\n" + "\n".join(failures)


def test_non_text_token_pairs_meet_wcag_aa_in_both_themes() -> None:
    themes = _theme_tokens(CSS_PATH.read_text(encoding="utf-8"))
    failures: list[str] = []
    for theme_name, tokens in themes.items():
        for description, fg_token, bg_token in NON_TEXT_PAIRS:
            ratio = contrast_ratio(tokens[fg_token], tokens[bg_token])
            if ratio < AA_NON_TEXT:
                failures.append(
                    f"{theme_name}: {description} ({fg_token} on {bg_token}) "
                    f"= {ratio:.2f}:1 < {AA_NON_TEXT}:1"
                )
    assert not failures, "WCAG non-text contrast failures:\n" + "\n".join(failures)
