"""The Zolvane application model: :class:`App`, :class:`Page`, UI trees.

Execution model (Phase 2, deliberately simple):

* A page builder function runs once when a session is created, producing a
  JSON-serialisable UI tree plus a per-session registry of event handlers.
* When the browser sends an event, the server runs the registered handler
  (which mutates ``page.state``), then **re-runs the page builder** for that
  session and sends the new tree to that client only. Handlers are looked
  up in the registry built by the most recent render, so a handler closure
  always sees the values the builder computed on that render.
* The whole tree is replaced on every event. Fine-grained diffing/patching
  is planned for Phase 4 — it does not exist yet.

Element ids are index-based (``el-0``, ``el-1``, ...) in builder call
order, so they are stable across re-renders of the same builder and events
can target elements unambiguously.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from typing import Any

from zolvane.session import EventHandler, Session

# A page builder receives a fresh Page for each render.
PageBuilder = Callable[["Page"], None]

# A UI tree node: {"type": str, "id": str, "props": dict}. The full tree is
# {"type": "page", "children": [node, ...]}.
Node = dict[str, Any]
Tree = dict[str, Any]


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
        self._handlers: dict[str, dict[str, EventHandler]] = {}
        self._elements: dict[str, str] = {}
        self._counter = itertools.count()

    # -- element constructors -------------------------------------------------

    def _next_id(self) -> str:
        return f"el-{next(self._counter)}"

    def _add_node(self, node_type: str, props: dict[str, Any]) -> str:
        element_id = self._next_id()
        self._nodes.append({"type": node_type, "id": element_id, "props": props})
        return element_id

    def _add_interactive(
        self,
        node_type: str,
        props: dict[str, Any],
        handlers: dict[str, EventHandler],
    ) -> str:
        element_id = self._add_node(node_type, props)
        self._elements[element_id] = node_type
        self._handlers[element_id] = handlers
        return element_id

    def heading(self, text: str) -> None:
        """Add a top-level heading (rendered as ``<h1>``)."""
        self._add_node("heading", {"text": text})

    def text(self, text: str) -> None:
        """Add a paragraph of text."""
        self._add_node("text", {"text": text})

    def button(self, label: str, on_click: EventHandler) -> None:
        """Add a button. ``on_click`` is a zero-argument callable that runs
        on the server when this session's user clicks the button."""
        if not callable(on_click):
            raise TypeError("on_click must be callable")
        self._add_interactive("button", {"label": label}, {"click": on_click})

    def text_input(
        self,
        label: str,
        value: str = "",
        on_change: EventHandler | None = None,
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
        element_id = self._next_id()
        current = self._session.inputs.get(element_id, value)
        self._nodes.append(
            {
                "type": "text_input",
                "id": element_id,
                "props": {"label": label, "value": current},
            }
        )
        self._elements[element_id] = "text_input"
        self._handlers[element_id] = {"change": on_change} if on_change is not None else {}
        return current

    # -- render output --------------------------------------------------------

    def _build(self) -> tuple[Tree, dict[str, dict[str, EventHandler]], dict[str, str]]:
        tree: Tree = {"type": "page", "children": self._nodes}
        return tree, self._handlers, self._elements


class App:
    """A Zolvane application: a title plus a set of registered pages."""

    def __init__(self, title: str = "Zolvane App") -> None:
        self.title = title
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

        Updates the session's tree, handler registry and element map, and
        returns the new tree. Raises :class:`LookupError` if no page is
        registered for the session's path.
        """
        builder = self._pages.get(session.path)
        if builder is None:
            raise LookupError(f"no page registered for path {session.path!r}")
        page = Page(session)
        builder(page)
        tree, handlers, elements = page._build()
        session.tree = tree
        session.handlers = handlers
        session.elements = elements
        session.touch()
        return tree
