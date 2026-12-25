"""The Zolvane application model: :class:`App`, :class:`Page`, UI trees.

Execution model (Phase 2, deliberately simple — unchanged in Phase 3):

* A page builder function runs once when a session is created, producing a
  JSON-serialisable UI tree plus a per-session registry of event handlers.
* When the browser sends an event, the server runs the registered handler
  (which mutates ``page.state``), then **re-runs the page builder** for that
  session and sends the new tree to that client only. Handlers are looked
  up in the registry built by the most recent render, so a handler closure
  always sees the values the builder computed on that render.
* The builder always produces a whole tree. On the wire, protocol-1
  sessions receive that whole tree (the frozen v1 behaviour); protocol-2
  sessions may receive a smaller patch instead (Phase 4, ADR 0007) —
  patching is a transport optimisation, not a different execution model.

Element identity (Phase 3):

* By default, element ids are index-based (``el-0``, ``el-1``, ...) in
  builder call order — stable across re-renders of the same builder path,
  but conditional elements can shift them (ADR 0005, constraint (c)).
* Any interactive element accepts ``key="..."``: its id is then derived
  from the key (``key-<key>``) instead of its call-order position, so
  conditional elements elsewhere in the builder can never shift its
  identity, its stored input value, or its handler binding.

Containers (Phase 3): ``row`` / ``column`` / ``card`` / ``grid`` / ``modal``
are context managers. Nodes created inside the ``with`` block become the
container's ``children``; nesting attaches to the innermost open container.
The renderer walks the tree recursively.

Phase 4 additions: ``form`` / ``submit_button`` with per-field
``validate=`` validators (see :mod:`zolvane.validators`), ``file_upload``,
``stream_output`` (fed by generator handlers via ``stream_into=``),
``tab_group`` / ``tab``, ``sidebar``, ``dataframe`` (sortable, paginated)
and ``chart`` (built-in bar/line SVG charts). These are additive: the
frozen v1 execution model above is unchanged, and protocol-1 sessions
still receive full-tree replies.

Styling hooks (Phase 3): every element accepts ``classes`` (extra CSS class
names appended to the built-in ones) and ``style`` (a dict of CSS
properties using **kebab-case** property names, e.g.
``{"margin-top": "1rem"}``). Both are optional — the default theme is
designed to look good with neither.
"""

from __future__ import annotations

import inspect
import math
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

from zolvane.session import (
    DEFAULT_IDLE_TIMEOUT_SECONDS,
    DEFAULT_MAX_LIFETIME_SECONDS,
    DEFAULT_ROTATION_INTERVAL_SECONDS,
    EventHandler,
    Session,
    UploadedFile,
    _validate_seconds,
)
from zolvane.validators import Validator

# A page builder receives a fresh Page for each render.
PageBuilder = Callable[["Page"], None]


@dataclass(frozen=True)
class AuthRequest:
    """The request view handed to an ``App(auth=...)`` hook (M3a).

    Deliberately a small framework-owned value, not the Starlette
    request: the hook contract stays stable if the transport layer
    changes, and the hook cannot mutate routing/session state through
    it. ``headers`` keys are lower-cased (use :meth:`header` for a
    case-insensitive lookup); ``cookies`` is the parsed ``Cookie``
    header. Header and cookie values are credentials — a hook must
    never log them, and the framework never does.
    """

    method: str
    path: str
    headers: Mapping[str, str] = field(default_factory=dict)
    cookies: Mapping[str, str] = field(default_factory=dict)
    client_host: str | None = None

    def header(self, name: str) -> str | None:
        """One header value by case-insensitive name, or ``None``."""
        return self.headers.get(name.lower())

    def cookie(self, name: str) -> str | None:
        """One cookie value by name, or ``None``."""
        return self.cookies.get(name)


# An auth hook (M3a): given the request, return the principal
# identity (a non-empty string, e.g. a user id) the credentials
# belong to, or None/False to reject. May be a plain or coroutine
# function. Anything else returned fails closed (see server).
AuthHook = Callable[[AuthRequest], "str | None | bool | Awaitable[str | None | bool]"]

# -- typed design tokens (M4, ADR 0017) --------------------------------------
#
# One-change branding: ``App(design=ui.Design(accent="#0f766e"))``
# re-skins every component through the existing ``--zv-*`` CSS
# variables. The accent family (hover / soft / on-accent / focus
# ring) is derived deterministically in Python for both themes and
# contrast-checked at construction, so a brand colour that would
# make button labels or badges unreadable fails loudly at startup
# with the measured ratios instead of shipping an inaccessible app.

_HEX_COLOUR = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_RADIUS_SCALES = {
    "sharp": {"--zv-radius-sm": "2px", "--zv-radius-md": "4px", "--zv-radius-lg": "6px"},
    "rounded": {"--zv-radius-sm": "8px", "--zv-radius-md": "12px", "--zv-radius-lg": "16px"},
    "pill": {"--zv-radius-sm": "999px", "--zv-radius-md": "999px", "--zv-radius-lg": "24px"},
}
_DENSITY_HEIGHTS = {"compact": "2.25rem", "comfortable": "2.5rem", "touch": "2.75rem"}
# The token values the derivation is checked against (index.css).
_LIGHT_BG = (255, 255, 255)
_DARK_BG = (16, 18, 22)  # #101216
_WHITE = (255, 255, 255)

Rgb = tuple[int, int, int]


def _parse_hex_colour(value: str, field_name: str) -> Rgb:
    if not isinstance(value, str) or not _HEX_COLOUR.fullmatch(value):
        raise ValueError(
            f"Design.{field_name} must be a hex colour like '#5b5bd6' or '#56d': {value!r}"
        )
    digits = value[1:]
    if len(digits) == 3:
        digits = "".join(char * 2 for char in digits)
    return (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))


def _hex(rgb: Rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _mix(rgb: Rgb, other: Rgb, fraction: float) -> Rgb:
    """``fraction`` of ``rgb`` blended into ``other``."""
    return tuple(
        round(channel * fraction + other_channel * (1 - fraction))
        for channel, other_channel in zip(rgb, other, strict=True)
    )  # type: ignore[return-value]


def _luminance(rgb: Rgb) -> float:
    def linear(channel: int) -> float:
        srgb = channel / 255
        return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in rgb)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: Rgb, second: Rgb) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _accent_tokens(accent: Rgb, *, dark: bool) -> dict[str, str]:
    """Derive one theme's accent token family from a brand colour."""
    if dark:
        hover = _mix(_WHITE, accent, 0.14)
        soft = _mix(accent, _DARK_BG, 0.18)
        on_accent = _DARK_BG
    else:
        hover = _mix((0, 0, 0), accent, 0.12)
        soft = _mix(accent, _WHITE, 0.12)
        on_accent = _WHITE
    return {
        "--zv-color-accent": _hex(accent),
        "--zv-color-accent-hover": _hex(hover),
        "--zv-color-accent-soft": _hex(soft),
        "--zv-color-on-accent": _hex(on_accent),
        "--zv-color-focus-ring": _hex(accent),
    }


def _check_accent(accent: Rgb, field_name: str, *, dark: bool) -> None:
    """WCAG checks for a derived accent family; ValueError with ratios."""
    tokens = _accent_tokens(accent, dark=dark)
    background = _DARK_BG if dark else _LIGHT_BG
    checks = [
        (
            "button label on accent",
            _parse_hex_colour(tokens["--zv-color-on-accent"], field_name),
            accent,
            4.5,
        ),
        (
            "badge text on accent-soft",
            accent,
            _parse_hex_colour(tokens["--zv-color-accent-soft"], field_name),
            4.5,
        ),
        ("focus ring on background", accent, background, 3.0),
    ]
    failures = [
        f"{name} is {ratio:.2f}:1 (needs {minimum}:1)"
        for name, foreground, backdrop, minimum in checks
        if (ratio := _contrast(foreground, backdrop)) < minimum
    ]
    if failures:
        theme = "dark" if dark else "light"
        hint = "pass a lighter accent_dark" if dark else "choose a darker accent"
        raise ValueError(
            f"Design.{field_name} {_hex(accent)} fails WCAG contrast in the "
            f"{theme} theme: " + "; ".join(failures) + f" — {hint}."
        )


@dataclass(frozen=True)
class Design:
    """Typed design tokens for one-change branding (M4, ADR 0017).

    Pass to ``App(design=...)``; every field is optional and unset
    fields keep the framework defaults, so ``Design()`` changes
    nothing. No custom CSS is involved: the values map onto the
    existing ``--zv-*`` CSS variables for both themes.

    * ``accent`` — brand colour as hex (``"#0f766e"``). Hover, soft,
      on-accent and focus-ring tokens are derived from it for the
      light theme, and a lightened variant is derived for the dark
      theme. The derived families are contrast-checked (button
      label and badge text ≥ 4.5:1, focus ring ≥ 3:1); a colour
      that fails raises ``ValueError`` at construction with the
      measured ratios.
    * ``accent_dark`` — explicit dark-theme accent, when the derived
      lightening is not the brand colour you want. Checked the
      same way.
    * ``radius`` — ``"sharp"`` | ``"rounded"`` | ``"pill"`` corner
      scale (default is the built-in 4/8/12 px).
    * ``density`` — ``"compact"`` (36 px controls) |
      ``"comfortable"`` (40 px, the default) | ``"touch"``
      (44 px, the WCAG target-size option).
    """

    accent: str | None = None
    accent_dark: str | None = None
    radius: str | None = None
    density: str | None = None

    def __post_init__(self) -> None:
        if self.radius is not None and self.radius not in _RADIUS_SCALES:
            raise ValueError(
                f"Design.radius must be one of {tuple(_RADIUS_SCALES)} or None: {self.radius!r}"
            )
        if self.density is not None and self.density not in _DENSITY_HEIGHTS:
            raise ValueError(
                f"Design.density must be one of {tuple(_DENSITY_HEIGHTS)} or None: {self.density!r}"
            )
        if self.accent is not None:
            _check_accent(_parse_hex_colour(self.accent, "accent"), "accent", dark=False)
        if self.accent_dark is not None:
            _check_accent(
                _parse_hex_colour(self.accent_dark, "accent_dark"), "accent_dark", dark=True
            )
        elif self.accent is not None:
            # The derived dark accent must exist; fail here, at
            # construction, rather than at first render.
            self._derived_dark_accent()

    def _derived_dark_accent(self) -> Rgb:
        """Lighten ``accent`` until it passes the dark checks."""
        assert self.accent is not None  # noqa: S101 - guarded by callers
        accent = _parse_hex_colour(self.accent, "accent")
        for step in range(0, 41):
            candidate = _mix(_WHITE, accent, step * 0.02)
            try:
                _check_accent(candidate, "accent", dark=True)
            except ValueError:
                continue
            return candidate
        raise ValueError(
            f"Design.accent {self.accent} cannot be lightened into a "
            "dark-theme accent that passes WCAG contrast — pass an "
            "explicit accent_dark."
        )

    def tokens(self) -> dict[str, dict[str, str]]:
        """CSS-variable overrides per theme (``{}`` when all default)."""
        light: dict[str, str] = {}
        dark: dict[str, str] = {}
        if self.accent is not None:
            light.update(_accent_tokens(_parse_hex_colour(self.accent, "accent"), dark=False))
            dark_accent = (
                _parse_hex_colour(self.accent_dark, "accent_dark")
                if self.accent_dark is not None
                else self._derived_dark_accent()
            )
            dark.update(_accent_tokens(dark_accent, dark=True))
        elif self.accent_dark is not None:
            dark.update(
                _accent_tokens(_parse_hex_colour(self.accent_dark, "accent_dark"), dark=True)
            )
        shared: dict[str, str] = {}
        if self.radius is not None:
            shared.update(_RADIUS_SCALES[self.radius])
        if self.density is not None:
            shared["--zv-control-height"] = _DENSITY_HEIGHTS[self.density]
        light.update(shared)
        dark.update(shared)
        return {theme: values for theme, values in (("light", light), ("dark", dark)) if values}


# A UI tree node: {"type": str, "id": str, "props": dict} — container nodes
# additionally carry "children": [node, ...]. The full tree is
# {"type": "page", "theme": str, "children": [node, ...]}.
Node = dict[str, Any]
Tree = dict[str, Any]

# Maximum number of toast effects queued per session at once; page.toast()
# calls beyond the cap are dropped until the queue drains (see Page.toast).
MAX_QUEUED_TOASTS = 20

# Same bound for page.announce() effects (M1c): screen-reader
# announcements queued beyond the cap are dropped until the queue drains.
MAX_QUEUED_ANNOUNCEMENTS = 20

_KEY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_BUTTON_VARIANTS = ("primary", "secondary", "danger")
_BADGE_VARIANTS = ("info", "success", "warning", "danger", "neutral")
_TOAST_VARIANTS = ("info", "success", "error")
_ALERT_VARIANTS = ("info", "success", "warning", "error")
_ANNOUNCE_POLITENESS = ("polite", "assertive")
_THEMES = ("system", "light", "dark")

# M4 components (ADR 0018): a radio option is a plain string (label
# and value in one, exactly like ``select``) or a mapping with
# ``value`` plus optional ``label`` / ``disabled``. A menu item is a
# ``(label, handler)`` tuple or a mapping with ``label`` /
# ``on_click`` plus optional ``disabled`` / ``danger``.
RadioOption = str | Mapping[str, Any]
MenuItem = tuple[str, EventHandler] | Mapping[str, Any]


def _normalize_radio_options(options: list[RadioOption]) -> list[dict[str, Any]]:
    """Validate radio options into ``{label, value, disabled?}`` dicts."""
    if not isinstance(options, list) or not options:
        raise ValueError("radio_group options must be a non-empty list")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for option in options:
        label: Any
        value: Any
        disabled: Any
        if isinstance(option, str):
            label = value = option
            disabled = False
        elif isinstance(option, Mapping):
            unknown = set(option) - {"label", "value", "disabled"}
            if unknown:
                raise ValueError(
                    f"radio_group option keys must be label/value/disabled: {sorted(unknown)}"
                )
            value = option.get("value")
            label = option.get("label", value)
            disabled = option.get("disabled", False)
            if not isinstance(value, str) or not value:
                raise TypeError("radio_group option 'value' must be a non-empty string")
            if not isinstance(label, str) or not label:
                raise TypeError("radio_group option 'label' must be a non-empty string")
            if not isinstance(disabled, bool):
                raise TypeError("radio_group option 'disabled' must be a bool")
        else:
            raise TypeError(
                "radio_group options must be strings or mappings with value/label/disabled"
            )
        if value in seen:
            raise ValueError(f"radio_group option values must be unique: {value!r} repeats")
        seen.add(value)
        entry: dict[str, Any] = {"label": label, "value": value}
        if disabled:
            entry["disabled"] = True
        normalized.append(entry)
    return normalized


def _normalize_menu_items(
    items: list[MenuItem],
) -> list[tuple[dict[str, Any], EventHandler | None]]:
    """Validate menu items into ``(props, handler-or-None)`` pairs.

    A disabled item keeps no handler: it renders in the tree (so the
    menu reads complete) but a crafted click on its id finds nothing
    to dispatch, exactly like a disabled button.
    """
    if not isinstance(items, list) or not items:
        raise ValueError("menu items must be a non-empty list")
    normalized: list[tuple[dict[str, Any], EventHandler | None]] = []
    for item in items:
        label: Any
        handler: Any
        danger: Any = False
        disabled: Any = False
        if isinstance(item, tuple):
            if len(item) != 2:
                raise ValueError("menu item tuples must be (label, handler)")
            label, handler = item
        elif isinstance(item, Mapping):
            unknown = set(item) - {"label", "on_click", "handler", "disabled", "danger"}
            if unknown:
                raise ValueError(
                    f"menu item keys must be label/on_click/disabled/danger: {sorted(unknown)}"
                )
            label = item.get("label")
            handler = item.get("on_click", item.get("handler"))
            disabled = item.get("disabled", False)
            danger = item.get("danger", False)
            if not isinstance(disabled, bool) or not isinstance(danger, bool):
                raise TypeError("menu item 'disabled'/'danger' must be bools")
        else:
            raise TypeError("menu items must be (label, handler) tuples or mappings")
        if not isinstance(label, str) or not label:
            raise TypeError("menu item 'label' must be a non-empty string")
        if not callable(handler):
            raise TypeError(f"menu item {label!r} handler must be callable")
        if inspect.isgeneratorfunction(handler) or inspect.isasyncgenfunction(handler):
            raise ValueError(
                "menu item handlers must be plain or coroutine functions; "
                "generator streaming is button-only (stream_into=...)"
            )
        props: dict[str, Any] = {"label": label}
        if disabled:
            props["disabled"] = True
        if danger:
            props["danger"] = True
        normalized.append((props, None if disabled else handler))
    return normalized


def _style_props(
    props: dict[str, Any],
    classes: str | None,
    style: dict[str, Any] | None,
) -> None:
    """Validate and merge the optional styling hooks into ``props``."""
    if classes is not None:
        if not isinstance(classes, str):
            raise TypeError("classes must be a string of CSS class names")
        if classes.strip():
            props["classes"] = classes
    if style is not None:
        if not isinstance(style, dict):
            raise TypeError("style must be a dict of CSS properties (kebab-case names)")
        cleaned: dict[str, str] = {}
        for name, value in style.items():
            if not isinstance(name, str) or not name:
                raise TypeError("style property names must be non-empty strings")
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise TypeError("style values must be strings or numbers")
            cleaned[name] = str(value)
        if cleaned:
            props["style"] = cleaned


class _Container:
    """Context manager backing the container elements (row/column/...).

    On entry it pushes the container node's ``children`` list onto the
    page's container stack, so elements built inside the ``with`` block
    attach to it; on exit it pops the stack. If the container is not
    rendered (a closed modal), children are built into a throwaway list —
    the builder code still runs, but nothing reaches the tree.
    """

    def __init__(self, page: Page, children: list[Node]) -> None:
        self._page = page
        self._children = children

    def __enter__(self) -> Page:
        self._page._stack.append(self._children)
        return self._page

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._page._stack.pop()


class _FormContainer(_Container):
    """A :class:`_Container` that also marks its subtree as one form.

    While the form is open, inputs built inside it register themselves
    as fields of the form (see :meth:`Page.form`), and a
    :meth:`Page.submit_button` inside it binds to the form.
    """

    def __init__(self, page: Page, children: list[Node], form_id: str) -> None:
        super().__init__(page, children)
        self._form_id = form_id

    def __enter__(self) -> Page:
        super().__enter__()
        self._page._form_stack.append(self._form_id)
        return self._page

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._page._form_stack.pop()
        super().__exit__(exc_type, exc, tb)
        if exc_type is None:
            self._page._insert_error_summary(self._form_id, self._children)


def _slug(text: str) -> str:
    """Key-safe slug: lowercase alphanumerics joined by single '-'."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class _KeyScope:
    """Context manager backing :meth:`Page.key_scope` (M4).

    While open, every explicit ``key=`` built inside is prefixed
    with the scope parts joined by ``--``; nested scopes compose.
    """

    def __init__(self, page: Page, prefix: str) -> None:
        self._page = page
        self._prefix = prefix

    def __enter__(self) -> Page:
        self._page._key_scopes.append(self._prefix)
        return self._page

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._page._key_scopes.pop()


class _TabGroupContainer(_Container):
    """A :class:`_Container` carrying the tab-group context.

    While the group is open, :meth:`Page.tab` calls draw their index
    and group id from the context pushed here.
    """

    def __init__(self, page: Page, children: list[Node], group_id: str) -> None:
        super().__init__(page, children)
        self._group_id = group_id

    def __enter__(self) -> Page:
        super().__enter__()
        self._page._tab_stack.append({"id": self._group_id, "next_index": 0})
        return self._page

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._page._tab_stack.pop()
        super().__exit__(exc_type, exc, tb)


class Page:
    """Builder object passed to page functions for one render of one session.

    A new ``Page`` is created for every render; app code must not store it
    or share it between sessions. ``page.state`` is the owning session's
    state dict — mutations persist across that session's events and are
    never visible to other sessions.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self.state: dict[str, Any] = session.state

        self._nodes: list[Node] = []
        self._stack: list[list[Node]] = [self._nodes]
        self._handlers: dict[str, dict[str, EventHandler]] = {}
        self._elements: dict[str, str] = {}
        self._input_specs: dict[str, dict[str, Any]] = {}
        self._keys: set[str] = set()
        self._next_index = 0
        # Phase 4 registries, rebuilt per render like the ones above.
        self._forms: dict[str, dict[str, Any]] = {}
        self._submit_forms: dict[str, str] = {}
        self._form_stack: list[str] = []
        self._stream_targets: dict[str, str] = {}
        self._tab_stack: list[dict[str, Any]] = []
        self._key_scopes: list[str] = []

    @property
    def principal(self) -> str | None:
        """The authenticated principal this session is bound to (M3a).

        The identity the ``App(auth=...)`` hook returned when the
        session was created — e.g. a user id — or ``None`` when the
        app has no auth hook. Builders and handlers read it to
        render per-user UI and to authorise actions; it is fixed for
        the session's life (every later request must present
        credentials for the same principal). It is an identity
        string only: not a user record, not a login session, and
        carrying no roles — mapping it to accounts/permissions is
        the app's job.
        """
        return self._session.principal

    # -- identity & node plumbing ---------------------------------------------

    def key_scope(self, *parts: str | int) -> _KeyScope:
        """Prefix every explicit ``key=`` inside the block (M4).

        The record-editor boilerplate this kills: hand-writing
        ``key=f"name-{record_id}"`` on every field so drafts stay
        per-record. Scope once instead::

            with page.key_scope(selected["id"]):
                with page.form(on_submit=save, key="edit"):
                    name = page.text_input("Project name", ...)
                    page.submit_button("Save")

        The form's key becomes ``<id>--edit``; fields and the submit
        button inside a keyed form need no ``key=`` at all — theirs
        derive from the form key plus a slug of their label
        (``<id>--edit--project-name``). Parts are slugified
        (lowercase, non-alphanumerics become ``-``), so record ids
        with spaces or punctuation are safe; a part that slugifies
        to nothing raises ``ValueError``. Scopes nest and compose.
        Elements without ``key=`` outside a keyed form keep their
        positional identity, and manual keys outside any scope are
        unchanged — existing apps render identical trees.

        Nest the ``with`` blocks as shown: do not combine them into
        ``with page.key_scope(...), page.form(...)`` — the form node
        is created when ``page.form(...)`` is *called*, before the
        scope is entered, so its key would escape the scope.
        """
        if not parts:
            raise ValueError("key_scope needs at least one part, e.g. page.key_scope(record_id)")
        slugs: list[str] = []
        for part in parts:
            if isinstance(part, bool) or not isinstance(part, (str, int)):
                raise ValueError(f"key_scope parts must be strings or ints: {part!r}")
            slug = _slug(str(part))
            if not slug:
                raise ValueError(f"key_scope part {part!r} contains no letters or digits to key by")
            slugs.append(slug)
        return _KeyScope(self, "--".join(slugs))

    def _scoped_key(self, key: str) -> str:
        return "--".join([*self._key_scopes, key]) if self._key_scopes else key

    def _element_id(self, key: str | None, *, scoped: bool = True) -> str:
        """Derive an element id: ``key-<key>`` when keyed, else positional."""
        if key is None:
            element_id = f"el-{self._next_index}"
            self._next_index += 1
            return element_id
        if not isinstance(key, str) or not _KEY_PATTERN.fullmatch(key):
            raise ValueError(
                f"key must be a non-empty string of letters, digits, '-' or '_': {key!r}"
            )
        effective = self._scoped_key(key) if scoped else key
        if effective in self._keys:
            raise ValueError(f"duplicate key {effective!r} in one render; keys must be unique")
        self._keys.add(effective)
        return f"key-{effective}"

    def _derived_form_key(self, label: str) -> str | None:
        """Key for an unkeyed field/submit inside a keyed form (M4).

        ``<form key>--<label slug>``; ``None`` when the enclosing
        form has no key (positional identity, as before). The form
        key stored at form creation already carries any key scope,
        so the derived key must not be scoped again.
        """
        if not self._form_stack:
            return None
        form_key = self._forms[self._form_stack[-1]].get("key")
        if form_key is None:
            return None
        slug = _slug(label)
        if not slug:
            raise ValueError(
                f"cannot derive a field key from label {label!r} inside keyed "
                "form; give the field an explicit key="
            )
        return f"{form_key}--{slug}"

    def _add_node(
        self,
        node_type: str,
        props: dict[str, Any],
        *,
        key: str | None = None,
        container: bool = False,
    ) -> Node:
        node: Node = {"type": node_type, "id": self._element_id(key), "props": props}
        if container:
            node["children"] = []
        self._stack[-1].append(node)
        return node

    def _add_interactive(
        self,
        node_type: str,
        props: dict[str, Any],
        handlers: dict[str, EventHandler],
        *,
        key: str | None = None,
    ) -> str:
        node = self._add_node(node_type, props, key=key)
        element_id = str(node["id"])
        self._elements[element_id] = node_type
        self._handlers[element_id] = handlers
        return element_id

    def _add_input(
        self,
        node_type: str,
        label: str,
        default: Any,
        on_change: EventHandler | None,
        spec: dict[str, Any],
        extra_props: dict[str, Any],
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
        sanitize: Callable[[Any], Any] | None = None,
    ) -> Any:
        """Shared plumbing for every input element.

        Returns the input's current value: the value most recently sent by
        this session's browser (coerced server-side), or ``default`` before
        the first change.

        Phase 4: a ``validate`` callable is recorded in the element's
        spec (the server runs it on form submit and on change once the
        field has an error state); an input built inside a ``page.form``
        block registers itself as a field of that form; and a current
        validation error for this element is attached as the node's
        ``error`` prop.

        Phase 9: ``sanitize`` is an optional ``stored -> cleaned``
        callable applied to the stored value before use (currently
        only :meth:`select` passes one, to reset a value that fell
        out of its options). When it changes a value that is actually
        stored, the cleaned value is written back, so the reset is
        permanent rather than re-derived on every render. Working
        here — on the element's real allocated id, after allocation —
        replaced ``select``'s old pre-read through a duplicated id
        derivation (``_peek_id``), which could silently disagree with
        the id the element actually got.
        """
        if key is None:
            derived = self._derived_form_key(label)
            element_id = (
                self._element_id(derived, scoped=False)
                if derived is not None
                else self._element_id(None)
            )
        else:
            element_id = self._element_id(key)
        current = self._session.inputs.get(element_id, default)
        if sanitize is not None:
            cleaned = sanitize(current)
            if cleaned != current and element_id in self._session.inputs:
                self._session.inputs[element_id] = cleaned
            current = cleaned
        props: dict[str, Any] = {"label": label, "value": current, **extra_props}
        error = self._session.form_errors.get(element_id)
        if error is not None:
            props["error"] = error
        _style_props(props, classes, style)
        node: Node = {"type": node_type, "id": element_id, "props": props}
        self._stack[-1].append(node)
        self._elements[element_id] = node_type
        self._handlers[element_id] = {"change": on_change} if on_change is not None else {}
        full_spec: dict[str, Any] = {"kind": node_type, **spec}
        if validate is not None:
            full_spec["validate"] = validate
        if self._form_stack:
            form_id = self._form_stack[-1]
            full_spec["form"] = form_id
            self._forms[form_id]["fields"].append(element_id)
            self._forms[form_id]["labels"][element_id] = label
        self._input_specs[element_id] = full_spec
        return current

    def _insert_error_summary(self, form_id: str, children: list[Node]) -> None:
        """Prepend a form error-summary node when the form opted in (M1c).

        Runs when the ``with page.form(...)`` block exits, the first
        moment every field (and its label) is known. The summary is
        derived from the session's current ``form_errors`` — the same
        errors attached to the fields themselves — so it appears in
        the reply to a failed submit, updates as fields are fixed,
        and disappears when the last error clears. The node id is
        derived from the form id (``<form-id>-error-summary``) rather
        than allocated positionally, so inserting it never shifts the
        identity of elements built after the form.
        """
        form = self._forms.get(form_id)
        if form is None or not form.get("error_summary"):
            return
        errors = [
            {
                "field_id": field_id,
                "label": form["labels"].get(field_id, field_id),
                "message": self._session.form_errors[field_id],
            }
            for field_id in form["fields"]
            if field_id in self._session.form_errors
        ]
        if errors:
            children.insert(
                0,
                {
                    "type": "form_error_summary",
                    "id": f"{form_id}-error-summary",
                    "props": {"errors": errors},
                },
            )

    # -- containers -------------------------------------------------------------

    def row(self, *, classes: str | None = None, style: dict[str, Any] | None = None) -> _Container:
        """Lay out children horizontally (wraps; stacks on narrow screens).

        Usage::

            with page.row():
                page.button(...)
                page.button(...)
        """
        props: dict[str, Any] = {}
        _style_props(props, classes, style)
        node = self._add_node("row", props, container=True)
        return _Container(self, node["children"])

    def column(
        self, *, classes: str | None = None, style: dict[str, Any] | None = None
    ) -> _Container:
        """Lay out children vertically in a flex column."""
        props: dict[str, Any] = {}
        _style_props(props, classes, style)
        node = self._add_node("column", props, container=True)
        return _Container(self, node["children"])

    def card(
        self,
        title: str | None = None,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> _Container:
        """A raised surface grouping related children, with optional title."""
        props: dict[str, Any] = {}
        if title is not None:
            props["title"] = title
        _style_props(props, classes, style)
        node = self._add_node("card", props, container=True)
        return _Container(self, node["children"])

    def grid(
        self,
        columns: int = 2,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> _Container:
        """Lay out children in a grid of ``columns`` (1–6) equal columns.

        The grid collapses to a single column on narrow screens.
        """
        if not isinstance(columns, int) or isinstance(columns, bool) or not 1 <= columns <= 6:
            raise ValueError(f"grid columns must be an int between 1 and 6: {columns!r}")
        props: dict[str, Any] = {"columns": columns}
        _style_props(props, classes, style)
        node = self._add_node("grid", props, container=True)
        return _Container(self, node["children"])

    # -- modal --------------------------------------------------------------------

    def modal(
        self,
        modal_id: str,
        title: str,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> _Container:
        """A modal dialog, rendered only while it is open.

        Visibility is framework state (not ``page.state``): open and close
        it with :meth:`open_modal` / :meth:`close_modal`, typically from a
        button handler::

            page.button("Settings", on_click=lambda: page.open_modal("settings"))
            with page.modal("settings", "Settings"):
                page.text("...")

        The dialog renders with ``role="dialog"`` / ``aria-modal``; the
        built-in close button, a backdrop click, or the Escape key sends a
        ``close`` event that closes it. Children of a closed modal are
        built (so the builder code runs uniformly) but not rendered.
        """
        if not isinstance(modal_id, str) or not modal_id:
            raise ValueError("modal_id must be a non-empty string")
        if not self._session.modals.get(modal_id, False):
            # Closed: children go to a sink — but the modal node itself
            # still consumes a positional element id, exactly as it does
            # when open. Otherwise opening the modal would shift the ids
            # of its children and of every element after it, migrating
            # stored input values and handler bindings between elements.
            self._element_id(None)
            return _Container(self, [])
        props: dict[str, Any] = {"title": title, "modal_id": modal_id}
        _style_props(props, classes, style)
        node = self._add_node("modal", props, container=True)
        element_id = str(node["id"])

        def close_modal() -> None:
            self._session.modals[modal_id] = False

        self._elements[element_id] = "modal"
        self._handlers[element_id] = {"close": close_modal}
        return _Container(self, node["children"])

    def open_modal(self, modal_id: str) -> None:
        """Open the modal with id ``modal_id`` on the next render.

        Safe to call from an event handler (the common case) or during a
        builder run.
        """
        self._session.modals[modal_id] = True

    def close_modal(self, modal_id: str) -> None:
        """Close the modal with id ``modal_id`` on the next render."""
        self._session.modals[modal_id] = False

    # -- typography & display -----------------------------------------------------

    def heading(
        self,
        text: str,
        level: int = 1,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a heading, rendered as ``<h1>``–``<h3>`` per ``level``.

        ``level`` defaults to 1 (the v1 behaviour: a top-level heading).
        """
        if level not in (1, 2, 3):
            raise ValueError(f"heading level must be 1, 2 or 3: {level!r}")
        props: dict[str, Any] = {"text": text}
        if level != 1:
            props["level"] = level
        _style_props(props, classes, style)
        self._add_node("heading", props)

    def text(
        self, text: str, *, classes: str | None = None, style: dict[str, Any] | None = None
    ) -> None:
        """Add a paragraph of text."""
        props: dict[str, Any] = {"text": text}
        _style_props(props, classes, style)
        self._add_node("text", props)

    def badge(
        self,
        text: str,
        variant: str = "info",
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a small status badge (``info``/``success``/``warning``/
        ``danger``/``neutral``)."""
        if variant not in _BADGE_VARIANTS:
            raise ValueError(f"badge variant must be one of {_BADGE_VARIANTS}: {variant!r}")
        props: dict[str, Any] = {"text": text}
        if variant != "info":
            props["variant"] = variant
        _style_props(props, classes, style)
        self._add_node("badge", props)

    def divider(self, *, classes: str | None = None, style: dict[str, Any] | None = None) -> None:
        """Add a horizontal rule separating sections."""
        props: dict[str, Any] = {}
        _style_props(props, classes, style)
        self._add_node("divider", props)

    def alert(
        self,
        message: str,
        variant: str = "info",
        *,
        title: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add an inline status alert (M1c).

        Unlike :meth:`toast` (a one-shot effect), an alert is a tree
        node: it stays where the builder puts it for as long as the
        builder keeps rendering it — a saved confirmation, a warning
        about the record on screen, a persistent error. Variants:
        ``info`` (default), ``success``, ``warning``, ``error``; the
        variant is conveyed by colour **and** a screen-reader-only
        label ("Error:", "Warning:", ...), never by colour alone.
        ``title`` adds a bold lead-in line above ``message``.

        Screen readers: ``error`` alerts render with ``role="alert"``
        (assertive — announced when they appear); the other variants
        use ``role="status"`` (polite). An alert present in the first
        tree is not announced on load, only when it appears or
        changes, which is the live-region behaviour you want for a
        save confirmation. For a message with no visual presence at
        all, use :meth:`announce`.
        """
        if variant not in _ALERT_VARIANTS:
            raise ValueError(f"alert variant must be one of {_ALERT_VARIANTS}: {variant!r}")
        props: dict[str, Any] = {"message": message}
        if variant != "info":
            props["variant"] = variant
        if title is not None:
            props["title"] = title
        _style_props(props, classes, style)
        self._add_node("alert", props)

    def empty_state(
        self,
        title: str,
        description: str | None = None,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add an empty-state panel (M1c): "nothing here (yet)".

        The designed replacement for a bare ``page.text("No results")``
        when a list, search or table has nothing to show: a titled,
        bordered panel that reads as a deliberate state rather than
        missing content. ``description`` explains how to get out of
        the state ("Clear the search to see all projects."); put any
        action button after the panel as a normal element.

        Renders with ``role="status"``, so when the panel appears
        because a search matched nothing, screen readers announce it
        politely instead of leaving the user in silence.
        """
        props: dict[str, Any] = {"title": title}
        if description is not None:
            props["description"] = description
        _style_props(props, classes, style)
        self._add_node("empty_state", props)

    def metric(
        self,
        label: str,
        value: Any,
        delta: str | None = None,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a big-number metric with a label and an optional delta line."""
        scalar = value if _is_scalar(value) else str(value)
        props: dict[str, Any] = {"label": label, "value": scalar}
        if delta is not None:
            props["delta"] = delta
        _style_props(props, classes, style)
        self._add_node("metric", props)

    def table(
        self,
        rows: list[dict[str, Any]] | list[list[Any]],
        columns: list[str] | None = None,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a data table (rendered as a real ``<table>``).

        ``rows`` is either a list of dicts (column names are the dict keys,
        or ``columns`` if given; missing keys render as empty cells) or a
        list of row lists (``columns`` supplies the header; without it the
        table has no header row). Cell values must be JSON scalars;
        anything else is stringified.

        All rows must be of the same kind: mixing dict rows and list rows
        raises :class:`ValueError`. List rows may be ragged — shorter rows
        are padded with empty strings so every row has as many cells as
        the widest row (or the header, if that is wider).
        """
        header, body = _normalize_table(rows, columns)
        props: dict[str, Any] = {"columns": header, "rows": body}
        _style_props(props, classes, style)
        self._add_node("table", props)

    def image(
        self,
        src: str,
        alt: str,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add an image. ``alt`` is **required** (pass ``alt=""`` only for
        purely decorative images) so alternative text is never forgotten
        silently."""
        props: dict[str, Any] = {"src": src, "alt": alt}
        _style_props(props, classes, style)
        self._add_node("image", props)

    # -- feedback -------------------------------------------------------------------

    def toast(self, message: str, variant: str = "info") -> None:
        """Queue a one-shot toast notification for the current reply.

        ``toast`` is an *effect*, not a tree node: calling it during a
        builder run or inside an event handler queues
        ``{"type": "toast", "message": ..., "variant": ...}`` in the
        ``effects`` list of the server reply that ends the current dispatch
        (or the session-creation reply). It is delivered exactly once —
        never repeated on later replies. Variants: ``info`` (default),
        ``success``, ``error``. The frontend shows it in a dismissible,
        ``aria-live`` toast region.

        At most :data:`MAX_QUEUED_TOASTS` toasts may be queued per session
        at once; calls beyond the cap are dropped silently until the queue
        drains (with the next reply). This bounds the effects list a
        handler can produce in a single dispatch.
        """
        if variant not in _TOAST_VARIANTS:
            raise ValueError(f"toast variant must be one of {_TOAST_VARIANTS}: {variant!r}")
        queued = sum(1 for effect in self._session.effects if effect.get("type") == "toast")
        if queued >= MAX_QUEUED_TOASTS:
            return  # cap reached: drop extras silently until the queue drains
        self._session.effects.append({"type": "toast", "message": message, "variant": variant})

    def announce(self, message: str, politeness: str = "polite") -> None:
        """Queue a screen-reader announcement for the current reply (M1c).

        Like :meth:`toast`, an *effect* delivered exactly once with
        the reply that ends the current dispatch — but with no visual
        presence: the frontend puts ``message`` in a visually hidden
        live region. Use it for outcomes sighted users see from the
        layout change itself but screen-reader users would otherwise
        miss: "3 projects found", "Selection cleared", "Draft
        restored". If the outcome deserves a visible message too,
        prefer :meth:`toast` or :meth:`alert` (both announce as a
        side effect) — announcing the same thing twice is worse than
        once.

        ``politeness`` is ``"polite"`` (default; announced when the
        screen reader is idle) or ``"assertive"`` (interrupts; keep
        for failures the user must act on). Call it from event
        handlers, not unconditionally in the builder — a builder runs
        on every render, so an unconditional call would announce on
        every reply. At most :data:`MAX_QUEUED_ANNOUNCEMENTS` may be
        queued per session at once; extras are dropped silently.
        """
        if politeness not in _ANNOUNCE_POLITENESS:
            raise ValueError(
                f"announce politeness must be one of {_ANNOUNCE_POLITENESS}: {politeness!r}"
            )
        queued = sum(1 for effect in self._session.effects if effect.get("type") == "announce")
        if queued >= MAX_QUEUED_ANNOUNCEMENTS:
            return  # cap reached: drop extras silently until the queue drains
        self._session.effects.append(
            {"type": "announce", "message": message, "politeness": politeness}
        )

    def progress(
        self,
        value: float,
        max: float = 100,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a determinate progress bar (``role="progressbar"``)."""
        if max <= 0:
            raise ValueError(f"progress max must be positive: {max!r}")
        clamped = value
        if clamped < 0:
            clamped = 0
        if clamped > max:
            clamped = max
        props: dict[str, Any] = {"value": clamped, "max": max}
        _style_props(props, classes, style)
        self._add_node("progress", props)

    def spinner(
        self,
        label: str = "Loading…",
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add an indeterminate loading spinner with an accessible label."""
        props: dict[str, Any] = {"label": label}
        _style_props(props, classes, style)
        self._add_node("spinner", props)

    # -- buttons ----------------------------------------------------------------------

    def button(
        self,
        label: str,
        on_click: EventHandler,
        variant: str = "primary",
        disabled: bool = False,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        stream_into: str | None = None,
        selected: bool = False,
    ) -> None:
        """Add a button. ``on_click`` is a zero-argument callable that runs
        on the server when this session's user clicks the button.

        ``variant`` is ``primary`` (default), ``secondary`` or ``danger``.
        ``key`` pins the element's identity (see module docstring).
        A disabled button renders disabled and registers no handler.

        ``selected=True`` (M1c) marks the button as the current item
        of a list — the record being edited, the active filter: it
        renders with the selection styling and ``aria-current="true"``
        so the state is visible and announced, not conveyed by the
        detail pane alone. It is presentation only; selection state
        stays in ``page.state`` and the click handler is unchanged.
        This is deliberately not a listbox pattern (no arrow-key
        model) — see ADR 0015.

        Phase 4 handler kinds: ``on_click`` may also be a **coroutine
        function** (awaited by the server's async dispatch) or a
        **generator function** — in that case ``stream_into`` is required
        and names the :meth:`stream_output` key the generator's yielded
        string chunks are streamed into (see :meth:`stream_output`).
        Async generator functions are not supported and fail at dispatch
        time with a clear error.
        """
        if not callable(on_click):
            raise TypeError("on_click must be callable")
        if variant not in _BUTTON_VARIANTS:
            raise ValueError(f"button variant must be one of {_BUTTON_VARIANTS}: {variant!r}")
        if inspect.isgeneratorfunction(on_click) and stream_into is None:
            raise ValueError(
                "a generator on_click handler requires stream_into=<stream key> "
                "(see page.stream_output)"
            )
        props: dict[str, Any] = {"label": label}
        if variant != "primary":
            props["variant"] = variant
        if disabled:
            props["disabled"] = True
        if selected:
            props["selected"] = True
        _style_props(props, classes, style)
        if disabled:
            self._add_node("button", props, key=key)
        else:
            element_id = self._add_interactive("button", props, {"click": on_click}, key=key)
            if stream_into is not None:
                self._stream_targets[element_id] = stream_into

    def menu(
        self,
        label: str,
        items: list[MenuItem],
        variant: str = "secondary",
        disabled: bool = False,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a menu button (M4, ADR 0018): a button opening a menu::

            page.menu("Actions", [
                ("Rename", rename),
                {"label": "Delete", "on_click": delete, "danger": True},
                {"label": "Archive", "on_click": archive, "disabled": True},
            ])

        Items are ``(label, handler)`` tuples or mappings with
        ``label`` / ``on_click`` and optional ``disabled`` /
        ``danger``. Handlers are zero-argument plain or coroutine
        functions (generator streaming stays button-only). The
        frontend follows the APG menu-button pattern: the button
        carries ``aria-haspopup="menu"`` / ``aria-expanded``;
        ArrowDown/ArrowUp open to the first/last enabled item;
        arrows cycle, Home/End jump, printable keys typeahead,
        Escape closes and refocuses the button, Tab closes and
        moves on, click-outside closes, and activating an item
        dispatches its handler, closes, and refocuses the button.

        Dispatch safety: each item is a real child node of the menu
        node with its own derived id (``<menu-id>-item-<index>``)
        and a registered ``click`` handler, so the Phase 8
        rendered-tree check covers menu items exactly like buttons
        — a menu sink-built inside a closed modal or inactive tab
        cannot be invoked by a crafted client. A ``disabled`` item
        (or a disabled menu) registers no handler at all. Open /
        closed state is frontend-local; it is not session state and
        a re-render never reopens a menu the user closed.
        """
        if variant not in _BUTTON_VARIANTS:
            raise ValueError(f"menu variant must be one of {_BUTTON_VARIANTS}: {variant!r}")
        normalized = _normalize_menu_items(items)
        props: dict[str, Any] = {"label": label}
        if variant != "secondary":
            props["variant"] = variant
        if disabled:
            props["disabled"] = True
        _style_props(props, classes, style)
        node = self._add_node("menu", props, key=key, container=True)
        menu_id = str(node["id"])
        # The menu button itself takes no click handler: opening is
        # frontend-local. It is still registered as an element so
        # its type is known; a crafted click finds no handler.
        self._elements[menu_id] = "menu"
        self._handlers[menu_id] = {}
        for index, (item_props, handler) in enumerate(normalized):
            item_id = f"{menu_id}-item-{index}"
            if key is not None:
                # Reserve the derived key so a later explicit
                # key="<menu-key>-item-<index>" raises the usual
                # duplicate-key error instead of colliding silently.
                derived_key = f"{self._scoped_key(key)}-item-{index}"
                if derived_key in self._keys:
                    raise ValueError(
                        f"duplicate key {derived_key!r} in one render; keys must be unique"
                    )
                self._keys.add(derived_key)
            node["children"].append({"type": "menu_item", "id": item_id, "props": item_props})
            self._elements[item_id] = "menu_item"
            self._handlers[item_id] = (
                {"click": handler} if handler is not None and not disabled else {}
            )

    # -- inputs -----------------------------------------------------------------------
    #
    # All inputs follow the frozen text_input model: the method returns the
    # session's current value, and a ``change`` event commits the new value
    # (stored → re-render → ``on_change`` runs → re-render → reply).
    # Text-like inputs (text_input, textarea, number_input) commit on blur
    # or Enter in the browser; select, checkbox and slider commit
    # immediately on change. Wire values are strings; the server coerces
    # and validates them against the element's spec before storing.

    def text_input(
        self,
        label: str,
        value: str = "",
        on_change: EventHandler | None = None,
        placeholder: str | None = None,
        disabled: bool = False,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
    ) -> str:
        """Add a labelled text input and return its current value.

        ``change`` events fire when the browser commits the input — on
        blur or when the user presses Enter — **not** per keystroke, so
        ``on_change`` does not run while the user is still typing.

        The current value is the value most recently sent by this session's
        browser (via a ``change`` event), or ``value`` before the first
        change. ``on_change``, if given, is a zero-argument callable that
        runs after a change event's new value has been stored and the page
        has been re-rendered once, so a handler defined in the builder can
        read the fresh value from this method's return value via closure.

        ``validate`` (Phase 4) is an optional callable
        ``(value) -> str | None`` — see :mod:`zolvane.validators`. It
        runs on form submit (for inputs inside a :meth:`form`) and on
        this input's ``change`` events; a returned message is shown as
        the field's error and blocks form submission.
        """
        extra: dict[str, Any] = {}
        if placeholder is not None:
            extra["placeholder"] = placeholder
        if disabled:
            extra["disabled"] = True
        result = self._add_input(
            "text_input",
            label,
            value,
            on_change,
            # The spec records `disabled` so the server can reject change
            # events targeting a disabled input (a crafted client could
            # otherwise write to it; the browser never sends them).
            {"disabled": True} if disabled else {},
            extra,
            key=key,
            classes=classes,
            style=style,
            validate=validate,
        )
        return str(result)

    def textarea(
        self,
        label: str,
        value: str = "",
        on_change: EventHandler | None = None,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
    ) -> str:
        """Add a multi-line text area and return its current value.

        Like :meth:`text_input`, except that ``change`` commits on **blur
        only** — Enter inserts a newline in a text area, so it cannot be
        a commit key.
        """
        result = self._add_input(
            "textarea",
            label,
            value,
            on_change,
            {},
            {},
            key=key,
            classes=classes,
            style=style,
            validate=validate,
        )
        return str(result)

    def number_input(
        self,
        label: str,
        value: float = 0,
        on_change: EventHandler | None = None,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
    ) -> float:
        """Add a numeric input and return its current value as a number.

        Commits on blur or Enter, like :meth:`text_input`. The browser
        sends the typed text; the server parses it to ``int``/``float``
        and rejects non-numeric values with an error reply (the stored
        value is left unchanged).
        """
        result: float = self._add_input(
            "number_input",
            label,
            value,
            on_change,
            {},
            {},
            key=key,
            classes=classes,
            style=style,
            validate=validate,
        )
        return result

    def select(
        self,
        label: str,
        options: list[str],
        value: str | None = None,
        on_change: EventHandler | None = None,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
    ) -> str:
        """Add a dropdown and return the selected option.

        ``value`` defaults to the first option. Changes commit
        **immediately** when the user picks an option. The server rejects
        values that are not in ``options``.

        If the options change between renders so the stored value is
        no longer among them, the select falls back to the default —
        and the fallback is written back to the session, so it is
        permanent (the old value does not resurrect if the original
        options return). Phase 9: the reset runs through
        ``_add_input``'s ``sanitize`` hook on the element's real id;
        it used to pre-read the value through a duplicated id
        derivation before the element existed.
        """
        if not options:
            raise ValueError("select options must be a non-empty list")
        if not all(isinstance(option, str) for option in options):
            raise TypeError("select options must be strings")
        default = value if value is not None else options[0]
        if default not in options:
            raise ValueError(f"select value {default!r} is not one of the options")
        result = self._add_input(
            "select",
            label,
            default,
            on_change,
            {"options": list(options)},
            {"options": list(options)},
            key=key,
            classes=classes,
            style=style,
            validate=validate,
            sanitize=lambda stored: stored if stored in options else default,
        )
        return str(result)

    def checkbox(
        self,
        label: str,
        value: bool = False,
        on_change: EventHandler | None = None,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> bool:
        """Add a checkbox and return its current checked state.

        Changes commit **immediately** when the box is toggled.
        """
        result = self._add_input(
            "checkbox",
            label,
            bool(value),
            on_change,
            {},
            {},
            key=key,
            classes=classes,
            style=style,
        )
        return bool(result)

    def radio_group(
        self,
        label: str,
        options: list[RadioOption],
        value: str | None = None,
        on_change: EventHandler | None = None,
        disabled: bool = False,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
        help: str | None = None,
    ) -> str:
        """Add a radio group and return the selected option's value (M4).

        The single-choice input for a small, visible set of options
        (``select`` stays the compact dropdown for longer lists).
        ``options`` mirrors :meth:`select`: plain strings, or
        mappings ``{"value": ..., "label": ..., "disabled": ...}``
        when an option needs a different label or is unavailable.
        ``value`` defaults to the first enabled option and must be
        one of the option values. Changes commit **immediately**;
        the server rejects values outside the options and values of
        disabled options, and a stored value that falls out of the
        options resets to the default (the :meth:`select` rule).

        Accessibility (APG radio pattern, ADR 0018): the group
        renders ``role="radiogroup"`` labelled by ``label``, with
        ``help`` / validation error linked via
        ``aria-describedby`` and ``aria-invalid`` on the group.
        Exactly one option is the tab stop (roving tabindex, on the
        checked option); Arrow keys move **and select** (wrapping,
        skipping disabled options, RTL-aware horizontally),
        Home/End jump to the first/last enabled option, and Space
        selects the focused option. Inside a :meth:`form` it is a
        field like ``select``: its value is collected on submit,
        ``validate=`` runs, and errors attach to the group.
        ``disabled=True`` disables the whole group and the server
        rejects change events targeting it.
        """
        normalized = _normalize_radio_options(options)
        values = [str(option["value"]) for option in normalized]
        enabled_values = [str(o["value"]) for o in normalized if not o.get("disabled")]
        if value is None:
            if not enabled_values:
                raise ValueError(
                    "radio_group needs at least one enabled option, or an explicit value="
                )
            default = enabled_values[0]
        else:
            if value not in values:
                raise ValueError(f"radio_group value {value!r} is not one of the options")
            default = value
        extra: dict[str, Any] = {"options": normalized}
        if disabled:
            extra["disabled"] = True
        if help is not None:
            extra["help"] = help
        spec: dict[str, Any] = {
            "options": values,
            "disabled_options": [v for v in values if v not in enabled_values],
        }
        if disabled:
            spec["disabled"] = True
        result = self._add_input(
            "radio_group",
            label,
            default,
            on_change,
            spec,
            extra,
            key=key,
            classes=classes,
            style=style,
            validate=validate,
            sanitize=lambda stored: stored if stored in values else default,
        )
        return str(result)

    def switch(
        self,
        label: str,
        value: bool = False,
        on_change: EventHandler | None = None,
        disabled: bool = False,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        validate: Validator | None = None,
        help: str | None = None,
    ) -> bool:
        """Add a switch and return its current on/off state (M4).

        The immediate-effect boolean: use a switch when toggling
        takes effect right away (notifications on/off), a
        :meth:`checkbox` when the value is one field among many in
        a form being filled in. Renders ``role="switch"`` with
        ``aria-checked``; Space/Enter (or click) toggles and
        commits **immediately**, like ``checkbox``. Inside a
        :meth:`form` it is a field like ``checkbox`` — collected
        on submit, ``validate=`` supported — and ``help`` /
        validation errors are linked via ``aria-describedby`` /
        ``aria-invalid``. ``disabled=True`` renders it disabled
        and the server rejects change events targeting it.
        """
        extra: dict[str, Any] = {}
        if disabled:
            extra["disabled"] = True
        if help is not None:
            extra["help"] = help
        result = self._add_input(
            "switch",
            label,
            bool(value),
            on_change,
            {"disabled": True} if disabled else {},
            extra,
            key=key,
            classes=classes,
            style=style,
            validate=validate,
        )
        return bool(result)

    def slider(
        self,
        label: str,
        min: float = 0,
        max: float = 100,
        value: float | None = None,
        on_change: EventHandler | None = None,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> float:
        """Add a range slider and return its current value.

        Changes commit as the slider moves (the frontend coalesces
        them during a drag — at most one event per 100 ms, with the
        final value flushed on release; Phase 9). The server clamps
        committed values into ``[min, max]``.
        """
        if max <= min:
            raise ValueError(f"slider max must be greater than min: {min!r}..{max!r}")
        default = min
        if value is not None:
            default = value
            if default < min:
                default = min
            if default > max:
                default = max
        result: float = self._add_input(
            "slider",
            label,
            default,
            on_change,
            {"min": min, "max": max},
            {"min": min, "max": max},
            key=key,
            classes=classes,
            style=style,
        )
        return result

    def _peek_id(self, key: str | None) -> str:
        """The id the *next* element will get, without consuming it.

        Used by :meth:`dataframe`, whose sort/page state is keyed by
        its element id and must be read before the node is built (the
        node's props depend on that state). This is a pure derivation
        — it reads no session input state and mutates nothing; the
        element is added immediately afterwards and receives exactly
        this id. (:meth:`select` used to pre-read through here too;
        Phase 9 moved its reset into ``_add_input``'s sanitize hook,
        which works on the real allocated id.)
        """
        if key is not None:
            return f"key-{self._scoped_key(key)}"
        return f"el-{self._next_index}"

    # -- forms & validation (Phase 4) -------------------------------------------
    #
    # A form groups inputs: every input built inside the ``with`` block
    # registers itself as a field of the form. Clicking the form's
    # submit_button makes the frontend collect the form subtree's current
    # input values and send a single ``submit`` event carrying them. The
    # server stores those values, runs each field's ``validate=``
    # callable, and only then calls ``on_submit`` — if any field fails,
    # ``on_submit`` is NOT called and each failing field's error is
    # attached to its node (``props["error"]``) in the reply. After a
    # failed submit, changing a field re-validates that field on its
    # normal ``change`` event, clearing or updating its error.

    def form(
        self,
        on_submit: EventHandler,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
        error_summary: bool = False,
        dirty_indicator: bool = False,
    ) -> _FormContainer:
        """Group inputs into a validated form::

            with page.form(on_submit=save):
                name = page.text_input("Name", validate=ui.validators.required())
                page.submit_button("Save")

        ``on_submit`` is a zero-argument callable (sync or async). It
        runs only when every field's validator passes; inside it, read
        the field values from the input methods' return values captured
        by the builder closure (the usual Zolvane idiom) or from
        ``page.state``.

        ``error_summary=True`` (M1c) prepends an error summary to the
        form whenever fields have validation errors: "There are 2
        errors in this form" with one link per failing field (label +
        message) that moves focus to the field. It complements, and
        does not replace, the per-field errors and the M1a focus move
        to the first invalid field after a failed submit — the
        summary is the overview a long form needs. It is derived
        from the same error state, so it updates as fields are fixed
        and disappears when the last error clears.

        ``dirty_indicator=True`` (M1c) shows an "N unsaved change(s)"
        line at the end of the form while text-like fields hold
        drafts that differ from their last server-known value. It is
        computed in the browser from the drafts themselves (no event
        traffic): select/checkbox/radio/switch/slider commit
        immediately, so they never count as dirty, and a field whose
        submitted value the server stored — even on a failed
        validation — counts as
        clean. It tells the user edits are pending; it does not
        block navigation or selection changes (see ADR 0015).
        """
        if not callable(on_submit):
            raise TypeError("on_submit must be callable")
        props: dict[str, Any] = {}
        if dirty_indicator:
            props["dirty_indicator"] = True
        _style_props(props, classes, style)
        node = self._add_node("form", props, key=key, container=True)
        form_id = str(node["id"])
        self._forms[form_id] = {
            "fields": [],
            "labels": {},
            "on_submit": on_submit,
            "error_summary": error_summary,
            # Effective (scope-prefixed) key, for M4 field-key
            # derivation; None keeps fields positional as before.
            "key": self._scoped_key(key) if key is not None else None,
        }
        return _FormContainer(self, node["children"], form_id)

    def submit_button(
        self,
        label: str,
        variant: str = "primary",
        disabled: bool = False,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add the submit button for the enclosing :meth:`form`.

        Must be called inside a ``with page.form(...)`` block. Clicking
        it fires the form's ``submit`` event (see :meth:`form`).
        """
        if not self._form_stack:
            raise ValueError("submit_button must be used inside a page.form(...) block")
        if variant not in _BUTTON_VARIANTS:
            raise ValueError(f"button variant must be one of {_BUTTON_VARIANTS}: {variant!r}")
        props: dict[str, Any] = {"label": label}
        if variant != "primary":
            props["variant"] = variant
        if disabled:
            props["disabled"] = True
        _style_props(props, classes, style)
        # Unkeyed submit inside a keyed form derives its key like a
        # field does (M4); the derived key is already scope-complete.
        derived = self._derived_form_key(label) if key is None else None
        if derived is not None:
            element_id = self._element_id(derived, scoped=False)
            node = {"type": "submit_button", "id": element_id, "props": props}
            self._stack[-1].append(node)
            if not disabled:
                self._elements[element_id] = "submit_button"
                self._handlers[element_id] = {}
        elif disabled:
            node = self._add_node("submit_button", props, key=key)
            element_id = str(node["id"])
        else:
            # No plain handler: the server dispatches "submit" events
            # specially (store values -> validate -> on_submit).
            element_id = self._add_interactive("submit_button", props, {}, key=key)
        self._submit_forms[element_id] = self._form_stack[-1]

    # -- file upload (Phase 4) ----------------------------------------------------

    def file_upload(
        self,
        label: str,
        accept: str | None = None,
        max_bytes: int = 5_000_000,
        on_change: EventHandler | None = None,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> UploadedFile | None:
        """Add a file picker and return the uploaded file, if any.

        The browser POSTs the chosen file as multipart form data to
        ``/api/sessions/{session_id}/upload``; the server checks it
        against this element's recorded spec (``max_bytes`` — larger
        files get a 413 error — and ``accept``, a comma-separated list
        of extensions like ``".txt"`` and/or MIME types), holds the
        bytes **in the session's memory** (the framework never persists
        them or writes them to a path; the multipart transport may
        transiently spool large parts to a temp file while parsing),
        and the frontend then sends the normal ``change`` event, so
        ``on_change`` and the re-render flow work exactly like other
        inputs. Returns ``None`` until a file has been uploaded in this
        session; afterwards an :class:`~zolvane.session.UploadedFile`
        with ``name`` / ``size`` / ``content_type`` / ``read()`` /
        ``text()``. Uploads are dropped when the session expires.
        Independently of the per-element ``max_bytes``, the total
        bytes a session holds across all its uploads are capped by
        the app's ``max_upload_bytes_per_session`` (Phase 6); an
        upload that would cross that quota is refused with 413.

        Two security notes. First, ``accept`` is a **hint-level check
        only**: matching uses the filename extension and the
        client-asserted content type, with no content sniffing — it is
        a UX hint, **not a security boundary**. For untrusted uploads,
        validate the content yourself before trusting it. Second,
        ``UploadedFile.name`` is attacker-controlled metadata: treat it
        as untrusted input and never use it as a filesystem path
        without sanitising it first.
        """
        if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes <= 0:
            raise ValueError(f"max_bytes must be a positive int: {max_bytes!r}")
        derived = self._derived_form_key(label) if key is None else None
        element_id = (
            self._element_id(derived, scoped=False)
            if derived is not None
            else self._element_id(key)
        )
        metadata = self._session.inputs.get(element_id)
        props: dict[str, Any] = {"label": label, "value": metadata, "max_bytes": max_bytes}
        if accept is not None:
            props["accept"] = accept
        _style_props(props, classes, style)
        node: Node = {"type": "file_upload", "id": element_id, "props": props}
        self._stack[-1].append(node)
        self._elements[element_id] = "file_upload"
        self._handlers[element_id] = {"change": on_change} if on_change is not None else {}
        self._input_specs[element_id] = {
            "kind": "file_upload",
            "accept": accept,
            "max_bytes": max_bytes,
        }
        return self._session.uploads.get(element_id)

    # -- streaming (Phase 4) -------------------------------------------------------

    def stream_output(
        self,
        key: str,
        text: str = "",
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> str:
        """Add a streaming text region identified by ``key``.

        The region displays the session's accumulated buffer for
        ``key`` (initialised to ``text`` the first time the key is
        seen). A generator button handler registered with
        ``stream_into=key`` appends chunks to the buffer; subscribers
        of the session's SSE channel see the text live in coalesced
        batches (one frame per 50 ms or 1,024 pending characters),
        and because the buffer is server-side session state, the
        published text is part of every tree render — it survives
        reconnects. The node also carries ``stream_seq``: the
        sequence number of the last published stream frame the
        rendered text accounts for (M2b step 2), which is how the
        frontend applies sequenced delta frames and detects gaps.
        Chunks still sitting in the batcher (at most one 50 ms
        window) are not in the rendered text yet; their delta frame
        follows immediately. Returns the current full buffer
        (including any not-yet-published pending chunks).
        """
        if not isinstance(key, str) or not key:
            raise ValueError("stream_output key must be a non-empty string")
        buffer, published_text, seq = self._session.stream_snapshot(key, text)
        props: dict[str, Any] = {"stream_key": key, "text": published_text, "stream_seq": seq}
        _style_props(props, classes, style)
        self._add_node("stream_output", props)
        return buffer

    # -- tabs & sidebar (Phase 4) ----------------------------------------------------

    def tab_group(
        self,
        *,
        label: str | None = None,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> _TabGroupContainer:
        """Group :meth:`tab` sections under one tab header row::

            with page.tab_group():
                with page.tab("First"):
                    ...
                with page.tab("Second"):
                    ...

        The active tab index is framework state on the session, keyed
        by this group's element id (pin it with ``key=`` if the group
        is conditional). Only the active tab's children reach the tree;
        inactive tabs' children are sink-built exactly like a closed
        modal's, so every element consumes its id on every render and
        ids/values never shift when tabs switch.

        ``label`` (M1a, additive) names the tablist for assistive
        technology; without it the frontend uses the generic name
        "Tabs". Give each group on a page its own label when a page
        has more than one. See docs/DECISIONS/0011.
        """
        props: dict[str, Any] = {}
        if label:
            props["label"] = label
        _style_props(props, classes, style)
        node = self._add_node("tab_group", props, key=key, container=True)
        return _TabGroupContainer(self, node["children"], str(node["id"]))

    def tab(
        self,
        label: str,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> _Container:
        """One tab inside a :meth:`tab_group` (see its docstring).

        The tab node itself is the header button's target: clicking a
        header fires a ``click`` event on the tab node, whose built-in
        handler activates that tab.
        """
        if not self._tab_stack:
            raise ValueError("page.tab(...) must be used inside a page.tab_group() block")
        context = self._tab_stack[-1]
        index = int(context["next_index"])
        context["next_index"] = index + 1
        state_key = f"tabs:{context['id']}"
        active = self._session.ui_state.get(state_key, 0) == index
        props: dict[str, Any] = {"label": label, "active": active}
        _style_props(props, classes, style)
        node = self._add_node("tab", props, container=True)
        tab_id = str(node["id"])

        def activate(index: int = index, state_key: str = state_key) -> None:
            self._session.ui_state[state_key] = index

        self._elements[tab_id] = "tab"
        self._handlers[tab_id] = {"click": activate}
        if active:
            return _Container(self, node["children"])
        # Inactive: children are built into a sink (ids consumed, values
        # and handlers registered) but nothing reaches the tree.
        return _Container(self, [])

    def sidebar(
        self,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> _Container:
        """A sidebar region, rendered as an ``<aside>``.

        The app shell lays out the page as a flex row: a top-level
        ``sidebar`` node's content becomes the aside (fixed width from
        the ``--zv-sidebar-width`` token, collapsing to full width
        under the mobile breakpoint), and the page's other top-level
        children form the main column. Mechanically, the sidebar is an
        ordinary container node in the tree root's children; the
        frontend's ``TreeView`` splits top-level sidebar nodes out of
        the flow into the aside element.
        """
        props: dict[str, Any] = {}
        _style_props(props, classes, style)
        node = self._add_node("sidebar", props, container=True)
        return _Container(self, node["children"])

    # -- dataframe & charts (Phase 4) -------------------------------------------------

    def dataframe(
        self,
        rows: list[dict[str, Any]] | list[list[Any]],
        columns: list[str] | None = None,
        page_size: int = 10,
        *,
        key: str | None = None,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a sortable, paginated data table.

        Rows follow :meth:`table` semantics (dict rows or list rows,
        normalised the same way). Clicking a column header toggles
        server-side sorting by that column (ascending, then descending);
        when the rows exceed ``page_size``, a footer shows Previous /
        Next buttons and "Page x of y". Sort and page state are
        framework state on the session, keyed by this element's id —
        use ``key=`` to pin the identity if the dataframe is
        conditional. Two dataframes (or two sessions) never share
        sort/page state.

        Wire shape: the node carries the current page's rows plus
        ``page`` / ``pages`` / ``sort_index`` / ``sort_dir`` props; its
        children are, in order, one header button per column, then —
        only when there is more than one page — a page-label text node
        and the Previous/Next buttons. The frontend renders the header
        buttons into the table header and the rest into the footer.
        """
        if not isinstance(page_size, int) or isinstance(page_size, bool) or page_size < 1:
            raise ValueError(f"page_size must be a positive int: {page_size!r}")
        header, body = _normalize_table(rows, columns)
        element_id = self._peek_id(key)
        state_key = f"dataframe:{element_id}"
        state = self._session.ui_state.setdefault(
            state_key, {"sort": None, "dir": "asc", "page": 0}
        )
        sort_index = state.get("sort")
        direction = state.get("dir", "asc")
        ordered = body
        if isinstance(sort_index, int) and 0 <= sort_index < len(header):

            def cell_at(row: list[Any]) -> Any:
                return row[sort_index] if sort_index < len(row) else None

            # Rows whose sort-column value is None are partitioned out
            # and appended after the sorted rows (Phase 8): _sort_key
            # maps None to the largest key, so a plain descending sort
            # used to flip missing values to the FRONT. Missing values
            # now stay last in both directions, in their original
            # relative order; the present rows keep the mixed-type
            # _sort_key ordering (stable in both directions).
            present = [row for row in body if cell_at(row) is not None]
            missing = [row for row in body if cell_at(row) is None]
            ordered = (
                sorted(
                    present,
                    key=lambda row: _sort_key(cell_at(row)),
                    reverse=direction == "desc",
                )
                + missing
            )
        total = len(ordered)
        pages = max(1, math.ceil(total / page_size))
        page_no = min(max(0, int(state.get("page", 0))), pages - 1)
        state["page"] = page_no
        page_rows = ordered[page_no * page_size : (page_no + 1) * page_size]
        props: dict[str, Any] = {
            "columns": header,
            "rows": page_rows,
            "page": page_no + 1,
            "pages": pages,
            "total": total,
            "sort_index": sort_index,
            "sort_dir": direction,
        }
        _style_props(props, classes, style)
        node = self._add_node("dataframe", props, key=key, container=True)
        with _Container(self, node["children"]):
            for column_index, column_name in enumerate(header):
                label = column_name
                if sort_index == column_index:
                    label = f"{column_name} {'↑' if direction == 'asc' else '↓'}"
                self.button(
                    label,
                    on_click=self._make_sort_handler(state_key, column_index),
                    variant="secondary",
                )
            if pages > 1:
                self.text(f"Page {page_no + 1} of {pages}")
                self.button(
                    "Previous",
                    on_click=self._make_page_handler(state_key, -1),
                    variant="secondary",
                    disabled=page_no == 0,
                )
                self.button(
                    "Next",
                    on_click=self._make_page_handler(state_key, 1),
                    variant="secondary",
                    disabled=page_no >= pages - 1,
                )

    def _make_sort_handler(self, state_key: str, column_index: int) -> EventHandler:
        """Header-click handler: toggle/set the dataframe's sort."""

        def handler() -> None:
            state = self._session.ui_state.setdefault(
                state_key, {"sort": None, "dir": "asc", "page": 0}
            )
            if state.get("sort") == column_index:
                state["dir"] = "desc" if state.get("dir") == "asc" else "asc"
            else:
                state["sort"] = column_index
                state["dir"] = "asc"
            state["page"] = 0

        return handler

    def _make_page_handler(self, state_key: str, delta: int) -> EventHandler:
        """Pager handler: move the dataframe's page by ``delta``."""

        def handler() -> None:
            state = self._session.ui_state.setdefault(
                state_key, {"sort": None, "dir": "asc", "page": 0}
            )
            state["page"] = max(0, int(state.get("page", 0)) + delta)

        return handler

    def chart(
        self,
        kind: str,
        data: list[dict[str, Any]],
        title: str | None = None,
        *,
        classes: str | None = None,
        style: dict[str, Any] | None = None,
    ) -> None:
        """Add a built-in chart — intentionally minimal, no libraries.

        ``kind`` is ``"bar"`` or ``"line"``; ``data`` is a non-empty
        list of ``{"label": str, "value": number}`` points (values must
        be finite numbers). The frontend renders an inline SVG chart
        with ``role="img"``, an aria-label summarising the data, and a
        visually hidden data table, so the chart is accessible without
        a charting library. For richer charts, wait for a later phase
        or embed an image.
        """
        if kind not in ("bar", "line"):
            raise ValueError(f"chart kind must be 'bar' or 'line': {kind!r}")
        if not data:
            raise ValueError("chart data must be a non-empty list of points")
        points: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict) or "label" not in item or "value" not in item:
                raise ValueError("chart data points must be dicts with 'label' and 'value' keys")
            value = item["value"]
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"chart values must be finite numbers: {value!r}")
            points.append({"label": str(item["label"]), "value": value})
        props: dict[str, Any] = {"kind": kind, "data": points}
        if title is not None:
            props["title"] = title
        _style_props(props, classes, style)
        self._add_node("chart", props)

    # -- render output --------------------------------------------------------

    def _build(
        self,
    ) -> tuple[
        Tree,
        dict[str, dict[str, EventHandler]],
        dict[str, str],
        dict[str, dict[str, Any]],
        dict[str, dict[str, Any]],
        dict[str, str],
        dict[str, str],
    ]:
        tree: Tree = {"type": "page", "children": self._nodes}
        return (
            tree,
            self._handlers,
            self._elements,
            self._input_specs,
            self._forms,
            self._submit_forms,
            self._stream_targets,
        )


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _cell(value: Any) -> Any:
    return value if _is_scalar(value) else str(value)


def _normalize_table(
    rows: list[dict[str, Any]] | list[list[Any]],
    columns: list[str] | None,
) -> tuple[list[str], list[list[Any]]]:
    """Normalise table/dataframe rows to ``(header, body)``.

    Shared by :meth:`Page.table` and :meth:`Page.dataframe` so both have
    identical row semantics: dict rows and list rows must not be mixed
    (:class:`ValueError`); ragged list rows are padded with empty
    strings; cell values are JSON scalars (anything else is stringified).
    """
    if (
        rows
        and any(isinstance(row, dict) for row in rows)
        and not all(isinstance(row, dict) for row in rows)
    ):
        raise ValueError("table rows must not mix dict rows and list rows")
    if rows and all(isinstance(row, dict) for row in rows):
        dict_rows = [row for row in rows if isinstance(row, dict)]
        if columns is not None:
            header = list(columns)
        else:
            # The header is the union of all rows' keys, in first-seen
            # order (Phase 8): taking only the first row's keys silently
            # dropped any key that appeared first in a later row. A row
            # missing a key gets ``row.get`` → ``None`` → the same empty
            # cell a missing value has always produced.
            header = []
            for row in dict_rows:
                for key in row:
                    if key not in header:
                        header.append(key)
        body = [[_cell(row.get(column)) for column in header] for row in dict_rows]
        return header, body
    list_rows = [list(row) for row in rows]
    header = list(columns) if columns is not None else []
    width = max([len(header)] + [len(row) for row in list_rows])
    body = [[_cell(value) for value in row] + [""] * (width - len(row)) for row in list_rows]
    return header, body


def _sort_key(value: Any) -> tuple[int, float, str]:
    """A total-order key for dataframe sorting over mixed cell types.

    Numbers sort numerically before strings. ``None`` maps to the
    largest key, but :meth:`Page.dataframe` partitions ``None`` rows
    out before sorting, so missing values stay last in *both*
    directions; the ``None`` arm here only keeps this function total
    if it is ever called with one. The tuple shape keeps comparisons
    type-safe.
    """
    if isinstance(value, bool):
        return (0, float(value), "")
    if isinstance(value, (int, float)):
        return (0, float(value), "")
    if value is None:
        return (2, 0.0, "")
    return (1, 0.0, str(value))


def _positive_limit(name: str, value: int) -> int:
    """Validate one of the ``App`` resource limits (Phase 6)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive int: {value!r}")
    return value


class App:
    """A Zolvane application: a title plus a set of registered pages."""

    def __init__(
        self,
        title: str = "Zolvane App",
        theme: str = "system",
        *,
        design: Design | None = None,
        max_sessions: int = 1000,
        max_sessions_per_client: int = 100,
        max_upload_bytes_per_session: int = 50_000_000,
        max_stream_chars: int = 1_000_000,
        max_concurrent_streams: int = 4,
        auth: AuthHook | None = None,
        max_sessions_per_principal: int | None = None,
        session_idle_timeout: float | None = DEFAULT_IDLE_TIMEOUT_SECONDS,
        session_max_lifetime: float | None = DEFAULT_MAX_LIFETIME_SECONDS,
        session_rotation_interval: float | None = DEFAULT_ROTATION_INTERVAL_SECONDS,
    ) -> None:
        """``theme`` is the app's initial colour theme: ``"system"``
        (default — follow the visitor's ``prefers-color-scheme``),
        ``"light"`` or ``"dark"``. A visitor's own toggle choice (kept in
        ``localStorage``) overrides it after their first visit.

        ``design`` (M4, additive) is an optional :class:`Design` of
        typed tokens for one-change branding —
        ``App(design=ui.Design(accent="#0f766e", radius="rounded"))``
        re-skins every component in both themes through the
        existing CSS variables, with the derived accent family
        contrast-checked at construction. ``None`` (default) and
        ``Design()`` render exactly as before.

        The keyword-only limits are the Phase 6 resource caps enforced
        by the server (see docs/THREAT_MODEL.md and ADR 0009):

        * ``max_sessions`` — maximum number of simultaneously live
          sessions; creation beyond the cap is refused with HTTP 503
          (expired sessions are reaped before counting).
        * ``max_sessions_per_client`` — maximum number of
          simultaneously live sessions created by one client (Phase
          9), identified by its direct peer address as the server
          sees it; creation beyond it is refused with HTTP 503, so
          one client cannot fill the global cap and deny everyone
          else. The default (100) is a tenth of the default global
          cap: far above what one browser needs, low enough to keep
          the global pool fair. Behind a reverse proxy, the peer is
          the proxy unless the server runs with ``--proxy-headers``
          (uvicorn then derives the peer from ``X-Forwarded-For``) —
          see docs/THREAT_MODEL.md.
        * ``max_upload_bytes_per_session`` — total bytes one session
          may hold across all its uploaded files; an upload that would
          cross the cap is refused with HTTP 413.
        * ``max_stream_chars`` — maximum accumulated characters in one
          stream key's buffer; a stream that exceeds it is stopped and
          an SSE ``error`` event is published.
        * ``max_concurrent_streams`` — maximum number of generator
          streams running at once in one session; starting another is
          refused with an SSE ``error`` event.

        ``auth`` (M3a, additive) is an optional authentication hook:
        a callable taking an :class:`AuthRequest` and returning the
        principal identity (non-empty string) the request's
        credentials belong to, or ``None``/``False`` to reject. It
        runs at session creation (rejection → HTTP 401, no session
        created) and again on every session-scoped request —
        WebSocket handshake and each message, SSE connect and
        keep-alive re-check, upload, tree fetch — where the returned
        principal must match the one the session was created for
        (mismatch/rejection → 403), so a stolen session id alone is
        not enough. Hook exceptions and invalid return values fail
        closed. With no hook, behaviour is exactly the pre-M3a
        bearer-session model. The framework sets no auth cookies:
        credentials arrive however the deployment provides them
        (a login service / proxy setting a cookie, proxy-injected
        headers); see docs/DEPLOYMENT.md and ADR 0013.

        ``max_sessions_per_principal`` caps live sessions per
        authenticated principal (creation beyond it → HTTP 503);
        ``None`` (default) means no per-principal cap. It requires
        ``auth`` — without a hook there are no principals to count.

        Session lifetime (M3b, ADR 0014) — secure by default, each
        bound individually disable-able with ``None``:

        * ``session_idle_timeout`` — seconds without activity
          before a session expires (default 1800 = 30 minutes, the
          pre-M3b internal TTL). Activity is a validated WebSocket
          event, a tree fetch, a successful upload, or stream
          progress; SSE keep-alives and open-but-idle tabs do not
          count, so an idle tab still expires.
        * ``session_max_lifetime`` — absolute cap in seconds from
          creation, however active the session is (default 86400 =
          24 hours). This bounds a leaked session id even if the
          holder keeps it active; the cost is that a genuinely
          long-lived session (a wall dashboard) is reset to a fresh
          session at the cap. ``None`` removes the cap.
        * ``session_rotation_interval`` — rotate the session id
          once it is this many seconds old (default 3600 = 1 hour),
          on the next activity whose response can carry the new id
          (the bundled frontend adopts it transparently; state and
          principal binding are preserved). The old id remains
          valid for a 60-second grace window for in-flight requests
          and other tabs, then is gone. ``None`` disables rotation.

        An expired session is gone — state, uploads and stream
        buffers are freed, its connections are terminated, and
        scoped requests answer exactly as for an unknown session
        (the frontend then starts a fresh session). Invalid values
        (non-numbers, bools, non-positive, non-finite) raise
        ``ValueError`` at construction.
        """
        if theme not in _THEMES:
            raise ValueError(f"theme must be one of {_THEMES}: {theme!r}")
        if design is not None and not isinstance(design, Design):
            raise TypeError(f"design must be a zolvane.Design or None: {design!r}")
        self.title = title
        self.theme = theme
        self.design = design
        self.max_sessions = _positive_limit("max_sessions", max_sessions)
        self.max_sessions_per_client = _positive_limit(
            "max_sessions_per_client", max_sessions_per_client
        )
        self.max_upload_bytes_per_session = _positive_limit(
            "max_upload_bytes_per_session", max_upload_bytes_per_session
        )
        self.max_stream_chars = _positive_limit("max_stream_chars", max_stream_chars)
        self.max_concurrent_streams = _positive_limit(
            "max_concurrent_streams", max_concurrent_streams
        )
        if auth is not None and not callable(auth):
            raise TypeError("auth must be a callable or None")
        self.auth = auth
        if max_sessions_per_principal is None:
            self.max_sessions_per_principal: int | None = None
        else:
            if auth is None:
                raise ValueError("max_sessions_per_principal requires an auth hook")
            self.max_sessions_per_principal = _positive_limit(
                "max_sessions_per_principal", max_sessions_per_principal
            )
        self.session_idle_timeout = _validate_seconds("session_idle_timeout", session_idle_timeout)
        self.session_max_lifetime = _validate_seconds("session_max_lifetime", session_max_lifetime)
        self.session_rotation_interval = _validate_seconds(
            "session_rotation_interval", session_rotation_interval
        )
        self._pages: dict[str, PageBuilder] = {}

    def page(self, path: str) -> Callable[[PageBuilder], PageBuilder]:
        """Decorator registering a page builder for ``path`` (e.g. ``"/"``).

        Registering the same path twice raises :class:`ValueError` —
        silently overwriting a page would hide wiring mistakes.
        """
        if not path.startswith("/"):
            raise ValueError(f"page path must start with '/': {path!r}")
        if path in self._pages:
            raise ValueError(f"a page is already registered for path {path!r}")

        def register(builder: PageBuilder) -> PageBuilder:
            self._pages[path] = builder
            return builder

        return register

    def run_desktop(
        self,
        *,
        title: str | None = None,
        width: int = 1100,
        height: int = 760,
        path: str = "/",
        debug: bool = False,
    ) -> None:
        """Run this app in a desktop window (additive; ADR 0016).

        Serves the app on ``127.0.0.1`` at an ephemeral port behind
        a per-launch secret gate and shows it in a pywebview window
        (WebView2 / WKWebView / GTK-WebKit or Qt). Blocks until the
        window closes, then shuts the server down. ``title``
        defaults to the app title; ``path`` is the page opened
        first; ``debug=True`` enables webview developer tools.

        Requires the optional extra — ``pip install
        'zolvane[desktop]'``. Without it, raises
        ``zolvane.desktop.DesktopError`` with that instruction and
        starts nothing. An ``auth=`` hook, if set, still applies
        inside the window exactly as in web mode.
        """
        from zolvane.desktop import run_desktop

        run_desktop(self, title=title, width=width, height=height, path=path, debug=debug)

    def builder_for(self, path: str) -> PageBuilder | None:
        return self._pages.get(path)

    @property
    def paths(self) -> list[str]:
        return sorted(self._pages)

    def render(self, session: Session) -> Tree:
        """Run the builder for ``session``'s path and store the results.

        Updates the session's tree, handler registry, element map and
        input specs, and returns the new tree. Raises :class:`LookupError`
        if no page is registered for the session's path.
        """
        builder = self._pages.get(session.path)
        if builder is None:
            raise LookupError(f"no page registered for path {session.path!r}")
        page = Page(session)
        builder(page)
        tree, handlers, elements, input_specs, forms, submit_forms, stream_targets = page._build()
        tree["theme"] = self.theme
        if self.design is not None:
            design_tokens = self.design.tokens()
            if design_tokens:
                tree["design"] = design_tokens
        session.tree = tree
        session.handlers = handlers
        session.elements = elements
        session.input_specs = input_specs
        session.forms = forms
        session.submit_forms = submit_forms
        session.stream_targets = stream_targets
        session.touch()
        return tree
