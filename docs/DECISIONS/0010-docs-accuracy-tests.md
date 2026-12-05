# 0010. Documentation accuracy is enforced by tests

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

Phase 7 adds the user guide, tutorials, API reference and four new
examples. Documentation for a framework rots quickly: a renamed
method, a changed default, or a snippet copied from an older draft
silently turns the docs into fiction, and nothing in the normal test
run notices. The project's standing rule is that claims must be
verified, not asserted — docs are claims about the code, so they get
the same treatment.

## Decision

Three test mechanisms, all in the normal suite (no special flags):

1. **API completeness** (`tests/unit/test_docs.py`): the public
   surface is *introspected* — `zolvane.__all__`, the public methods
   of `Page` and `App`, and the public functions of
   `zolvane.validators` — and every name must appear in
   `docs/API.md` (Page methods as `page.<name>(`, App methods as
   `app.<name>`, validators as `validators.<name>(`, plus the `App`
   constructor parameters and the `UploadedFile` members). Adding a
   public method without documenting it fails the suite.
2. **Guide/tutorial code is real code** (`tests/unit/test_docs.py`):
   every fenced `python` block in `docs/GUIDE.md` and
   `docs/TUTORIALS.md` must compile; every block that constructs an
   `App` is additionally executed in a fresh namespace and must
   produce an `App` instance. A snippet that drifts from the API at
   module level (a renamed import, a removed constructor parameter)
   fails loudly; drift inside a builder or handler body surfaces
   only when the block stops compiling or the name it uses
   disappears from the API — the checks are deliberately structural,
   not semantic (see Consequences).
3. **Examples are smoke-tested** (`tests/integration/
   test_examples.py`): every `examples/*.py` file is loaded through
   the CLI's own loader, served via `create_app`, and must answer a
   session creation with a non-empty UI tree. An example that stops
   importing or building its first page fails the suite.

## Consequences

- Writing docs now includes keeping the tests green: a new public
  method needs an API.md entry (with the heading convention above)
  in the same change.
- Guide/tutorial snippets must be written as compilable Python —
  complete apps or complete function definitions, never pseudocode
  in a `python` fence. (API.md signatures live in unlabelled fences
  for the same reason: they are reference notation, not runnable
  code, and are not presented as such.)
- The checks are deliberately structural, not semantic: they prove
  the docs *can* run and *cover* the API, not that the prose is
  good. Readability still needs human review.
