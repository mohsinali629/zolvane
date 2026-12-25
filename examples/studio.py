"""Zolvane Studio (M6 spike) — a visual builder that is itself a Zolvane app.

Run it with:

    zolvane run examples/studio.py
    zolvane desktop examples/studio.py     # same app, native window

then open http://127.0.0.1:8000. Click a component in the palette to add
it to the canvas, select it to edit its properties, watch the live
preview, and copy the generated Python into your own ``app.py``.

This is a *spike*: a proof that the builder can be dogfooded — Studio is
an ordinary Zolvane app using only the public API, no new runtime
dependencies and no frontend changes. Honest limits of the spike:
click-to-add (no drag-and-drop), a flat component list (no nested
containers), eleven core component types, and save/load by copying
design JSON rather than files on disk. See ADR 0019 for the decision
record and what a full Studio would need.

The builder logic (add / move / duplicate / delete / property edits /
code generation / JSON round-trip) is plain functions over a list of
component dicts, kept separate from the page builder so the test suite
can exercise it directly (``tests/unit/test_studio.py``). A design is::

    [{"uid": 1, "type": "heading", "props": {"text": "Welcome", "level": 1}},
     {"uid": 2, "type": "button", "props": {"label": "Go", "variant": "primary",
                                            "key": "go"}}]

``uid`` is Studio-internal identity (canvas selection, preview element
keys); it is not exported. Everything in ``props`` maps to a real
``page.<component>(...)`` argument in the generated code.
"""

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
}

BUTTON_VARIANTS = ("primary", "secondary", "danger")
ALERT_VARIANTS = ("info", "success", "warning", "error")
# Types whose current value the generated code assigns to a variable.
INPUT_TYPES = ("text_input", "select", "checkbox", "switch", "radio_group")

_KEY_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")


# ---------------------------------------------------------------------------
# Builder logic (pure functions over the design list; unit-tested)
# ---------------------------------------------------------------------------


def _unique_key(design: list[dict[str, Any]], base: str, *, ignore_uid: int | None = None) -> str:
    """``base`` if free, else ``base-2``, ``base-3``, ... among other components."""
    taken = {
        str(comp["props"].get("key", ""))
        for comp in design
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
    design, or the preview render (and the generated app) would raise
    on duplicate/invalid keys. Rather than reject the edit, Studio
    repairs it: invalid characters become ``-``, repeats collapse, and
    a clash gets a numeric suffix. An empty key stays empty, meaning
    "no key — positional identity".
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

    The default key is uniquified against ``design`` so adding two
    buttons never creates a duplicate-key design.
    """
    props = copy.deepcopy(CATALOGUE[kind]["defaults"])
    if props.get("key"):
        props["key"] = _unique_key(design, str(props["key"]))
    return {"uid": uid, "type": kind, "props": props}


def add_component(design: list[dict[str, Any]], kind: str, uid: int) -> int:
    """Append a component; returns its uid (the new selection)."""
    design.append(new_component(kind, uid, design))
    return uid


def _index_of(design: list[dict[str, Any]], uid: int) -> int:
    for index, comp in enumerate(design):
        if comp["uid"] == uid:
            return index
    raise KeyError(f"no component with uid {uid}")


def move_component(design: list[dict[str, Any]], uid: int, delta: int) -> bool:
    """Move a component one step up (``delta=-1``) or down (``+1``).

    Returns ``False`` (and changes nothing) at the ends of the list.
    """
    index = _index_of(design, uid)
    target = index + delta
    if not 0 <= target < len(design):
        return False
    design[index], design[target] = design[target], design[index]
    return True


def duplicate_component(design: list[dict[str, Any]], uid: int, new_uid: int) -> int:
    """Copy a component directly below itself; returns the copy's uid.

    The copy's key is uniquified (``go`` -> ``go-copy`` -> ``go-copy-2``)
    so the design stays renderable.
    """
    index = _index_of(design, uid)
    clone = copy.deepcopy(design[index])
    clone["uid"] = new_uid
    if clone["props"].get("key"):
        clone["props"]["key"] = _unique_key(design, f"{clone['props']['key']}-copy")
    design.insert(index + 1, clone)
    return new_uid


def delete_component(design: list[dict[str, Any]], uid: int) -> int | None:
    """Remove a component; returns the uid to select next (or ``None``).

    Selection lands on the component that took the deleted one's
    place, else the new last component, else nothing.
    """
    index = _index_of(design, uid)
    del design[index]
    if not design:
        return None
    return int(design[min(index, len(design) - 1)]["uid"])


def update_prop(design: list[dict[str, Any]], uid: int, prop: str, value: Any) -> None:
    """Set one property on one component (the property editor's write path)."""
    design[_index_of(design, uid)]["props"][prop] = value


def component_summary(comp: dict[str, Any]) -> str:
    """One-line canvas label, e.g. ``Button — Say hello``."""
    name = CATALOGUE[comp["type"]]["label"]
    props = comp["props"]
    detail = str(props.get("label") or props.get("text") or props.get("message") or "").strip()
    if not detail:
        return name
    if len(detail) > 32:
        detail = detail[:31].rstrip() + "…"
    return f"{name} — {detail}"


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


def _call(name: str, args: list[str], *, assign: str | None = None) -> str:
    """Format one ``page.<name>(...)`` line, wrapping long calls."""
    prefix = f"    {assign} = page.{name}(" if assign else f"    page.{name}("
    one_line = prefix + ", ".join(args) + ")"
    if len(one_line) <= 100:
        return one_line
    lines = [prefix]
    lines.extend(f"        {arg}," for arg in args)
    lines.append("    )")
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


def _component_code(comp: dict[str, Any], used_vars: set[str], used_handlers: set[str]) -> str:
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

    if kind == "heading":
        args = [_literal(str(props.get("text", "")))]
        if int(props.get("level", 1)) != 1:
            args.append(f"level={int(props['level'])}")
        return _call("heading", args)
    if kind == "text":
        return _call("text", [_literal(str(props.get("text", "")))])
    if kind == "divider":
        return _call("divider", [])
    if kind == "button":
        label = str(props.get("label", "Button"))
        # An honest TODO stub, not fake-working behaviour: a named
        # handler the developer replaces, whose toast says exactly
        # that it is not wired up yet.
        handler = _unique_name(f"on_{_identifier(key or label, 'button')}_click", used_handlers)
        stub = [
            f"    def {handler}() -> None:",
            "        # TODO: replace with your handler logic.",
            f"        page.toast({_literal(label + ' clicked — handler not wired up yet')})",
            "",
        ]
        args = [_literal(label), f"on_click={handler}"]
        if props.get("variant", "primary") != "primary":
            args.append(f"variant={_literal(str(props['variant']))}")
        return "\n".join([*stub, _call("button", [*args, *key_arg])])
    if kind == "metric":
        args = [_literal(str(props.get("label", ""))), _literal(str(props.get("value", "")))]
        if props.get("delta"):
            args.append(f"delta={_literal(str(props['delta']))}")
        return _call("metric", args)
    if kind == "alert":
        args = [_literal(str(props.get("message", "")))]
        if props.get("variant", "info") != "info":
            args.append(f"variant={_literal(str(props['variant']))}")
        return _call("alert", args)

    # Inputs: assign the current value to a variable named after the key.
    assign = _variable_name(key, used_vars) if kind in INPUT_TYPES else None
    if kind == "text_input":
        args = [_literal(str(props.get("label", "")))]
        if props.get("placeholder"):
            args.append(f"placeholder={_literal(str(props['placeholder']))}")
        return _call("text_input", [*args, *key_arg], assign=assign)
    if kind in ("select", "radio_group"):
        options = [str(option) for option in props.get("options", [])] or ["Option 1"]
        args = [_literal(str(props.get("label", ""))), _literal(options)]
        return _call(kind, [*args, *key_arg], assign=assign)
    # checkbox / switch
    args = [_literal(str(props.get("label", "")))]
    if props.get("value"):
        args.append("value=True")
    return _call(kind, [*args, *key_arg], assign=assign)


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
    blocks = [_component_code(comp, used_vars, used_handlers) for comp in design]
    body: list[str] = []
    for block in blocks:
        # A handler stub is a nested def: ruff (E306) wants a blank
        # line before it, except as the first statement in home().
        if body and block.startswith("    def "):
            body.append("")
        body.append(block)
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
        '"""Generated by Zolvane Studio (spike) — edit freely.',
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


def design_to_json(design: list[dict[str, Any]]) -> str:
    """Serialise a design for copy-paste saving (uids are not exported)."""
    payload = {
        "version": 1,
        "components": [{"type": comp["type"], "props": comp["props"]} for comp in design],
    }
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

    Uids are reassigned in order; keys are sanitised and uniquified,
    so a hand-edited design cannot load into an unrenderable state.
    """
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"not valid JSON: {error.msg}") from error
    if isinstance(payload, dict) and payload.get("version", 1) != 1:
        raise ValueError(
            f"unsupported design version {payload.get('version')!r} (expected 1)"
        )
    components = payload.get("components") if isinstance(payload, dict) else payload
    if not isinstance(components, list):
        raise ValueError('expected {"version": 1, "components": [...]}')
    if len(components) > MAX_COMPONENTS:
        raise ValueError(f"design has more than {MAX_COMPONENTS} components")
    design: list[dict[str, Any]] = []
    for uid, entry in enumerate(components, start=1):
        if not isinstance(entry, dict) or entry.get("type") not in CATALOGUE:
            bad_type = entry.get("type") if isinstance(entry, dict) else entry
            raise ValueError(f"component {uid}: unknown type {bad_type!r}")
        kind = str(entry["type"])
        comp = {"uid": uid, "type": kind, "props": _clean_props(kind, entry.get("props", {}))}
        if comp["props"].get("key"):
            comp["props"]["key"] = sanitize_key(str(comp["props"]["key"]), design, uid)
        design.append(comp)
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
            page.checkbox(
                str(props.get("label", "")), value=bool(props.get("value")), key=preview_key
            )
        elif kind == "switch":
            page.switch(
                str(props.get("label", "")), value=bool(props.get("value")), key=preview_key
            )
        elif kind == "metric":
            page.metric(
                str(props.get("label", "")),
                str(props.get("value", "")),
                delta=str(props["delta"]) if props.get("delta") else None,
            )
        elif kind == "alert":
            page.alert(str(props.get("message", "")), variant=str(props.get("variant", "info")))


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
    design: list[dict[str, Any]] = state["design"]
    selected: int | None = state["selected"]

    def take_uid() -> int:
        uid = int(state["next_uid"])
        state["next_uid"] = uid + 1
        return uid

    page.heading("Zolvane Studio")
    page.text(
        "A visual builder spike, built with Zolvane itself. Click a component "
        "to add it, select it on the canvas to edit its properties, and copy "
        "the generated Python when the preview looks right. Spike limits: "
        "click-to-add (no drag-and-drop yet) and a flat component list."
    )

    # Nested `with` throughout (not SIM117's combined form): a container's
    # node is created when the method is *called*, so inner containers
    # must be called after the outer one is entered.
    with page.grid(columns=2):
        with page.column():  # noqa: SIM117
            with page.card(title="Palette"):  # noqa: SIM117
                with page.grid(columns=2):  # noqa: SIM117
                    for kind, spec in CATALOGUE.items():

                        def add(kind: str = kind) -> None:
                            state["selected"] = add_component(design, kind, take_uid())

                        page.button(
                            f"+ {spec['label']}",
                            on_click=add,
                            variant="secondary",
                            key=f"palette-{kind}",
                        )
            with page.card(title="Canvas"):
                if not design:
                    page.text("Canvas is empty — add a component from the palette.")
                for comp in design:
                    uid = int(comp["uid"])

                    def select(uid: int = uid) -> None:
                        state["selected"] = uid

                    page.button(
                        component_summary(comp),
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
                selected_index = next(
                    (i for i, c in enumerate(design) if c["uid"] == selected), None
                )

                def move_selected(delta: int) -> None:
                    if selected is not None:
                        move_component(design, selected, delta)

                def duplicate_selected() -> None:
                    if selected is not None:
                        state["selected"] = duplicate_component(design, selected, take_uid())

                def delete_selected() -> None:
                    if selected is not None:
                        state["selected"] = delete_component(design, selected)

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
                        disabled=selected_index is None or selected_index == len(design) - 1,
                        key="canvas-move-down",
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

        with page.column():  # noqa: SIM117
            with page.card(title="Properties"):
                current = next((c for c in design if c["uid"] == selected), None)
                if current is None:
                    page.text("Select a component on the canvas to edit its properties.")
                else:
                    _property_editor(page, state, design, current)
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
            state["design"] = loaded
            state["selected"] = loaded[0]["uid"] if loaded else None
            state["next_uid"] = len(loaded) + 1
            state["json_draft"] = ""
            page.toast("Design loaded.", variant="success")

        page.button("Load design", on_click=load_design, key="load-design")


def _property_editor(
    page: ui.Page,
    state: dict[str, Any],
    design: list[dict[str, Any]],
    comp: dict[str, Any],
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
            update_prop(design, uid, prop, value)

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
            update_prop(design, uid, "level", int(level_value))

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
            update_prop(design, uid, "options", options)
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
            update_prop(design, uid, "value", bool(checked_value))

        checked_value = page.switch(
            "Checked by default",
            value=bool(props.get("value")),
            key=f"prop-value-{uid}",
            on_change=apply_checked,
        )
    if kind in ("button", "alert"):
        variants = BUTTON_VARIANTS if kind == "button" else ALERT_VARIANTS

        def apply_variant() -> None:
            update_prop(design, uid, "variant", variant_value)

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
            update_prop(design, uid, "key", cleaned)
            if cleaned != key_value.strip():
                state["field_revision"] = int(state["field_revision"]) + 1
                page.toast(f"Key adjusted to {cleaned!r} (keys must be unique and key-shaped).")

        key_value = page.text_input(
            "Key (element identity; blank = positional)",
            value=str(props.get("key", "")),
            key=f"prop-key-{uid}-{state['field_revision']}",
            on_change=apply_key,
        )
    if kind == "divider":
        page.text("A divider has no properties — move, copy or delete it from the canvas.")
