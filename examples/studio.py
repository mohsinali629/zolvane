"""Zolvane Studio — a visual builder that is itself a Zolvane app.

Run it with:

    zolvane run examples/studio.py
    zolvane desktop examples/studio.py     # same app, native window

then open http://127.0.0.1:8000. Click a component in the palette to add
it to the canvas, select it to edit its properties, watch the live
preview, and copy the generated Python into your own ``app.py``.

Phase 2 (ADR 0021) adds nested containers (card / row / column / grid)
and undo/redo to the M6 spike (ADR 0019). Studio is still an ordinary
Zolvane app using only the public API, no new runtime dependencies and
no frontend changes. Honest limits: click-to-add (no drag-and-drop),
fifteen component types, save/load by copying design JSON rather than
files on disk, and no handler editing beyond TODO stubs. Undo/redo are
buttons only — the public API has no keyboard-shortcut hook to bind
Ctrl+Z to, so Studio does not pretend otherwise.

The builder logic (add / move / indent / outdent / duplicate / delete /
property edits / undo history / code generation / JSON round-trip) is
plain functions over a tree of component dicts, kept separate from the
page builder so the test suite can exercise it directly
(``tests/unit/test_studio.py``). A design is::

    [{"uid": 1, "type": "card", "props": {"title": "Profile"},
      "children": [{"uid": 2, "type": "heading",
                    "props": {"text": "Welcome", "level": 1}}]}]

``uid`` is Studio-internal identity (canvas selection, preview element
keys); it is not exported. Everything in ``props`` maps to a real
``page.<component>(...)`` argument in the generated code; containers
carry a recursive ``children`` list.
"""

import ast
import copy
import hashlib
import json
import keyword
import re
from typing import Any

import zolvane as ui

# Studio's own branding (M4 one-change branding): a violet accent,
# distinct from the gallery's teal and the framework's default iris.
# The generated app carries the same accent, so what you preview is
# what you ship.
ACCENT = "#7c3aed"
app = ui.App(
    title="Zolvane Studio",
    theme="system",
    design=ui.Design(accent=ACCENT, radius="rounded"),
)

# ---------------------------------------------------------------------------
# Component catalogue
# ---------------------------------------------------------------------------
# Palette order is insertion order. ``defaults`` are the props a fresh
# component starts with; ``keyable`` marks the types whose page method
# accepts ``key=`` (display components — heading, text, metric, alert,
# divider — take no key in the frozen v1 API, so Studio does not offer
# one for them either).

CATALOGUE: dict[str, dict[str, Any]] = {
    "heading": {"label": "Heading", "defaults": {"text": "Heading", "level": 1}},
    "text": {"label": "Text", "defaults": {"text": "Some text."}},
    "button": {
        "label": "Button",
        "defaults": {"label": "Button", "variant": "primary", "key": "button"},
        "keyable": True,
    },
    "text_input": {
        "label": "Text input",
        "defaults": {"label": "Name", "placeholder": "", "key": "name"},
        "keyable": True,
    },
    "select": {
        "label": "Select",
        "defaults": {"label": "Choice", "options": ["One", "Two", "Three"], "key": "choice"},
        "keyable": True,
    },
    "checkbox": {
        "label": "Checkbox",
        "defaults": {"label": "Agree", "value": False, "key": "agree"},
        "keyable": True,
    },
    "switch": {
        "label": "Switch",
        "defaults": {"label": "Notifications", "value": False, "key": "notifications"},
        "keyable": True,
    },
    "radio_group": {
        "label": "Radio group",
        "defaults": {"label": "Plan", "options": ["Free", "Pro"], "key": "plan"},
        "keyable": True,
    },
    "metric": {
        "label": "Metric",
        "defaults": {"label": "Active users", "value": "1,024", "delta": ""},
    },
    "alert": {"label": "Alert", "defaults": {"message": "Something to know.", "variant": "info"}},
    "divider": {"label": "Divider", "defaults": {}},
    # Containers (phase 2): recursive ``children`` in the design model,
    # ``with page.card():`` blocks in the export. The container methods
    # accept no ``key=`` in the frozen v1 API, so none is offered.
    "card": {"label": "Card", "defaults": {"title": "Card"}, "container": True},
    "row": {"label": "Row", "defaults": {}, "container": True},
    "column": {"label": "Column", "defaults": {}, "container": True},
    "grid": {"label": "Grid", "defaults": {"columns": 2}, "container": True},
}

CONTAINER_TYPES = tuple(kind for kind, spec in CATALOGUE.items() if spec.get("container"))
# Nesting cap: deep enough for real layouts, shallow enough that the
# canvas stays readable and hostile JSON cannot recurse without bound.
MAX_DEPTH = 8

BUTTON_VARIANTS = ("primary", "secondary", "danger")
ALERT_VARIANTS = ("info", "success", "warning", "error")
# Types whose current value the generated code assigns to a variable.
INPUT_TYPES = ("text_input", "select", "checkbox", "switch", "radio_group")

_KEY_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")


# ---------------------------------------------------------------------------
# Builder logic (pure functions over the design list; unit-tested)
# ---------------------------------------------------------------------------


def iter_components(design: list[dict[str, Any]]) -> Any:
    """Every component in the tree, depth-first pre-order."""
    for comp in design:
        yield comp
        yield from iter_components(comp.get("children", []))


def count_components(design: list[dict[str, Any]]) -> int:
    """Total nodes in the tree (the 500 cap counts every node)."""
    return sum(1 for _ in iter_components(design))


def _locate(
    design: list[dict[str, Any]], uid: int
) -> tuple[list[dict[str, Any]], int, dict[str, Any] | None, int]:
    """``(parent_list, index, parent_comp_or_None, depth)`` for ``uid``.

    Depth is 1 at the top level. Raises ``KeyError`` if absent.
    """

    def search(
        nodes: list[dict[str, Any]], parent: dict[str, Any] | None, depth: int
    ) -> tuple[list[dict[str, Any]], int, dict[str, Any] | None, int] | None:
        for index, comp in enumerate(nodes):
            if comp["uid"] == uid:
                return nodes, index, parent, depth
            found = search(comp.get("children", []), comp, depth + 1)
            if found is not None:
                return found
        return None

    located = search(design, None, 1)
    if located is None:
        raise KeyError(f"no component with uid {uid}")
    return located


def find_component(design: list[dict[str, Any]], uid: int) -> dict[str, Any] | None:
    """The component with ``uid`` anywhere in the tree, or ``None``."""
    for comp in iter_components(design):
        if comp["uid"] == uid:
            return comp
    return None


def _subtree_height(comp: dict[str, Any]) -> int:
    children = comp.get("children", [])
    return 1 + max((_subtree_height(child) for child in children), default=0)


def _unique_key(design: list[dict[str, Any]], base: str, *, ignore_uid: int | None = None) -> str:
    """``base`` if free, else ``base-2``, ``base-3``, ... across the whole tree."""
    taken = {
        str(comp["props"].get("key", ""))
        for comp in iter_components(design)
        if comp["uid"] != ignore_uid and comp["props"].get("key")
    }
    if base not in taken:
        return base
    suffix = 2
    while f"{base}-{suffix}" in taken:
        suffix += 1
    return f"{base}-{suffix}"


def sanitize_key(raw: str, design: list[dict[str, Any]], uid: int) -> str:
    """Make a user-typed key safe to render and export.

    Keys must match ``[A-Za-z0-9][A-Za-z0-9_-]*`` and be unique in the
    whole design tree, or the preview render (and the generated app)
    would raise on duplicate/invalid keys. Rather than reject the
    edit, Studio repairs it: invalid characters become ``-``, repeats
    collapse, and a clash gets a numeric suffix. An empty key stays
    empty, meaning "no key — positional identity".
    """
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", raw.strip())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-_")
    if not cleaned:
        return ""
    if not _KEY_OK.match(cleaned):  # defensive; the substitutions above cover it
        cleaned = f"key-{cleaned}"
    return _unique_key(design, cleaned, ignore_uid=uid)


def parse_options(text: str) -> list[str]:
    """Parse the comma-separated options editor field.

    Whitespace is trimmed, empties dropped, duplicates removed keeping
    first occurrence. ``select``/``radio_group`` require at least one
    option, so an all-empty field falls back to ``["Option 1"]``
    instead of breaking the preview.
    """
    options: list[str] = []
    for part in text.split(","):
        option = part.strip()
        if option and option not in options:
            options.append(option)
    return options or ["Option 1"]


def new_component(kind: str, uid: int, design: list[dict[str, Any]]) -> dict[str, Any]:
    """A fresh component of ``kind`` with catalogue defaults.

    The default key is uniquified against the whole ``design`` tree so
    adding two buttons never creates a duplicate-key design.
    Containers start with an empty ``children`` list.
    """
    props = copy.deepcopy(CATALOGUE[kind]["defaults"])
    if props.get("key"):
        props["key"] = _unique_key(design, str(props["key"]))
    comp: dict[str, Any] = {"uid": uid, "type": kind, "props": props}
    if CATALOGUE[kind].get("container"):
        comp["children"] = []
    return comp


def add_target_uid(design: list[dict[str, Any]], selected: int | None) -> int | None:
    """Where a palette click lands, given the current selection.

    A selected container receives the new component as its last child;
    a selected leaf adds a sibling inside its parent container (so
    building inside a card does not mean re-selecting the card between
    every add); anything else adds at the top level (``None``). The
    palette states the current target in words, and a switch forces
    top-level adds.
    """
    if selected is None:
        return None
    try:
        _nodes, _index, parent, _depth = _locate(design, selected)
    except KeyError:
        return None
    comp = find_component(design, selected)
    if comp is not None and comp["type"] in CONTAINER_TYPES:
        return selected
    return int(parent["uid"]) if parent is not None else None


def add_component(
    design: list[dict[str, Any]], kind: str, uid: int, parent_uid: int | None = None
) -> int:
    """Append a component (into ``parent_uid``'s children if given).

    Returns its uid (the new selection). Raises ``ValueError`` if the
    parent is not a container or the add would exceed ``MAX_DEPTH``.
    """
    if parent_uid is None:
        design.append(new_component(kind, uid, design))
        return uid
    _nodes, _index, _parent, depth = _locate(design, parent_uid)
    parent = find_component(design, parent_uid)
    if parent is None or parent["type"] not in CONTAINER_TYPES:
        raise ValueError(f"component {parent_uid} cannot hold children")
    if depth + 1 > MAX_DEPTH:
        raise ValueError(f"nesting is capped at {MAX_DEPTH} levels")
    parent.setdefault("children", []).append(new_component(kind, uid, design))
    return uid


def move_component(design: list[dict[str, Any]], uid: int, delta: int) -> bool:
    """Move a component one step up (``delta=-1``) or down (``+1``)
    within its parent list. Returns ``False`` at the ends."""
    nodes, index, _parent, _depth = _locate(design, uid)
    target = index + delta
    if not 0 <= target < len(nodes):
        return False
    nodes[index], nodes[target] = nodes[target], nodes[index]
    return True


def can_indent(design: list[dict[str, Any]], uid: int) -> bool:
    """True if indenting would move ``uid`` into a previous sibling
    container without exceeding ``MAX_DEPTH`` (subtree included)."""
    nodes, index, _parent, depth = _locate(design, uid)
    if index == 0 or nodes[index - 1]["type"] not in CONTAINER_TYPES:
        return False
    return depth + _subtree_height(nodes[index]) <= MAX_DEPTH


def indent_component(design: list[dict[str, Any]], uid: int) -> bool:
    """Move a component into the container directly above it, as that
    container's last child. Returns ``False`` when not possible."""
    if not can_indent(design, uid):
        return False
    nodes, index, _parent, _depth = _locate(design, uid)
    comp = nodes.pop(index)
    nodes[index - 1].setdefault("children", []).append(comp)
    return True


def outdent_component(design: list[dict[str, Any]], uid: int) -> bool:
    """Move a component out of its container, landing directly after
    the container in the grandparent list. ``False`` at top level."""
    nodes, index, parent, _depth = _locate(design, uid)
    if parent is None:
        return False
    comp = nodes.pop(index)
    grandparent_nodes, parent_index, _gp, _d = _locate(design, int(parent["uid"]))
    grandparent_nodes.insert(parent_index + 1, comp)
    return True


def duplicate_component(design: list[dict[str, Any]], uid: int, new_uid: int) -> int:
    """Copy a component (subtree included) directly below itself.

    Returns the copy's uid. Descendants get fresh uids allocated
    sequentially from ``new_uid`` in pre-order, so the caller must
    advance its uid counter by the subtree size. Every key in the
    copied subtree is uniquified against the whole tree (``go`` ->
    ``go-copy`` -> ``go-copy-2``) so the design stays renderable.
    """
    nodes, index, _parent, _depth = _locate(design, uid)
    clone = copy.deepcopy(nodes[index])
    next_uid = new_uid
    for comp in iter_components([clone]):
        comp["uid"] = next_uid
        next_uid += 1
    # Uniquify keys against the design plus keys already fixed in the
    # clone, so two identical keys inside one subtree cannot collide.
    fixed: list[dict[str, Any]] = []
    for comp in iter_components([clone]):
        if comp["props"].get("key"):
            base = f"{comp['props']['key']}-copy"
            comp["props"]["key"] = _unique_key(design + fixed, base)
        fixed.append(comp)
    nodes.insert(index + 1, clone)
    return new_uid


def delete_component(design: list[dict[str, Any]], uid: int) -> int | None:
    """Remove a component (subtree included); returns next selection.

    Selection lands on the sibling that took the deleted one's place,
    else the previous sibling, else the parent container, else
    nothing.
    """
    nodes, index, parent, _depth = _locate(design, uid)
    del nodes[index]
    if nodes:
        return int(nodes[min(index, len(nodes) - 1)]["uid"])
    return int(parent["uid"]) if parent is not None else None


def update_prop(design: list[dict[str, Any]], uid: int, prop: str, value: Any) -> None:
    """Set one property on one component (the property editor's write path)."""
    comp = find_component(design, uid)
    if comp is None:
        raise KeyError(f"no component with uid {uid}")
    comp["props"][prop] = value


def component_summary(comp: dict[str, Any]) -> str:
    """One-line canvas label, e.g. ``Button — Say hello``."""
    name = CATALOGUE[comp["type"]]["label"]
    props = comp["props"]
    detail = str(
        props.get("label") or props.get("text") or props.get("message") or props.get("title") or ""
    ).strip()
    if comp["type"] == "grid":
        detail = f"{props.get('columns', 2)} columns"
    if not detail:
        return name
    if len(detail) > 32:
        detail = detail[:31].rstrip() + "…"
    return f"{name} — {detail}"


def flatten_canvas(design: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int]]:
    """``(component, depth)`` pairs in canvas display order (pre-order,
    depth 0 at the top level) for the indented canvas list."""
    rows: list[tuple[dict[str, Any], int]] = []

    def walk(nodes: list[dict[str, Any]], depth: int) -> None:
        for comp in nodes:
            rows.append((comp, depth))
            walk(comp.get("children", []), depth + 1)

    walk(design, 0)
    return rows


# ---------------------------------------------------------------------------
# Undo / redo history
# ---------------------------------------------------------------------------
# Snapshots of (design, selection), deep-copied. The page records the
# state *before* each mutation that actually changes the design;
# undo/redo swap the current state with the top of the other stack.
# Selection is restored from the snapshot when that component still
# exists in the restored design, else cleared — never left pointing
# at a component that is not there.

HISTORY_LIMIT = 50


def new_history() -> dict[str, list[Any]]:
    return {"undo": [], "redo": []}


def _snapshot(design: list[dict[str, Any]], selected: int | None) -> dict[str, Any]:
    return {"design": copy.deepcopy(design), "selected": selected}


def record_history(
    history: dict[str, list[Any]], design: list[dict[str, Any]], selected: int | None
) -> None:
    """Record the pre-mutation state; a new mutation clears redo."""
    history["undo"].append(_snapshot(design, selected))
    del history["undo"][:-HISTORY_LIMIT]  # oldest dropped past the cap
    history["redo"] = []


def _restore(
    history: dict[str, list[Any]],
    design: list[dict[str, Any]],
    selected: int | None,
    *,
    source: str,
    destination: str,
) -> tuple[list[dict[str, Any]], int | None] | None:
    if not history[source]:
        return None
    history[destination].append(_snapshot(design, selected))
    del history[destination][:-HISTORY_LIMIT]
    snapshot = history[source].pop()
    restored: list[dict[str, Any]] = snapshot["design"]
    restored_selected = snapshot["selected"]
    if restored_selected is not None and find_component(restored, restored_selected) is None:
        restored_selected = None
    return restored, restored_selected


def undo_history(
    history: dict[str, list[Any]], design: list[dict[str, Any]], selected: int | None
) -> tuple[list[dict[str, Any]], int | None] | None:
    """Step back one mutation, or ``None`` if there is nothing to undo."""
    return _restore(history, design, selected, source="undo", destination="redo")


def redo_history(
    history: dict[str, list[Any]], design: list[dict[str, Any]], selected: int | None
) -> tuple[list[dict[str, Any]], int | None] | None:
    """Re-apply one undone mutation, or ``None`` if redo is empty."""
    return _restore(history, design, selected, source="redo", destination="undo")


def default_design() -> list[dict[str, Any]]:
    """The starter design a fresh Studio session opens with."""
    design: list[dict[str, Any]] = []
    add_component(design, "heading", 1)
    update_prop(design, 1, "text", "Welcome")
    add_component(design, "text", 2)
    update_prop(design, 2, "text", "Design a page in Studio, then export the Python.")
    add_component(design, "text_input", 3)
    update_prop(design, 3, "label", "Your name")
    update_prop(design, 3, "placeholder", "e.g. Ada")
    add_component(design, "button", 4)
    update_prop(design, 4, "label", "Say hello")
    update_prop(design, 4, "key", "say-hello")
    return design


# ---------------------------------------------------------------------------
# Code generation
# ---------------------------------------------------------------------------


def _literal(value: str | list[str]) -> str:
    """A double-quoted, fully escaped Python literal for a user string.

    JSON string escaping is a subset of Python's, so
    ``json.dumps(..., ensure_ascii=False)`` produces a valid Python
    literal for *any* input — quotes, triple-quotes, backslashes,
    newlines, f-string braces, code-looking text, unicode/RTL — while
    keeping the generated code in the project's double-quote style
    (ruff-format clean). Hostile strings stay inert literals.
    """
    if isinstance(value, list):
        return "[" + ", ".join(_literal(item) for item in value) + "]"
    # Quote choice mirrors ruff format (fewest escapes, double on a
    # tie) so the export is format-clean even for quote-heavy labels.
    if '"' in value and value.count("'") < value.count('"'):
        return repr(value)
    return json.dumps(value, ensure_ascii=False)


def _call(name: str, args: list[str], *, assign: str | None = None, indent: int = 1) -> str:
    """Format one ``page.<name>(...)`` line, wrapping long calls.

    ``indent`` is the nesting level inside ``home()`` (1 = top level);
    continuation lines indent one further level, matching ruff format.
    """
    pad = "    " * indent
    prefix = f"{pad}{assign} = page.{name}(" if assign else f"{pad}page.{name}("
    one_line = prefix + ", ".join(args) + ")"
    if len(one_line) <= 100:
        return one_line
    lines = [prefix]
    for arg in args:
        if len(f"{pad}    {arg},") <= 100:
            lines.append(f"{pad}    {arg},")
            continue
        # A single long literal (deep nesting makes these likelier):
        # split it so the export stays within the line limit and
        # ruff-clean. Strings become implicit concatenation of chunks
        # (same value, inert either way); lists go one item per line.
        try:
            value = ast.literal_eval(arg)
        except (SyntaxError, ValueError):
            value = None
        if isinstance(value, str) and len(value) > 40:
            lines.append(f"{pad}    (")
            for start in range(0, len(value), 40):
                lines.append(f"{pad}        {_literal(value[start : start + 40])}")
            lines.append(f"{pad}    ),")
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            lines.append(f"{pad}    [")
            lines.extend(f"{pad}        {_literal(item)}," for item in value)
            lines.append(f"{pad}    ],")
        else:
            lines.append(f"{pad}    {arg},")
    lines.append(f"{pad})")
    return "\n".join(lines)


def _identifier(raw: str, fallback: str) -> str:
    """A valid Python identifier derived from arbitrary user text.

    Keys are already key-shaped, but they can still start with a digit
    (``123go``) or be a Python keyword (``class``); labels can be
    anything at all (``Save!``). Non-identifier characters become
    ``_``, a leading digit gets a ``value_`` prefix, and a keyword
    gets a trailing ``_`` — the generated code always parses.
    """
    candidate = re.sub(r"\W", "_", raw.replace("-", "_"), flags=re.ASCII).strip("_")
    if not candidate:
        candidate = fallback
    if candidate[0].isdigit():
        candidate = f"value_{candidate}"
    if keyword.iskeyword(candidate):
        candidate = f"{candidate}_"
    return candidate


def _unique_name(candidate: str, used: set[str]) -> str:
    """``candidate`` if free, else ``candidate_2``, ``candidate_3``, ...

    Case-sensitive, like Python: keys ``Save`` and ``save`` are
    different variables, while ``my-key`` and ``my_key`` collide and
    the second becomes ``my_key_2`` instead of silently rebinding.
    """
    name = candidate
    suffix = 2
    while name in used:
        name = f"{candidate}_{suffix}"
        suffix += 1
    used.add(name)
    return name


def _variable_name(key: str, used: set[str]) -> str | None:
    """Variable an input's value is assigned to, derived from its key.

    Underscore-prefixed (``_name``): the value is intentionally unused
    until the developer wires it up, and the prefix says so — it also
    keeps the generated code ruff-clean (no F841) without ``noqa``.
    No key, no variable: positional inputs are not assigned.
    """
    if not key:
        return None
    return "_" + _unique_name(_identifier(key, "value"), used)


def _component_code(
    comp: dict[str, Any], used_vars: set[str], used_handlers: set[str], indent: int = 1
) -> str:
    """The generated ``page.…`` call for one component.

    Every user string goes through :func:`_literal` — quotes, backslashes and
    newlines in labels cannot break (or inject into) the generated
    code. Non-default props only: the export reads like hand-written
    Zolvane, not a dump of the design dict.
    """
    kind = comp["type"]
    props = comp["props"]
    key = str(props.get("key", ""))
    key_arg = [f"key={_literal(key)}"] if key else []

    if kind in CONTAINER_TYPES:
        if kind == "card":
            title = str(props.get("title", ""))
            header_args = [_literal(title)] if title else []
        elif kind == "grid":
            columns = int(props.get("columns", 2))
            header_args = [f"columns={columns}"] if columns != 2 else []
        else:  # row / column take no positional arguments
            header_args = []
        pad = "    " * indent
        header = f"{pad}with page.{kind}({', '.join(header_args)}):"
        children = comp.get("children", [])
        if not children:
            return f"{header}\n{pad}    pass"
        return "\n".join(
            [
                header,
                _components_code(children, used_vars, used_handlers, indent + 1, in_block=True),
            ]
        )

    if kind == "heading":
        args = [_literal(str(props.get("text", "")))]
        if int(props.get("level", 1)) != 1:
            args.append(f"level={int(props['level'])}")
        return _call("heading", args, indent=indent)
    if kind == "text":
        return _call("text", [_literal(str(props.get("text", "")))], indent=indent)
    if kind == "divider":
        return _call("divider", [], indent=indent)
    if kind == "button":
        label = str(props.get("label", "Button"))
        # An honest TODO stub, not fake-working behaviour: a named
        # handler the developer replaces, whose toast says exactly
        # that it is not wired up yet.
        handler = _unique_name(f"on_{_identifier(key or label, 'button')}_click", used_handlers)
        pad = "    " * indent
        stub = [
            f"{pad}def {handler}() -> None:",
            f"{pad}    # TODO: replace with your handler logic.",
            f"{pad}    page.toast({_literal(label + ' clicked — handler not wired up yet')})",
            "",
        ]
        args = [_literal(label), f"on_click={handler}"]
        if props.get("variant", "primary") != "primary":
            args.append(f"variant={_literal(str(props['variant']))}")
        return "\n".join([*stub, _call("button", [*args, *key_arg], indent=indent)])
    if kind == "metric":
        args = [_literal(str(props.get("label", ""))), _literal(str(props.get("value", "")))]
        if props.get("delta"):
            args.append(f"delta={_literal(str(props['delta']))}")
        return _call("metric", args, indent=indent)
    if kind == "alert":
        args = [_literal(str(props.get("message", "")))]
        if props.get("variant", "info") != "info":
            args.append(f"variant={_literal(str(props['variant']))}")
        return _call("alert", args, indent=indent)

    # Inputs: assign the current value to a variable named after the key.
    assign = _variable_name(key, used_vars) if kind in INPUT_TYPES else None
    if kind == "text_input":
        args = [_literal(str(props.get("label", "")))]
        if props.get("placeholder"):
            args.append(f"placeholder={_literal(str(props['placeholder']))}")
        return _call("text_input", [*args, *key_arg], assign=assign, indent=indent)
    if kind in ("select", "radio_group"):
        options = [str(option) for option in props.get("options", [])] or ["Option 1"]
        args = [_literal(str(props.get("label", ""))), _literal(options)]
        return _call(kind, [*args, *key_arg], assign=assign, indent=indent)
    # checkbox / switch
    args = [_literal(str(props.get("label", "")))]
    if props.get("value"):
        args.append("value=True")
    return _call(kind, [*args, *key_arg], assign=assign, indent=indent)


def _components_code(
    design: list[dict[str, Any]],
    used_vars: set[str],
    used_handlers: set[str],
    indent: int,
    *,
    in_block: bool = False,
) -> str:
    """Generated code for a list of sibling components at ``indent``."""
    blocks = [_component_code(comp, used_vars, used_handlers, indent) for comp in design]
    lines: list[str] = []
    for block in blocks:
        # A handler stub is a nested def: ruff format wants a blank
        # line before it — even as the first statement inside a
        # ``with`` block, though not as the first statement of home().
        if (lines or in_block) and block.lstrip().startswith("def "):
            lines.append("")
        lines.append(block)
    return "\n".join(lines)


def generate_code(
    design: list[dict[str, Any]], *, title: str = "My App", accent: str = ACCENT
) -> str:
    """Generate a complete, runnable Zolvane app from a design.

    The output is real code, not a sketch: the test suite execs it,
    builds its tree, and checks it against the preview node-for-node.
    Input values land in underscore variables named after their keys
    (``_name`` — rename to use); button handlers are TODO stubs.
    Export is deterministic: the same design always generates
    byte-identical code.
    """
    used_vars: set[str] = set()
    used_handlers: set[str] = set()
    body = [_components_code(design, used_vars, used_handlers, 1)] if design else []
    if not body:
        # Identical to the preview's empty state, so even an empty
        # design round-trips preview -> export -> tree exactly.
        body = [
            "    page.empty_state(",
            '        "Nothing here yet.",',
            '        description="Add a component from the palette and it appears here, live.",',
            "    )",
        ]
    app_line = (
        f"app = ui.App(title={_literal(title)}, "
        f'design=ui.Design(accent={_literal(accent)}, radius="rounded"))'
    )
    if len(app_line) > 100:
        app_lines = [
            "app = ui.App(",
            f"    title={_literal(title)},",
            f'    design=ui.Design(accent={_literal(accent)}, radius="rounded"),',
            ")",
        ]
    else:
        app_lines = [app_line]
    lines = [
        '"""Generated by Zolvane Studio — edit freely.',
        "",
        "Input values are assigned to underscore variables named after",
        "their keys (rename to use them); button handlers are TODO stubs.",
        '"""',
        "",
        "import zolvane as ui",
        "",
        *app_lines,
        "",
        "",
        '@app.page("/")',
        "def home(page: ui.Page) -> None:",
        *body,
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Design JSON (save / load by copy-paste)
# ---------------------------------------------------------------------------

MAX_COMPONENTS = 500


def _component_to_json(comp: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {"type": comp["type"], "props": comp["props"]}
    if comp["type"] in CONTAINER_TYPES:
        entry["children"] = [_component_to_json(child) for child in comp.get("children", [])]
    return entry


def design_to_json(design: list[dict[str, Any]]) -> str:
    """Serialise a design for copy-paste saving (uids are not exported).

    Version 2 is the recursive format (containers carry ``children``);
    version 1 flat designs still load.
    """
    payload = {"version": 2, "components": [_component_to_json(comp) for comp in design]}
    return json.dumps(payload, indent=2)


def _clean_props(kind: str, raw: Any) -> dict[str, Any]:
    """Validate/coerce one component's props against the catalogue.

    Unknown props are dropped, missing ones take catalogue defaults,
    wrong-typed ones raise — a pasted design either loads as a
    renderable design or fails with a readable reason.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"{kind}: props must be an object")
    props = copy.deepcopy(CATALOGUE[kind]["defaults"])
    for prop, default in list(props.items()):
        if prop not in raw:
            continue
        value = raw[prop]
        if prop == "options":
            if not isinstance(value, list) or not all(isinstance(o, str) for o in value):
                raise ValueError(f"{kind}: options must be a list of strings")
            props[prop] = parse_options(", ".join(value))
        elif prop == "level":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError("heading: level must be 1, 2 or 3")
            props[prop] = min(3, max(1, value))
        elif prop == "columns":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError("grid: columns must be an int between 1 and 6")
            props[prop] = min(6, max(1, value))
        elif prop == "variant":
            allowed = BUTTON_VARIANTS if kind == "button" else ALERT_VARIANTS
            if value not in allowed:
                raise ValueError(f"{kind}: variant must be one of {allowed}")
            props[prop] = value
        elif isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError(f"{kind}: {prop} must be true or false")
            props[prop] = value
        elif isinstance(default, str):
            if not isinstance(value, str):
                raise ValueError(f"{kind}: {prop} must be a string")
            props[prop] = value
    return props


def design_from_json(text: str) -> list[dict[str, Any]]:
    """Parse design JSON back into a design, or raise ``ValueError``.

    Accepts version 2 (recursive containers) and version 1 (the flat
    spike format). Uids are reassigned in pre-order; keys are
    sanitised and uniquified across the whole tree, so a hand-edited
    design cannot load into an unrenderable state. The total node
    count is capped at ``MAX_COMPONENTS`` and nesting at
    ``MAX_DEPTH``; unknown types, wrong-typed props and children on a
    non-container are rejected with readable errors.
    """
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"not valid JSON: {error.msg}") from error
    if isinstance(payload, dict) and payload.get("version", 1) not in (1, 2):
        raise ValueError(f"unsupported design version {payload.get('version')!r} (expected 1 or 2)")
    components = payload.get("components") if isinstance(payload, dict) else payload
    if not isinstance(components, list):
        raise ValueError('expected {"version": 2, "components": [...]}')

    design: list[dict[str, Any]] = []
    counter = {"uid": 0, "total": 0}

    def load_level(entries: list[Any], depth: int, into: list[dict[str, Any]]) -> None:
        for entry in entries:
            # Depth is checked per entry, not per level: an empty
            # container at MAX_DEPTH has no children to load, so its
            # (empty) child list must not trip the cap — otherwise a
            # design built at exactly MAX_DEPTH could not round-trip.
            if depth > MAX_DEPTH:
                raise ValueError(f"design nests deeper than {MAX_DEPTH} levels")
            counter["total"] += 1
            if counter["total"] > MAX_COMPONENTS:
                raise ValueError(f"design has more than {MAX_COMPONENTS} components")
            if not isinstance(entry, dict) or entry.get("type") not in CATALOGUE:
                bad_type = entry.get("type") if isinstance(entry, dict) else entry
                raise ValueError(f"component {counter['total']}: unknown type {bad_type!r}")
            kind = str(entry["type"])
            counter["uid"] += 1
            comp: dict[str, Any] = {
                "uid": counter["uid"],
                "type": kind,
                "props": _clean_props(kind, entry.get("props", {})),
            }
            children = entry.get("children", [])
            if kind in CONTAINER_TYPES:
                if not isinstance(children, list):
                    raise ValueError(f"{kind}: children must be a list")
                comp["children"] = []
            elif children:
                raise ValueError(f"{kind}: only containers can have children")
            # Place before recursing/sanitising so key repair sees the
            # whole partial tree (ancestors and earlier siblings).
            into.append(comp)
            if comp["props"].get("key"):
                comp["props"]["key"] = sanitize_key(str(comp["props"]["key"]), design, comp["uid"])
            if kind in CONTAINER_TYPES and children:
                load_level(children, depth + 1, comp["children"])

    load_level(components, 1, design)
    return design


# ---------------------------------------------------------------------------
# The Studio page (dogfood: only the public API)
# ---------------------------------------------------------------------------


def _digest(text: str) -> str:
    """Short content hash — used to re-key read-only text areas.

    A textarea's stored value wins over its ``value=`` prop, so the
    export/save areas key themselves by content: new content is a new
    element showing the fresh text, never a stale edit.
    """
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def _render_preview(page: ui.Page, design: list[dict[str, Any]]) -> None:
    """Render the design as real components with inert handlers.

    Preview element keys derive from the component uid, not the
    designed key: preview identity stays stable while properties are
    edited, and a designed key can never collide with Studio's own
    chrome. Buttons toast instead of acting — the preview is for
    looking, the exported code is for running.
    """
    if not design:
        page.empty_state(
            "Nothing here yet.",
            description="Add a component from the palette and it appears here, live.",
        )
        return
    for comp in design:
        _render_preview_component(page, comp)


def _render_preview_component(page: ui.Page, comp: dict[str, Any]) -> None:
    kind = comp["type"]
    props = comp["props"]
    preview_key = f"preview-{comp['uid']}"
    if kind == "heading":
        page.heading(str(props.get("text", "")), level=int(props.get("level", 1)))
    elif kind == "text":
        page.text(str(props.get("text", "")))
    elif kind == "divider":
        page.divider()
    elif kind == "button":
        label = str(props.get("label", "Button"))
        page.button(
            label,
            on_click=lambda: page.toast("Preview only — wire this handler in your code."),
            variant=str(props.get("variant", "primary")),
            key=preview_key,
        )
    elif kind == "text_input":
        page.text_input(
            str(props.get("label", "")),
            placeholder=str(props["placeholder"]) if props.get("placeholder") else None,
            key=preview_key,
        )
    elif kind == "select":
        options = [str(option) for option in props.get("options", [])] or ["Option 1"]
        page.select(str(props.get("label", "")), options, key=preview_key)
    elif kind == "radio_group":
        options = [str(option) for option in props.get("options", [])] or ["Option 1"]
        page.radio_group(str(props.get("label", "")), options, key=preview_key)
    elif kind == "checkbox":
        page.checkbox(str(props.get("label", "")), value=bool(props.get("value")), key=preview_key)
    elif kind == "switch":
        page.switch(str(props.get("label", "")), value=bool(props.get("value")), key=preview_key)
    elif kind == "metric":
        page.metric(
            str(props.get("label", "")),
            str(props.get("value", "")),
            delta=str(props["delta"]) if props.get("delta") else None,
        )
    elif kind == "alert":
        page.alert(str(props.get("message", "")), variant=str(props.get("variant", "info")))
    elif kind in CONTAINER_TYPES:
        # Nested `with` (not combined): the container node is
        # created when the method is called, so children must be
        # rendered after entering it. Title/columns mirror the
        # export exactly, so preview and export trees match.
        if kind == "card":
            title = str(props.get("title", ""))
            with page.card(title=title if title else None):
                for child in comp.get("children", []):
                    _render_preview_component(page, child)
        elif kind == "grid":
            with page.grid(columns=int(props.get("columns", 2))):
                for child in comp.get("children", []):
                    _render_preview_component(page, child)
        elif kind == "row":
            with page.row():
                for child in comp.get("children", []):
                    _render_preview_component(page, child)
        else:  # column
            with page.column():
                for child in comp.get("children", []):
                    _render_preview_component(page, child)


@app.page("/")
def studio(page: ui.Page) -> None:
    state = page.state
    if "design" not in state:
        state["design"] = default_design()
        state["selected"] = 1
        state["next_uid"] = 5
        state["app_title"] = "My App"
        state["json_draft"] = ""
        state["field_revision"] = 0
    state.setdefault("history", new_history())
    state.setdefault("add_to_top", False)
    design: list[dict[str, Any]] = state["design"]
    selected: int | None = state["selected"]
    history: dict[str, list[Any]] = state["history"]

    def take_uid() -> int:
        uid = int(state["next_uid"])
        state["next_uid"] = uid + 1
        return uid

    def commit(mutate: Any) -> None:
        """Run a canvas mutation, recording undo history if it changed
        the design. No-op mutations (move at an end, indent with no
        container above) record nothing and keep redo intact."""
        before = copy.deepcopy(state["design"])
        before_selected = state["selected"]
        mutate()
        if state["design"] != before:
            record_history(history, before, before_selected)

    page.heading("Zolvane Studio")
    page.text(
        "A visual builder built with Zolvane itself. Click a component to "
        "add it, select it on the canvas to edit its properties, nest "
        "components inside cards, rows, columns and grids, undo or redo "
        "any canvas change, and copy the generated Python when the "
        "preview looks right. Limits: click-to-add (no drag-and-drop "
        "yet) and no handler editing beyond TODO stubs."
    )

    # Nested `with` throughout (not SIM117's combined form): a container's
    # node is created when the method is *called*, so inner containers
    # must be called after the outer one is entered.
    with page.grid(columns=2):
        with page.column():  # noqa: SIM117
            with page.card(title="Palette"):  # noqa: SIM117
                target_uid = None if state["add_to_top"] else add_target_uid(design, selected)
                target = find_component(design, target_uid) if target_uid else None
                page.text(
                    "Palette adds into: " + (component_summary(target) if target else "top level")
                )

                def apply_add_to_top() -> None:
                    state["add_to_top"] = bool(add_to_top_value)

                add_to_top_value = page.switch(
                    "Always add at top level",
                    value=bool(state["add_to_top"]),
                    key="palette-add-to-top",
                    on_change=apply_add_to_top,
                )
                with page.grid(columns=2):  # noqa: SIM117
                    for kind, spec in CATALOGUE.items():

                        def add(kind: str = kind, target_uid: int | None = target_uid) -> None:
                            def mutate() -> None:
                                try:
                                    state["selected"] = add_component(
                                        design, kind, take_uid(), parent_uid=target_uid
                                    )
                                except ValueError as error:
                                    page.toast(str(error), variant="error")

                            commit(mutate)

                        page.button(
                            f"+ {spec['label']}",
                            on_click=add,
                            variant="secondary",
                            key=f"palette-{kind}",
                        )
            with page.card(title="Canvas"):
                if not design:
                    page.text("Canvas is empty — add a component from the palette.")
                for comp, depth in flatten_canvas(design):
                    uid = int(comp["uid"])

                    def select(uid: int = uid) -> None:
                        state["selected"] = uid

                    page.button(
                        "↳ " * depth + component_summary(comp),
                        on_click=select,
                        variant="secondary",
                        selected=uid == selected,
                        key=f"canvas-{uid}",
                    )
                # One action row for the selected component, not four
                # buttons per row: accessible names stay unique
                # ("Move up" once, not once per component), the row is
                # a stable keyboard target, and focus survives delete
                # because the buttons themselves never unmount.
                if selected is not None and find_component(design, selected) is not None:
                    siblings, selected_index, parent, _depth = _locate(design, selected)
                    sibling_count = len(siblings)
                    has_parent = parent is not None
                    indentable = can_indent(design, selected)
                else:
                    selected_index, sibling_count = None, 0
                    has_parent = indentable = False

                def move_selected(delta: int) -> None:
                    if selected is not None:
                        commit(lambda: move_component(design, selected, delta))

                def indent_selected() -> None:
                    if selected is not None:
                        commit(lambda: indent_component(design, selected))

                def outdent_selected() -> None:
                    if selected is not None:
                        commit(lambda: outdent_component(design, selected))

                def duplicate_selected() -> None:
                    if selected is None:
                        return
                    current = find_component(design, selected)
                    if current is None:
                        return
                    # Reserve a uid block for the whole subtree.
                    first_uid = int(state["next_uid"])
                    state["next_uid"] = first_uid + count_components([current])

                    def mutate() -> None:
                        state["selected"] = duplicate_component(design, selected, first_uid)

                    commit(mutate)

                def delete_selected() -> None:
                    if selected is not None:

                        def mutate() -> None:
                            state["selected"] = delete_component(design, selected)

                        commit(mutate)

                def apply_history(result: Any) -> None:
                    if result is None:
                        return
                    state["design"], state["selected"] = result
                    # A restored design may carry uids past the counter
                    # (e.g. undoing a load of a smaller design); never
                    # hand out a uid that is already on the canvas.
                    highest = max(
                        (int(c["uid"]) for c in iter_components(state["design"])), default=0
                    )
                    state["next_uid"] = max(int(state["next_uid"]), highest + 1)

                def undo() -> None:
                    apply_history(undo_history(history, design, selected))

                def redo() -> None:
                    apply_history(redo_history(history, design, selected))

                with page.row():
                    page.button(
                        "Move up",
                        on_click=lambda: move_selected(-1),
                        variant="secondary",
                        disabled=selected_index is None or selected_index == 0,
                        key="canvas-move-up",
                    )
                    page.button(
                        "Move down",
                        on_click=lambda: move_selected(1),
                        variant="secondary",
                        disabled=selected_index is None or selected_index == sibling_count - 1,
                        key="canvas-move-down",
                    )
                    page.button(
                        "Indent",
                        on_click=indent_selected,
                        variant="secondary",
                        disabled=not indentable,
                        key="canvas-indent",
                    )
                    page.button(
                        "Outdent",
                        on_click=outdent_selected,
                        variant="secondary",
                        disabled=not has_parent,
                        key="canvas-outdent",
                    )
                    page.button(
                        "Duplicate",
                        on_click=duplicate_selected,
                        variant="secondary",
                        disabled=selected is None,
                        key="canvas-duplicate",
                    )
                    page.button(
                        "Delete",
                        on_click=delete_selected,
                        variant="danger",
                        disabled=selected is None,
                        key="canvas-delete",
                    )
                with page.row():
                    page.button(
                        "Undo",
                        on_click=undo,
                        variant="secondary",
                        disabled=not history["undo"],
                        key="canvas-undo",
                    )
                    page.button(
                        "Redo",
                        on_click=redo,
                        variant="secondary",
                        disabled=not history["redo"],
                        key="canvas-redo",
                    )

        with page.column():  # noqa: SIM117
            with page.card(title="Properties"):
                current = find_component(design, selected) if selected is not None else None
                if current is None:
                    page.text("Select a component on the canvas to edit its properties.")
                else:
                    _property_editor(page, state, design, current, commit)
            with page.card(title="Live preview"):
                _render_preview(page, design)

    with page.card(title="Export Python"):

        def apply_title() -> None:
            state["app_title"] = title_value

        title_value = page.text_input(
            "App title",
            value=str(state["app_title"]),
            key="app-title",
            on_change=apply_title,
        )
        code = generate_code(design, title=str(state["app_title"]) or "My App")
        page.textarea(
            "Generated Python — copy into app.py, then: zolvane run app.py",
            value=code,
            key=f"export-{_digest(code)}",
        )

    with page.card(title="Save / load design (JSON)"):
        saved = design_to_json(design)
        page.textarea(
            "Copy this JSON to save your design",
            value=saved,
            key=f"save-json-{_digest(saved)}",
        )

        def remember_draft() -> None:
            state["json_draft"] = draft_value

        draft_value = page.textarea(
            "Paste design JSON here to load it",
            value="",
            key="load-json",
            on_change=remember_draft,
        )

        def load_design() -> None:
            draft = str(state.get("json_draft", "")).strip()
            if not draft:
                page.toast("Paste design JSON first, then load.", variant="error")
                return
            try:
                loaded = design_from_json(draft)
            except ValueError as error:
                page.toast(f"Could not load design: {error}", variant="error")
                return

            def apply_loaded() -> None:
                state["design"] = loaded
                state["selected"] = loaded[0]["uid"] if loaded else None

            commit(apply_loaded)
            state["next_uid"] = count_components(loaded) + 1
            state["json_draft"] = ""
            page.toast("Design loaded.", variant="success")

        page.button("Load design", on_click=load_design, key="load-design")


def _property_editor(
    page: ui.Page,
    state: dict[str, Any],
    design: list[dict[str, Any]],
    comp: dict[str, Any],
    commit: Any,
) -> None:
    """Property fields for the selected component; edits apply on commit.

    Each field's ``on_change`` handler reads the field's fresh return
    value via closure (the documented pattern: the server re-renders
    before running the handler, so the closure sees the new value)
    and writes it into the design. Fields are keyed by component uid,
    so switching selection shows that component's values.
    """
    uid = int(comp["uid"])
    kind = comp["type"]
    props = comp["props"]
    page.text(f"Editing: {component_summary(comp)}")

    def text_field(label: str, prop: str) -> None:
        def apply() -> None:
            commit(lambda: update_prop(design, uid, prop, value))

        value = page.text_input(
            label,
            value=str(props.get(prop, "")),
            key=f"prop-{prop}-{uid}",
            on_change=apply,
        )

    if kind in ("heading", "text"):
        text_field("Text", "text")
    if kind == "heading":

        def apply_level() -> None:
            commit(lambda: update_prop(design, uid, "level", int(level_value)))

        level_value = page.select(
            "Level",
            ["1", "2", "3"],
            value=str(props.get("level", 1)),
            key=f"prop-level-{uid}",
            on_change=apply_level,
        )
    if kind in ("button", "text_input", "select", "checkbox", "switch", "radio_group", "metric"):
        text_field("Label", "label")
    if kind == "alert":
        text_field("Message", "message")
    if kind == "text_input":
        text_field("Placeholder", "placeholder")
    if kind == "metric":
        text_field("Value", "value")
        text_field("Delta (optional)", "delta")
    if kind in ("select", "radio_group"):

        def apply_options() -> None:
            options = parse_options(options_value)
            commit(lambda: update_prop(design, uid, "options", options))
            if ", ".join(options) != options_value.strip():
                # Normalised (spacing/dupes/empty fallback): re-key the
                # field so it shows the options actually in the design.
                state["field_revision"] = int(state["field_revision"]) + 1
                page.toast(f"Options set to: {', '.join(options)}")

        options_value = page.text_input(
            "Options (comma-separated)",
            value=", ".join(str(option) for option in props.get("options", [])),
            key=f"prop-options-{uid}-{state['field_revision']}",
            on_change=apply_options,
        )
    if kind in ("checkbox", "switch"):

        def apply_checked() -> None:
            commit(lambda: update_prop(design, uid, "value", bool(checked_value)))

        checked_value = page.switch(
            "Checked by default",
            value=bool(props.get("value")),
            key=f"prop-value-{uid}",
            on_change=apply_checked,
        )
    if kind in ("button", "alert"):
        variants = BUTTON_VARIANTS if kind == "button" else ALERT_VARIANTS

        def apply_variant() -> None:
            commit(lambda: update_prop(design, uid, "variant", variant_value))

        variant_value = page.select(
            "Variant",
            list(variants),
            value=str(props.get("variant", variants[0])),
            key=f"prop-variant-{uid}",
            on_change=apply_variant,
        )
    if CATALOGUE[kind].get("keyable"):

        def apply_key() -> None:
            cleaned = sanitize_key(key_value, design, uid)
            commit(lambda: update_prop(design, uid, "key", cleaned))
            if cleaned != key_value.strip():
                state["field_revision"] = int(state["field_revision"]) + 1
                page.toast(f"Key adjusted to {cleaned!r} (keys must be unique and key-shaped).")

        key_value = page.text_input(
            "Key (element identity; blank = positional)",
            value=str(props.get("key", "")),
            key=f"prop-key-{uid}-{state['field_revision']}",
            on_change=apply_key,
        )
    if kind == "card":
        text_field("Title (optional)", "title")
    if kind == "grid":

        def apply_columns() -> None:
            commit(lambda: update_prop(design, uid, "columns", int(columns_value)))

        columns_value = page.select(
            "Columns",
            ["1", "2", "3", "4", "5", "6"],
            value=str(props.get("columns", 2)),
            key=f"prop-columns-{uid}",
            on_change=apply_columns,
        )
    if kind in CONTAINER_TYPES:
        child_count = len(comp.get("children", []))
        page.text(
            f"Container with {child_count} child component(s). Palette clicks add "
            "into the selected container; Indent moves a component into the "
            "container above it, Outdent moves it back out."
        )
    if kind == "divider":
        page.text("A divider has no properties — move, copy or delete it from the canvas.")
