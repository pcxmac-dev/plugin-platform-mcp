"""The holder's servers in the order their callers meet (0.1.1; the review of item 14, P3-2 to P3-4): a start runs
outside the holder's lock, so a server that does not answer its handshake holds up no other caller; a second caller
waits for the start under way; a server stopped while it starts is ended, never kept. Each race is driven by its order
(a stand-in server whose handshake waits for the test's word, and steps put between the holder's own), never by
timing: an Event's wait is bounded only so that a failure cannot hang the suite. Nothing is started."""
from __future__ import annotations

import threading

import pytest

from plugin_platform_mcp import servers as sv, upstream
from test_upstream_stdio import Piped, Server, held, page  # noqa: F401 - the stand-ins and the fixture

BOUND_S = 10.0  # what a wait is given before the test fails rather than hang (the order never rests on it)


class Slow(Server):
    """A scripted server whose handshake is answered only once the test says so: `entered` is set when its initialize
    came."""

    def __init__(self):
        super().__init__()
        self.entered, self.go = threading.Event(), threading.Event()

    def answer(self, message: dict, say) -> None:
        if message.get("method") == "initialize" and not self.entered.is_set():
            self.entered.set()
            self.go.wait(BOUND_S * 3)
        super().answer(message, say)


def in_thread(work) -> tuple[threading.Thread, dict]:
    """`work` run on a thread of its own: what it returned ("r") or raised ("e")."""
    out: dict = {}

    def run():
        try:
            out["r"] = work()
        except BaseException as e:  # noqa: BLE001 - kept for the test to look at
            out["e"] = e

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, out


def lock_free(holder) -> bool:
    """Whether another thread could take the holder's lock now (asked without waiting)."""
    if not holder.lock.acquire(blocking=False):
        return False
    holder.lock.release()
    return True


@pytest.fixture
def slow(held):
    held.server = Slow()
    yield held.server
    held.server.go.set()


def test_a_start_holds_no_lock_the_page_and_the_agents_need(held, slow):
    holder = held.plugin.held
    thread, out = in_thread(lambda: holder.running_for("git", check=False))
    try:
        assert slow.entered.wait(BOUND_S)  # its start is in its handshake now
        free = lock_free(holder)
        rows = holder.rows() if free else None  # (asked only when it cannot wait on the start)
        names = holder.names() if free else None
    finally:
        slow.go.set()
        thread.join(BOUND_S)
    assert free and names == ["git"] and rows[0]["state"] == "starting"
    assert out["r"] is holder.running["git"] and holder.rows()[0]["state"] == "running"


def test_a_second_caller_waits_for_the_start_under_way(held, slow, monkeypatch):
    holder = held.plugin.held
    waiting, real = threading.Event(), holder._wait

    def wait(start):
        waiting.set()
        real(start)

    monkeypatch.setattr(holder, "_wait", wait)
    first, a = in_thread(lambda: holder.running_for("git", check=False))
    try:
        assert slow.entered.wait(BOUND_S)
        made = len(Piped.made)
        second, b = in_thread(lambda: holder.running_for("git", check=False))
        assert waiting.wait(BOUND_S)  # the second caller waits on the first's start
    finally:
        slow.go.set()
        first.join(BOUND_S)
    second.join(BOUND_S)
    assert a["r"] is b["r"] is holder.running["git"] and len(Piped.made) == made  # one child, shared


def test_a_server_stopped_while_it_starts_is_ended_and_not_kept(held, slow):
    holder = held.plugin.held
    thread, out = in_thread(lambda: holder.running_for("git", check=False))
    try:
        assert slow.entered.wait(BOUND_S)
        child = Piped.made[-1]
        free = lock_free(holder)
        said = holder.stop("git") if free else None  # Stop, while it is in its handshake
    finally:
        slow.go.set()
        thread.join(BOUND_S)
    assert free and said == "git does not run"
    assert isinstance(out.get("e"), upstream.UpstreamError) and "while it started" in str(out["e"])
    assert "git" not in holder.running and child.stopped == [sv.GRACE_S] and not holder.starting
    assert holder.running_for("git", check=False) is holder.running["git"]  # the next call starts it as before


def test_a_start_that_fails_tells_each_caller_and_leaves_nothing_under_way(held, monkeypatch):
    holder = held.plugin.held

    def refused(server):
        raise upstream.UpstreamError(f"{server} could not start: no such program")

    monkeypatch.setattr(holder, "_start", refused)
    with pytest.raises(upstream.UpstreamError, match="could not start"):
        holder.running_for("git", check=False)
    assert not holder.starting and "git" not in holder.running


ROUNDS_DOWN = 32706.848142242194  # (x + 600.0) - x < 600.0 in floating point: about 1 clock reading in 5,500


def between(holder, monkeypatch, step, after=False):
    """`step()` put between the holder's own steps, once: before (or, `after`, just after) its first stop or end of a
    server, where a call can come in between what the reaper, a change or a removal found and what it does."""
    done: list = []
    for hook in ("stop", "_end"):
        real = getattr(holder, hook, None)
        if real is None:
            continue

        def wrapped(*args, real=real, **kwargs):
            if after:
                out = real(*args, **kwargs)
            if not done:
                done.append(step())
            return out if after else real(*args, **kwargs)

        monkeypatch.setattr(holder, hook, wrapped)
    return done


def test_the_reaper_never_ends_a_server_a_call_has_just_taken(held, monkeypatch):
    page(held, "look_tools", "git")
    holder = held.plugin.held
    stale, child = holder.running["git"], Piped.made[-1]
    taken = between(holder, monkeypatch, lambda: holder.running_for("git", check=False))  # an agent's call
    stale.last = ROUNDS_DOWN  # a clock reading at which last + IDLE_S - last falls short of IDLE_S
    assert holder.reap(stale.last + sv.IDLE_S + 1.0) == ["git"]
    took = taken[0]
    assert holder.running.get("git") is took and took.child.alive and took.child.stopped == []  # it runs on
    assert took is not stale and child.stopped == [sv.GRACE_S]  # the idle one, and it alone, was ended


def test_a_server_removed_is_not_started_again_on_the_way(held, monkeypatch):
    page(held, "look_tools", "git")
    holder = held.plugin.held

    def a_call():
        try:
            holder.running_for("git", check=False)
        except LookupError:
            return "refused"
        return "started"

    tried = between(holder, monkeypatch, a_call, after=True)
    page(held, "remove_server", "git")
    assert tried == ["refused"] and "git" not in holder.running and not [c for c in Piped.made if c.alive]


def test_a_server_changed_is_never_started_again_with_its_old_definition(held, monkeypatch):
    page(held, "look_tools", "git")
    holder = held.plugin.held
    between(holder, monkeypatch, lambda: holder.running_for("git", check=False), after=True)
    page(held, "change_server", "git", "auto")
    again = holder.running_for("git", check=False)
    assert again.client.protocol == "auto" and holder.definition("git")["protocol"] == "auto"
