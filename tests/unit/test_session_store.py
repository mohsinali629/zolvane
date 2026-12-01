"""Unit tests: SessionStore creation, lookup, isolation basics, expiry."""

import re

from zolvane.session import SessionStore


def test_create_returns_session_with_urlsafe_id() -> None:
    store = SessionStore()
    session = store.create("/")
    assert session.path == "/"
    assert re.fullmatch(r"[A-Za-z0-9_-]+", session.id)
    assert len(session.id) >= 32
    assert store.get(session.id) is session


def test_ids_are_unique() -> None:
    store = SessionStore()
    ids = {store.create("/").id for _ in range(50)}
    assert len(ids) == 50


def test_unknown_id_returns_none() -> None:
    store = SessionStore()
    assert store.get("does-not-exist") is None


def test_sessions_do_not_share_state_containers() -> None:
    store = SessionStore()
    first = store.create("/")
    second = store.create("/")
    assert first.state is not second.state
    assert first.inputs is not second.inputs
    assert first.handlers is not second.handlers
    first.state["count"] = 99
    first.inputs["el-0"] = "Ada"
    assert second.state == {}
    assert second.inputs == {}


def test_expired_session_is_gone() -> None:
    store = SessionStore(ttl_seconds=60.0)
    session = store.create("/")
    session.last_seen -= 120.0  # simulate two idle minutes
    assert store.get(session.id) is None
    assert len(store) == 0


def test_prune_expired_only_drops_expired() -> None:
    store = SessionStore(ttl_seconds=60.0)
    old = store.create("/")
    fresh = store.create("/")
    old.last_seen -= 120.0
    removed = store.prune_expired()
    assert removed == 1
    assert store.get(fresh.id) is fresh


def test_discard() -> None:
    store = SessionStore()
    session = store.create("/")
    store.discard(session.id)
    assert store.get(session.id) is None
    store.discard(session.id)  # discarding twice is a no-op
