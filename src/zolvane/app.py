"""The Zolvane application model: :class:`App`, :class:`Page`, UI trees.

Execution model (Phase 2, deliberately simple — unchanged in Phase 3):

* A page builder function runs once when a session is created, producing a
  JSON-serialisable UI tree plus a per-session registry of event handlers.
* When the browser sends an event, the server runs the registered handler
  (which mutates ``page.state``), then **re-runs the page builder** for that
  session and sends the new tree to that client only. Handlers are looked
  up in the registry built by the most recent render, so a handler closure
  always sees the values the builder computed on that render.
* The whole tree is replaced on every event. Fine-grained diffing/patching
  is planned for Phase 4 — it does not exist yet.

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

Styling hooks (Phase 3): every element accepts ``classes`` (extra CSS class
names appended to the built-in ones) and ``style`` (a dict of CSS
properties using **kebab-case** property names, e.g.
``{"margin-top": "1rem"}``). Both are optional — the default theme is
designed to look good with neither.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from types import TracebackType
from typing import Any

from zolvane.session import EventHandler, Session

# A page builder receives a fresh Page for each render.
PageBuilder = Callable[["Page"], None]

# A UI tree node: {"type": str, "id": str, "props": dict} — container nodes
# additionally carry "children": [node, ...]. The full tree is
# {"type": "page", "theme": str, "children": [node, ...]}.
Node = dict[str, Any]
Tree = dict[str, Any]

# Maximum number of toast effects queued per session at once; page.toast()
# calls beyond the cap are dropped until the queue drains (see Page.toast).
MAX_QUEUED_TOASTS = 20

_KEY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_BUTTON_VARIANTS = ("primary", "secondary", "danger")
_BADGE_VARIANTS = ("info", "success", "warning", "danger", "neutral")
_TOAST_VARIANTS = ("info", "success", "error")
_THEMES = ("system", "light", "dark")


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

    # -- identity & node plumbing ---------------------------------------------

    def _element_id(self, key: str | None) -> str:
        """Derive an element id: ``key-<key>`` when keyed, else positional."""
        if key is None:
            element_id = f"el-{self._next_index}"
            self._next_index += 1
            return element_id
        if not isinstance(key, str) or not _KEY_PATTERN.fullmatch(key):
            raise ValueError(
                f"key must be a non-empty string of letters, digits, '-' or '_': {key!r}"
            )
        if key in self._keys:
            raise ValueError(f"duplicate key {key!r} in one render; keys must be unique")
        self._keys.add(key)
        return f"key-{key}"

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
    ) -> Any:
        """Shared plumbing for every input element.

        Returns the input's current value: the value most recently sent by
        this session's browser (coerced server-side), or ``default`` before
        the first change.
        """
        element_id = self._element_id(key)
        current = self._session.inputs.get(element_id, default)
        props: dict[str, Any] = {"label": label, "value": current, **extra_props}
        _style_props(props, classes, style)
        node: Node = {"type": node_type, "id": element_id, "props": props}
        self._stack[-1].append(node)
        self._elements[element_id] = node_type
        self._handlers[element_id] = {"change": on_change} if on_change is not None else {}
        self._input_specs[element_id] = {"kind": node_type, **spec}
        return current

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
        header: list[str]
        body: list[list[Any]]
        if (
            rows
            and any(isinstance(row, dict) for row in rows)
            and not all(isinstance(row, dict) for row in rows)
        ):
            raise ValueError("table rows must not mix dict rows and list rows")
        if rows and all(isinstance(row, dict) for row in rows):
            dict_rows = [row for row in rows if isinstance(row, dict)]
            header = list(columns) if columns is not None else list(dict_rows[0].keys())
            body = [[_cell(row.get(column)) for column in header] for row in dict_rows]
        else:
            list_rows = [list(row) for row in rows]
            header = list(columns) if columns is not None else []
            width = max([len(header)] + [len(row) for row in list_rows])
            body = [
                [_cell(value) for value in row] + [""] * (width - len(row)) for row in list_rows
            ]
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
    ) -> None:
        """Add a button. ``on_click`` is a zero-argument callable that runs
        on the server when this session's user clicks the button.

        ``variant`` is ``primary`` (default), ``secondary`` or ``danger``.
        ``key`` pins the element's identity (see module docstring).
        A disabled button renders disabled and registers no handler.
        """
        if not callable(on_click):
            raise TypeError("on_click must be callable")
        if variant not in _BUTTON_VARIANTS:
            raise ValueError(f"button variant must be one of {_BUTTON_VARIANTS}: {variant!r}")
        props: dict[str, Any] = {"label": label}
        if variant != "primary":
            props["variant"] = variant
        if disabled:
            props["disabled"] = True
        _style_props(props, classes, style)
        if disabled:
            self._add_node("button", props, key=key)
        else:
            self._add_interactive("button", props, {"click": on_click}, key=key)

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
    ) -> str:
        """Add a dropdown and return the selected option.

        ``value`` defaults to the first option. Changes commit
        **immediately** when the user picks an option. The server rejects
        values that are not in ``options``.
        """
        if not options:
            raise ValueError("select options must be a non-empty list")
        if not all(isinstance(option, str) for option in options):
            raise TypeError("select options must be strings")
        default = value if value is not None else options[0]
        if default not in options:
            raise ValueError(f"select value {default!r} is not one of the options")
        current = self._session.inputs.get(self._peek_id(key), default)
        if current not in options:
            current = default
            self._session.inputs[self._peek_id(key)] = current
        result = self._add_input(
            "select",
            label,
            current,
            on_change,
            {"options": list(options)},
            {"options": list(options)},
            key=key,
            classes=classes,
            style=style,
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

        Changes commit **immediately** as the slider moves. The server
        clamps committed values into ``[min, max]``.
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

        Used by :meth:`select` to look up the stored value before adding
        the node (its default depends on the stored value's validity).
        """
        if key is not None:
            return f"key-{key}"
        return f"el-{self._next_index}"

    # -- render output --------------------------------------------------------

    def _build(
        self,
    ) -> tuple[
        Tree,
        dict[str, dict[str, EventHandler]],
        dict[str, str],
        dict[str, dict[str, Any]],
    ]:
        tree: Tree = {"type": "page", "children": self._nodes}
        return tree, self._handlers, self._elements, self._input_specs


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _cell(value: Any) -> Any:
    return value if _is_scalar(value) else str(value)


class App:
    """A Zolvane application: a title plus a set of registered pages."""

    def __init__(self, title: str = "Zolvane App", theme: str = "system") -> None:
        """``theme`` is the app's initial colour theme: ``"system"``
        (default — follow the visitor's ``prefers-color-scheme``),
        ``"light"`` or ``"dark"``. A visitor's own toggle choice (kept in
        ``localStorage``) overrides it after their first visit."""
        if theme not in _THEMES:
            raise ValueError(f"theme must be one of {_THEMES}: {theme!r}")
        self.title = title
        self.theme = theme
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
        tree, handlers, elements, input_specs = page._build()
        tree["theme"] = self.theme
        session.tree = tree
        session.handlers = handlers
        session.elements = elements
        session.input_specs = input_specs
        session.touch()
        return tree
