"""The watchdog is the guarantee that a wedged browser can't hang the run,
so its two failure modes are worth pinning down: a per-op cap that fires even
inside a blocked syscall, and a whole-run deadline."""

import os
import socket
import time

import pytest

from watchdog import Deadline, OperationTimeout, RunAborted, time_limit


def test_time_limit_interrupts_a_blocked_syscall():
    # A blocking recv with no data mimics the wedged driver pipe that froze the
    # real run — Playwright's own timeouts can't touch this; SIGALRM must.
    a, _b = socket.socketpair()
    start = time.monotonic()
    with pytest.raises(OperationTimeout):
        with time_limit(0.2, "recv"):
            a.recv(1024)
    assert time.monotonic() - start < 1.0


def test_time_limit_passes_through_when_fast():
    with time_limit(5, "fast"):
        result = 1 + 1
    assert result == 2


def test_time_limit_disarms_after_exit():
    # A stray timer would fire into unrelated later code; ensure it's cleared.
    with time_limit(0.2, "quick"):
        pass
    time.sleep(0.4)  # would raise here if the alarm were still armed


def test_deadline_check_raises_once_past_budget():
    d = Deadline(0.1)
    time.sleep(0.15)
    with pytest.raises(RunAborted):
        d.check("details")


def test_deadline_check_silent_within_budget():
    d = Deadline(60)
    d.check("harvest")  # plenty of budget left — must not raise
    assert d.remaining() > 0


def test_bounded_cleanup_abandons_a_wedged_teardown(monkeypatch):
    # The 8-day hang: teardown (tracing.stop) wedged after the run deadline fired.
    import config
    import main
    monkeypatch.setattr(config, "CLEANUP_TIMEOUT", 0.2)
    a, _b = socket.socketpair()
    start = time.monotonic()
    assert main.bounded_cleanup("wedged", a.recv, 1024) is False
    assert time.monotonic() - start < 1.0
    assert main.bounded_cleanup("fine", lambda: None) is True


def test_scrape_details_stops_cleanly_when_budget_is_spent(monkeypatch):
    # An out-of-budget day is partial, not failed: no RunAborted, no visits started.
    import main
    visited = []
    monkeypatch.setattr(main.crawler, "extract_sections", lambda page, job_id: visited.append(job_id))
    ok, failed = main.scrape_details(None, None, {}, ["1", "2"], None, "ts", Deadline(0))
    assert (ok, failed, visited) == (0, 0, [])


def test_save_trace_prunes_to_keep_limit_before_writing(tmp_path, monkeypatch):
    import browser
    import config
    monkeypatch.setattr(config, "TRACE_DIR", tmp_path)
    monkeypatch.setattr(config, "KEEP_TRACES", 3)
    for i in range(5):
        (tmp_path / f"old{i}.zip").write_bytes(b"x")
        os.utime(tmp_path / f"old{i}.zip", (i, i))

    class _Tracing:
        def stop(self, path):
            assert len(list(tmp_path.glob("*.zip"))) == 2  # room made first
            open(path, "wb").close()

    class _Context:
        tracing = _Tracing()

    browser.save_trace(_Context(), "new")
    assert sorted(p.name for p in tmp_path.glob("*.zip")) == ["new.zip", "old3.zip", "old4.zip"]
