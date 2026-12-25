from types import SimpleNamespace

import pytest

from scripts import verify_hosted_persistence as verifier


def clock(monkeypatch):
    now = [0]

    def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(verifier, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))


def test_restart_waits_for_old_instance_exit_and_ready_replacement(monkeypatch):
    clock(monkeypatch)
    old = {"id": "old", "ready": True}
    new = {"id": "new", "ready": True}
    frames = iter([[old], [old, new], [], [{**new, "ready": False}], [new]])
    calls = []

    def render(*args):
        calls.append(args)
        return None if args[0] == "restart" else next(frames)

    monkeypatch.setattr(verifier, "render", render)
    assert verifier.restart_and_wait("srv-test", {"old"}) == ({"new"}, 12)
    assert calls[0] == ("restart", "srv-test")
    assert len(calls) == 6


def test_healthy_old_instance_cannot_pass_restart_verification(monkeypatch):
    clock(monkeypatch)
    monkeypatch.setattr(verifier, "render", lambda *_: [{"id": "old", "ready": True}])
    with pytest.raises(RuntimeError, match="approval was not submitted"):
        verifier.restart_and_wait("srv-test", {"old"})
