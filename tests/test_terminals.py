"""1.19.0 (D23, T41; Desktop/planning/logs/2026-12-03/net-logging/design-v2-final.md): the integrator's processes and
command lines as Terminals. Each way in (serve, host, the fetcher's other actions, the service's, the auditors') is a
Terminal of its own source and kind, started before its settings are read; the Fetcher, the Service and the
FetcherLink inherit the base; their failure lines have their levels; the records reach the process file. No process
starts and no port opens here: the hosts, the feeds' runs, the children and the page are stand-ins, and each Terminal
writes the test's own folder. Every test here fails with its change undone (CHANGELOG 1.19.0); 1.19.1 adds the T41
review's (M1, m1-m9, n1, n2, n4, n7), and the lines it found no test held (m3); 1.19.2 the T41 verify's (a page's
recorded failure of any kind is one record; FOLD_KINDS's bound), and 1.19.3 has the first of those count the
excepthook's records too."""
from __future__ import annotations

import io
import json
import sqlite3
import sys
import threading
import time
from argparse import Namespace
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path

import pytest

from liminal_integrator import auditors, cli, fetcher, lib, service, terminal
from liminal_integrator.app import IntegratorApp
from liminal_libs.coverage import day_start_ms
from liminal_libs.logbook.emitter import state

NOW = datetime(2026, 11, 3, 15, 0, tzinfo=timezone.utc)  # a Tuesday, 10:00 ET


@pytest.fixture
def settings(tmp_path):
    return replace(lib.config.load_settings(env={"MASSIVE_API_KEY": "k", "TIINGO_API_KEY": "t"}, env_file=None),
                   db_path=tmp_path / "liminal.db")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The test's own log folder, pinned; the process's Terminal ended before and after."""
    lib.logbook.terminal_end(2.0)
    where = tmp_path / "log"
    monkeypatch.setenv("LIMINAL_LOG_DIR", str(where))
    monkeypatch.setenv("LIMINAL_LOG_PINNED", "1")
    yield where
    lib.logbook.terminal_end(2.0)


@pytest.fixture
def named_apart(monkeypatch):
    """`--name` and `--db` set this process's environment (cli.apply_instance): undone after the test."""
    for name in (fetcher.NAME_VAR, "LIMINAL_DB"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def rows(where: Path) -> list[dict]:
    out = []
    for p in sorted(where.rglob("*.jsonl")):
        out += [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]
    return out


def recs(where: Path) -> list[dict]:
    return [r for r in rows(where) if "seq" in r and "level" in r]


class Said(lib.logbook.Emitter):
    """A stand-in emitter: each record as (level, text, fields, traceback), nothing written."""

    def __init__(self, source=terminal.HOST_SOURCE, kind="host"):
        super().__init__(source, kind=kind)
        self.got: list[tuple] = []

    def _emit(self, level, msg, fields=None, exc=None, **kw):
        self.got.append((level, str(msg), dict(fields or {}), exc))

    def level(self, words: str) -> list[str]:
        return [lv for lv, m, _, _ in self.got if words in m]

    def of(self, words: str) -> tuple:
        return next(g for g in self.got if words in g[1])


# -- each way in, a Terminal of its own --------------------------------------------------------------------------------
@pytest.mark.parametrize("argv, source, kind, fields", [
    (["host"], "host-fetcher", "host", {}),
    (["serve", "--no-browser"], "app-integrator", "app", {}),
    (["service", "run"], "app-integrator", "app", {}),
    (["status"], "app-integrator", "command", {"command": "fetcher status"}),
    (["request", "AAA", "--name", "paper"], "app-integrator", "command",
     {"command": "fetcher request", "integrator": "paper"}),
    (["service", "install"], "app-integrator", "command", {"command": "service install"}),
    (["audit", "sweep"], "app-integrator", "command", {"command": "audit sweep"}),
])
def test_each_way_in_is_a_terminal_of_its_own(folder, settings, monkeypatch, named_apart, argv, source, kind, fields):
    """Undone (1.18.3's log_to: `integrator`, `fetcher`, `auditor`), the fetcher's and the service's commands were the
    app (kind app, no command), the auditors' command `auditor`, and nothing named the integrator."""
    seen: list = []

    def ran(args, s):
        st = state()
        seen.append((st.identity, args.terminal))
        return 0
    for name in ("cmd_fetcher", "cmd_service", "cmd_audit"):
        monkeypatch.setattr(cli, name, ran)
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(argv) == 0
    (ident, cmd), = seen
    assert (ident.source, ident.kind, ident.fields) == (source, kind, fields)
    assert isinstance(cmd, lib.Terminal) and isinstance(cmd, terminal.Command)
    assert cmd.terminal_identity()["source"] == source and cmd.terminal_identity()["kind"] == kind
    assert (cmd.log.source, cmd.log.kind) == (source, kind)


def test_each_entry_point_gives_its_work_the_commands_emitter(folder, settings, monkeypatch):
    """serve's and the service's run get app-integrator's emitter, the host host-fetcher's; the old file beside the
    database (logs/liminal.log) is named in the process file's header for the apps' panels. Undone (log_to's shims),
    each was given a Logger."""
    logs: dict = {}
    monkeypatch.setattr(service, "run", lambda s, log, **kw: logs.setdefault("serve", log) and 0)
    monkeypatch.setattr(cli.fetcher, "run_host",
                        lambda s, log=None, port=None, rescan=None: logs.setdefault("host", log))
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(["serve", "--no-browser"]) == 0
    assert isinstance(logs["serve"], lib.logbook.Emitter) and logs["serve"].source == "app-integrator"
    logs["serve"].warn("served")
    lib.logbook.terminal_end(2.0)
    head = rows(folder)[0]
    assert head["sources"] == ["app-integrator"] and head["legacy"]
    assert Path(head["legacy"][0]) == (settings.db_path.parent / "logs" / "liminal.log").resolve()
    assert cli.main(["host"]) == 0
    assert isinstance(logs["host"], lib.logbook.Emitter) and logs["host"].source == "host-fetcher"
    assert state().identity.source == "host-fetcher"
    lib.logbook.terminal_end(2.0)
    assert cli.cmd_service(Namespace(action="run", daemon=False), settings) == 0
    assert state().identity.kind == "app" and logs["serve"].source == "app-integrator"


def test_a_failure_before_the_settings_is_a_record_of_the_command(folder, monkeypatch, capsys, named_apart):
    """The Terminal starts once the arguments are read, so a database on another system's drive that cannot be
    reached, or a name that cannot be one, is an `error` record of the command as well as said. Undone (printed
    alone), no record was kept."""
    def unreachable(*a, **kw):
        raise lib.LinkError("the helper on Windows did not answer")
    monkeypatch.setattr(lib.config, "load_settings", unreachable)
    assert cli.main(["status"]) == 2
    assert capsys.readouterr().err.count("the helper on Windows did not answer") == 1
    assert cli.main(["serve", "--name", "no good"]) == 2
    assert "no good" in capsys.readouterr().out
    lib.logbook.terminal_end(2.0)
    got = [(r["source"], r["level"], r.get("fields", {}).get("command"), r["msg"]) for r in recs(folder)]
    assert ("app-integrator", "error", "fetcher status", "the helper on Windows did not answer") in got
    assert [g for g in got if g[1] == "error" and "no good" in g[3]]


def test_the_command_lines_outcomes_are_records_printed_once(folder, settings, monkeypatch, capsys):
    """A request asked, a fetcher that does not answer, a request cancelled: printed for the person once (never echoed
    again by the log) and kept as records, the failure as `warn`. Undone (printed alone), there was no record; undone
    the other way (kept, but echoed), a person's console showed the line twice."""
    console = io.StringIO()  # (a person's console, as the log thread echoes to it)
    monkeypatch.setattr(lib.logbook, "_console", lambda: console)
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(["request", "aapl"]) == 1
    assert cli.main(["cancel", "--id", "1"]) == 0
    assert cli.main(["pass"]) == 1
    out = capsys.readouterr().out
    assert out.count("no fetcher answered: the requests wait") == 1 and out.count("#1: cancelled") == 1
    lib.logbook.current().info("a line of the log's own")  # (the console stand-in: a record not printed is echoed)
    lib.logbook.terminal_end(2.0)
    assert "a line of the log's own" in console.getvalue()
    got = {r["msg"]: r for r in recs(folder)}
    asked = got["fetcher request: #1 AAPL"]
    assert asked["level"] == "info" and asked["fields"]["requests"] == [1]
    wait = got["no fetcher answered: the requests wait on its stack for the next one"]
    assert wait["level"] == "warn" and wait["fields"] == {"command": "fetcher request", "requests": [1]}
    assert got["#1: cancelled"]["fields"]["cancelled"] is True
    assert [r for m, r in got.items() if m.startswith("no fetcher answered (and none") and r["level"] == "warn"]
    assert "no fetcher answered" not in console.getvalue() and "cancelled" not in console.getvalue()
    assert "fetcher request: #1 AAPL" not in console.getvalue()


# -- the fetcher, the service, the link: Terminals ---------------------------------------------------------------------
def test_the_fetcher_is_a_terminal_and_its_app_keeps_its_own_source(settings):
    """The Fetcher inherits the base; its emitter is host-fetcher's (given, kept; a test's list an extra output; a
    shim, host-fetcher's own); its app's is app-integrator's, which its plugins' records name as their app. Undone
    (the app given the fetcher's emitter), the app and its plugins wrote as host-fetcher."""
    said = Said()
    f = fetcher.Fetcher(settings, said)
    assert isinstance(f, lib.Terminal) and f.log is said and f.terminal_identity()["source"] == "host-fetcher"
    assert f.app.log.source == "app-integrator" and f.app.log_app == "app-integrator"
    lines: list[str] = []
    f = fetcher.Fetcher(settings, lines.append)
    f.log("by the list too")
    assert lines == ["by the list too"] and f.log.source == "host-fetcher"
    f.app.log("the app's line")
    assert lines[-1] == "the app's line" and f.app.log.source == "app-integrator"
    shim = lib.log_to(settings.db_path, source="fetcher")
    f = fetcher.Fetcher(settings, shim)
    assert f.log is not shim and f.log.source == "host-fetcher" and f.app.log.source == "app-integrator"


def test_run_host_gives_the_host_and_the_fetcher_one_emitter(settings, monkeypatch):
    """charts' `host fetcher` hands run_host a shim: the Host and the Fetcher get host-fetcher's emitter. Undone (the
    shim passed on), the Host was given the shim."""
    seen: dict = {}

    class FakeHost:
        def __init__(self, name, db_path, log=print):
            seen["log"] = log

        def serve(self, work, secure=None, handle=None):
            seen["work"] = work
            return "ended"
    monkeypatch.setattr(lib, "Host", FakeHost)
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "none")
    assert fetcher.run_host(settings, lib.log_to(settings.db_path, source="fetcher")) == "ended"
    assert isinstance(seen["log"], lib.logbook.Emitter) and seen["log"].source == "host-fetcher"
    assert seen["work"].__self__.log is seen["log"]


def test_the_service_and_its_link_are_terminals(settings):
    said = Said(terminal.SOURCE, "app")
    s = service.Service(settings, said)
    link = service.FetcherLink(settings.db_path, said)
    assert isinstance(s, lib.Terminal) and isinstance(link, lib.Terminal) and s.log is said and link.log is said
    lines: list[str] = []
    s = service.Service(settings, lines.append)
    s.log("a line")
    assert lines == ["a line"] and s.terminal_identity()["source"] == "app-integrator"


# -- the failure lines' levels -----------------------------------------------------------------------------------------
class FakeAttachment:
    def __init__(self, name, lives=999):
        self.name, self.lives, self.detached, self.host_pid = name, lives, False, 4242

    def alive(self):
        if self.detached:
            return False
        self.lives -= 1
        return self.lives >= 0

    def detach(self):
        self.detached = True

    def ask(self, **what):
        return {"ok": True}


@pytest.fixture
def runs(monkeypatch):
    made: dict = {}

    def feed_run(name, db_path, log=print):
        made[name] = FakeAttachment(name)
        return made[name]
    monkeypatch.setattr(lib, "feed_run", feed_run)
    monkeypatch.setattr(lib, "history_due", lambda s: False)
    monkeypatch.setattr(lib, "feed_closed", lambda s, n: False)
    monkeypatch.setattr(lib.proc, "run_holders", lambda p: {})
    return made


class Spawned:
    def __init__(self, args=None):
        self.args, self.code = args, None

    def poll(self):
        return self.code

    def send_signal(self, number):
        self.code = 0

    def kill(self):
        self.code = -9


def _fetcher(settings, monkeypatch):
    said = Said()
    f = fetcher.Fetcher(settings, said)
    monkeypatch.setattr(f, "_spawn", lambda args, kind="": Spawned(args))
    f.by_event = False
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)  # no standing pass here
    return f, said


def test_a_requests_outcome_has_its_level(settings, monkeypatch, runs):
    """Served: info; served by no feed, nothing to collect, not assessed: warn. Undone, every one was info."""
    settings = replace(lib.config.load_settings(env={"MASSIVE_API_KEY": "k"}, env_file=None), db_path=settings.db_path)
    f, said = _fetcher(settings, monkeypatch)
    store = lib.Store(settings.db_path, check_same_thread=False)
    try:
        store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
        store.watch("massive", ["GONE"], "minute", exchange="XNAS")
        served = store.request_put("SPCX", by="page", now=NOW)
        gone = store.request_put("GONE", by="page", now=NOW)
        f.tick(store, NOW)
        store.set_synced("massive", "SPCX", NOW + timedelta(seconds=1))
        runs["massive"].lives = 0  # its run ended: GONE was never served
        f.tick(store, NOW + timedelta(seconds=2))
        f.tick(store, NOW + timedelta(seconds=3))
        assert store.request_get(served["id"])["state"] == "done" and store.request_get(gone["id"])["state"] == "failed"
        assert said.level("fetcher: SPCX: served by massive") == ["info"]
        assert said.level("fetcher: GONE: served by no feed") == ["warn"]
        assert said.of("fetcher: GONE: served by no feed")[2] == {"request": gone["id"]}
        nobody = store.request_put("NQ1!", by="page", now=NOW)
        f.settings = replace(lib.config.load_settings(env={"TIINGO_API_KEY": "t"}, env_file=None),
                             db_path=settings.db_path)
        f.tick(store, NOW + timedelta(seconds=4))
        assert store.request_get(nobody["id"])["state"] == "failed" and said.level("fetcher: NQ1!:") == ["warn"]

        def broken(self, symbol, kinds=("bars",)):
            raise RuntimeError("the profiles could not be read")
        monkeypatch.setattr(fetcher.Assessor, "assess", broken)
        store.request_put("MSFT", by="page", now=NOW)
        f.tick(store, NOW + timedelta(seconds=6))
        level, _, _, exc = said.of("fetcher: MSFT: could not be assessed")  # (1.19.1, m9: error, its traceback)
        assert level == "error" and "the profiles could not be read" in exc
    finally:
        store.close()


def test_a_request_taken_back_is_warn_when_it_waits_and_error_when_it_failed(settings, monkeypatch):
    f, said = _fetcher(settings, monkeypatch)
    with lib.Store(settings.db_path) as store:
        a = store.request_put("AAA", by="page", now=NOW)
        b = store.request_put("BBB", by="page", now=NOW)
        assert f._taken_failed(store, a, sqlite3.OperationalError("database is locked"), NOW) is True
        try:  # (called in the `except`, as take_requests does: 1.19.1, m9, its traceback kept)
            raise RuntimeError("the claims could not be read")
        except RuntimeError as e:
            assert f._taken_failed(store, b, e, NOW) is False
    assert said.level("fetcher: AAA: waiting") == ["warn"] and said.level("fetcher: BBB: failed") == ["error"]
    assert said.of("fetcher: AAA: waiting")[3] is None and "the claims could not be read" in said.of("BBB: failed")[3]


def test_a_ticks_failure_and_the_plugins_failure_are_errors_with_their_tracebacks(settings, monkeypatch):
    """Undone, both were info with no traceback."""
    f, said = _fetcher(settings, monkeypatch)
    monkeypatch.setattr(fetcher, "TICK_SECONDS", 0.01)
    monkeypatch.setattr(lib, "close_instances", lambda: None)
    f.settings = replace(f.settings, read_only=True)  # (nothing claimed or reset on the test's database)

    def tick(store, now):
        f.stop.set()
        raise ValueError("a tick that broke")
    f.tick = tick
    f._run()
    level, text, _, exc = said.of("fetcher: ValueError: a tick that broke")
    assert level == "error" and "Traceback" in exc and "a tick that broke" in exc

    class Broken:
        def __init__(self, *a, **kw):
            raise OSError("the queue could not be opened")
    monkeypatch.setattr(lib.runner, "Runner", Broken)
    f._run_plugins()
    level, text, _, exc = said.of("the plugins' own fetching failed")
    assert level == "error" and "the queue could not be opened" in exc


def test_scans_that_cannot_be_read_are_a_warning(settings, monkeypatch):
    f, said = _fetcher(settings, monkeypatch)

    def broken(s):
        raise sqlite3.DatabaseError("file is not a database")
    monkeypatch.setattr(lib.sourcing.Scans, "apply", staticmethod(broken))
    assert f.planned() is f.settings and said.level("scanned plans could not be read") == ["warn"]


class Child:
    def __init__(self, heeds: bool):
        self.heeds, self.code, self.pid = heeds, None, None

    def poll(self):
        return self.code

    def send_signal(self, number):
        if self.heeds:
            self.code = 0

    def kill(self):
        self.code = -9


def test_a_child_killed_at_its_deadline_and_a_stop_event_not_set_are_warnings(settings):
    said = Said()
    f = fetcher.Fetcher(settings, said)
    clock = lib.lifecycle.FakeClock()
    f.clock, f.sleep = clock, clock.sleep
    f.by_event = False
    f.extras, f.auditors = Child(True), Child(False)
    f.end_children(timeout=1.0)
    assert said.level("the auditors did not end within") == ["warn"]
    assert said.level("fetcher: the extras terminated, the auditors killed") == ["info"]
    f.by_event, f.stop_events = True, {}
    f.extras = Child(True)
    f.end_children(timeout=0.5)
    assert said.level("a child's stop event could not be set") == ["warn"]


def test_an_audit_its_process_ended_without_settling_is_a_warning(settings, monkeypatch):
    f, said = _fetcher(settings, monkeypatch)
    started: list = []
    monkeypatch.setattr(f, "_spawn", lambda args, kind="": started.append(Spawned(args)) or started[-1])
    with lib.Store(settings.db_path) as store:
        store.kv_set(lib.auditing.LAST_KEY, json.dumps({"at": NOW.isoformat(), "series": 0}))
        r = store.request_put("*", ("audit",), by="page")
        f.take_requests(store, NOW)
        f.check_auditors(store, NOW)
        started[0].code = 0
        f.check_auditors(store, NOW)
    assert said.level("the auditors ended before the audit asked for") == ["warn"]
    assert said.of("the auditors ended before")[2] == {"request": r["id"]}


def test_the_services_failures_have_their_levels(settings, monkeypatch, tmp_path):
    """The task not registered, the unit not started: error (undone: info, and the unit's refusal said as "enabled and
    started"); no platform that installs, nothing to run, no fetcher answering, the fetcher ended: warn; the page that
    could not be served: error with its traceback."""
    said = Said(terminal.SOURCE, "command")
    monkeypatch.setattr(service, "_call", lambda args: 1)
    monkeypatch.setattr(service.sys, "platform", "win32")
    assert service.install(settings, said) == 1 and said.level("could not be registered") == ["error"]
    monkeypatch.setattr(service.sys, "platform", "linux")
    monkeypatch.setattr(service, "unit_path", lambda name="": tmp_path / "user" / "liminal-integrator.service")
    assert service.install(settings, said) == 1
    assert said.level("could not be enabled and started") == ["error"] and not said.level("is enabled and started")
    monkeypatch.setattr(service.sys, "platform", "darwin")
    assert service.install(settings, said) == 2 and said.level("only Windows") == ["warn"]
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "off")
    monkeypatch.setattr(service, "stop_event", lambda: NeverSet())  # (its watcher started on any system)
    nothing = threading.Event()
    before = {t for t in threading.enumerate() if t.name == "service-stop-event"}
    assert service.run(settings, said, nothing) == 2 and said.level("nothing to run") == ["warn"]
    nothing.set()  # (1.19.1, the T41 review's n7: its stop-event watcher ends with the test, not with the session)
    for t in {t for t in threading.enumerate() if t.name == "service-stop-event"} - before:
        t.join(2.0)
        assert not t.is_alive()
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "8791")
    monkeypatch.setattr(service, "CHECK_SECONDS", 0.01)
    monkeypatch.setattr(service, "RESTART_SECONDS", 0.01)
    monkeypatch.setattr(lib, "attach_fetcher", lambda db_path, log=print: None)

    def refused(settings, port, **kw):
        raise lib.LinkError("the helper did not answer")
    monkeypatch.setattr(lib, "page", lambda: refused)
    with pytest.raises(lib.LinkError):
        service.run(settings, said, threading.Event())
    level, _, _, exc = said.of("the page could not be served")
    assert level == "error" and "the helper did not answer" in exc
    answers = [None, FakeAttachment("fetcher", lives=1)]
    monkeypatch.setattr(lib, "attach_fetcher", lambda db_path, log=print: answers.pop(0) if answers else
                        FakeAttachment("fetcher"))
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "none")
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    assert service.run(settings, said, stop, daemon=True) == 0
    assert set(said.level("no fetcher answered")) == {"warn"} and set(said.level("the fetcher ended")) == {"warn"}


def test_a_change_not_asked_of_a_platform_that_is_down_is_a_warning(settings, monkeypatch):
    said = Said(terminal.SOURCE, "app")
    app = IntegratorApp(log=said, db_path=settings.db_path)

    def down(body):
        raise lib.Refused(HTTPStatus.SERVICE_UNAVAILABLE, "the platform is not running")
    monkeypatch.setattr(app, "change_on_platform", down)
    with pytest.raises(lib.Refused):
        app.instance_change({"plugin": "sqlite", "action": "new", "name": "x"})
    assert said.level("sqlite new not asked") == ["warn"]


class NeverSet:
    def is_set(self):
        return False

    def close(self):
        pass


# -- the auditors ------------------------------------------------------------------------------------------------------
DAY_MS = 86_400_000
MON, TUE, WED, THU, FRI = (day_start_ms(date(2026, 10, d)) for d in (12, 13, 14, 15, 16))
SAT = day_start_ms(date(2026, 10, 17))


def _with_a_hole(settings, ticker="AAA") -> None:
    def minute(d):
        return {"t": d + 10 * 3_600_000, "o": 10.0, "h": 11.0, "l": 9.0, "c": 10.0, "v": 100, "vw": 10.0, "n": 5}

    def daily(d):
        return {"t": d, "o": 10.0, "h": 11.0, "l": 9.0, "c": 10.0, "v": 5000, "vw": 10.0, "n": 50}
    with lib.Store(settings.db_path) as store:
        store.watch("massive", [ticker], "minute")
        store.upsert_bars("massive", ticker, "minute", 1, [minute(d) for d in (MON, TUE, THU, FRI)])
        store.upsert_bars("massive", ticker, "day", 1, [daily(d) for d in (MON, TUE, WED, THU, FRI)])
        store.add_coverage("massive", ticker, "minute", MON, SAT)
        store.add_coverage("massive", ticker, "day", MON, SAT)


@pytest.fixture
def policy_apart(monkeypatch):
    monkeypatch.setattr(lib, "auditors", lambda: {})
    lib.auditing.set_policy(None)
    yield
    lib.auditing.set_policy(None)
    lib.set_read_only(False)


def test_the_auditors_run_is_a_record_with_its_figures_and_a_mismatch_a_warning(settings, policy_apart, monkeypatch):
    """Undone, the line was info with no fields, a mismatch found too."""
    _with_a_hole(settings)
    said = Said(terminal.SOURCE, "command")
    auditors.run(settings, said, sweep=True)
    level, text, fields, _ = said.of("auditors: sweep: 1 series")
    assert level == "info" and fields["sweep_series"] == 1 and fields["sweep_holes"] >= 1
    monkeypatch.setattr(lib.auditing, "recover", lambda store, run, log: 0)
    monkeypatch.setattr(lib.auditing, "audit_pulls", lambda store, **kw: [Namespace(result="mismatch"),
                                                                          Namespace(result="match")])
    monkeypatch.setattr(lib.auditing, "tidy", lambda store, policy: {"removed": 0})
    monkeypatch.setattr(auditors, "sweep_due", lambda store, policy, now=None: False)
    auditors.run(settings, said)
    level, text, fields, _ = said.of("auditors: cache: 2 pulls audited (1 with a finding)")
    assert level == "warn" and (fields["cache_pulls"], fields["cache_mismatch"]) == (2, 1)


def test_the_auditors_command_writes_its_records_to_its_process_file(folder, settings, policy_apart, capsys):
    """End to end, through the command line: `audit sweep` is app-integrator, kind command, `audit sweep` in each
    record's fields; its run's line is in its process file with its figures, and the header names liminal.log beside
    the database. Undone (Command.of(args) with no command named: the args of `cmd_audit` carry none), it was
    `fetcher sweep`."""
    _with_a_hole(settings)
    assert cli.cmd_audit(Namespace(action="sweep", symbols=[], limit=20), settings) == 0
    assert "sweep: 1 series" in capsys.readouterr().out
    lib.logbook.terminal_end(2.0)
    head, *_ = rows(folder)
    assert head["sources"] == ["app-integrator"] and head["legacy"]
    line = next(r for r in recs(folder) if r["msg"].startswith("auditors: sweep: 1 series"))
    assert (line["source"], line["level"]) == ("app-integrator", "info")
    assert line["fields"]["command"] == "audit sweep" and line["fields"]["sweep_series"] == 1
    timed = next(r for r in recs(folder) if r["msg"].startswith("auditors: sweep: ") and "ms" in r.get("fields", {}))
    assert timed["fields"]["label"] == "auditors: sweep"


# -- 1.19.1: the T41 review's fixes (Desktop/planning/logs/2026-12-05/t41/review.md) ----------------------------------
@pytest.fixture
def windowless(monkeypatch):
    """The bridges as a windowless process gets them (pythonw; a child given DEVNULL, as the fetcher starts the
    auditors): stdout and stderr taken over by the library's line writers, whatever pytest's capture is."""
    from liminal_libs.logbook import bridges

    real = bridges.install
    monkeypatch.setattr(bridges, "install", lambda st, capture=None: real(st, capture=lambda s: True))


class Held:
    host_pid = 4242

    def ask(self, **what):
        return {"ok": True}

    def detach(self):
        pass


def test_a_commands_lines_reach_a_stdout_that_is_not_a_console(folder, settings, monkeypatch, capsys):
    """M1 (Q1 (a)): what `service install` and `request --wait` say through their log reaches a stdout that is a pipe,
    a file or a script's capture (pytest's here), as 1.18.3 printed it; on a person's console it is shown once (printed,
    never echoed again). Undone (the command's emitter with no copy of its own), the piped stdout showed neither."""
    console = io.StringIO()  # (a person's console, as the log thread echoes to it)
    monkeypatch.setattr(lib.logbook, "_console", lambda: console)
    monkeypatch.setattr(service.sys, "platform", "win32")
    monkeypatch.setattr(service, "_call", lambda args: 0)
    assert cli.cmd_service(Namespace(action="install", daemon=False), settings) == 0
    lib.logbook.terminal_end(2.0)
    out = capsys.readouterr().out
    assert out.count("runs `liminal-integrator") == 1 and "[pid " in out and "app-integrator]" in out
    assert "runs `liminal-integrator" not in console.getvalue()
    (rec,) = [r for r in recs(folder) if "runs `liminal-integrator" in r["msg"]]
    assert rec["fields"]["command"] == "service install"
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    monkeypatch.setattr(lib, "attach_fetcher", lambda db_path, log=print: Held())
    monkeypatch.setattr(lib, "wait_for_requests", lambda db, ids, held, log: log("request #1 done, the probe's"))
    assert cli.main(["request", "aapl", "--wait"]) == 0
    assert capsys.readouterr().out.count("request #1 done, the probe's") == 1


def test_the_app_and_the_host_keep_the_console_only_echo(folder, settings, capsys):
    """M1: serve, service run and host (kinds app and host) print nothing of their log on a stdout that is not a
    console (D23's echo, a person's console only). Undone (the copy given to every kind), they printed it."""
    for command, action in (("fetcher", "serve"), ("service", "run"), ("fetcher", "host")):
        lib.logbook.terminal_end(2.0)
        terminal.Command(command, action).log("a line of the app's, the probe's")
    lib.logbook.terminal_end(2.0)
    assert "a line of the app's, the probe's" not in capsys.readouterr().out
    assert len([r for r in recs(folder) if r["msg"] == "a line of the app's, the probe's"]) == 3


def test_a_print_off_a_console_is_masked(folder, capsys):
    """n2: what a command line prints on a stdout or stderr that is not a person's console is masked as its record is
    (logs.Logger.write's L1 rule). Undone, `said` printed the secret as it was."""
    secret = "t41fix-" + "5e" * 12
    assert lib.logbook.register_secret(secret)
    cmd = terminal.Command("fetcher", "pass")
    cmd.said("warn", f"the key {secret} was refused")
    cmd.said("error", f"the key {secret} was refused again", err=True)
    cmd.log(f"the key {secret} in a log line")
    got = capsys.readouterr()
    assert secret not in got.out and secret not in got.err
    assert "was refused" in got.out and "in a log line" in got.out and "refused again" in got.err


def test_said_and_the_auditors_line_are_one_record_each_in_a_windowless_process(folder, windowless, settings,
                                                                                  policy_apart):
    """m1: in a windowless process (the library's capture on stdout and stderr) a line said is one record, and the
    auditors' run (what the fetcher starts with DEVNULL) is one record of its line. Undone (printed outside the
    library's echoing()), each print was a second record (four for two `said`, two for the run)."""
    cmd = terminal.Command("fetcher", "request")
    cmd.said("warn", "no fetcher answered, the probe's")
    cmd.said("error", "the helper did not answer, the probe's", err=True)
    _with_a_hole(settings)
    assert cli.cmd_audit(Namespace(action="sweep", symbols=[], limit=20), settings) == 0
    lib.logbook.terminal_end(2.0)
    got = [(r["level"], r["msg"]) for r in recs(folder) if "the probe's" in r["msg"]]
    assert sorted(got) == [("error", "the helper did not answer, the probe's"),
                           ("warn", "no fetcher answered, the probe's")]
    assert len([r for r in recs(folder) if "sweep: 1 series" in r["msg"]]) == 1


def test_said_and_kept_name_their_callers_line(folder, settings, monkeypatch, capsys):
    """m4: a record said or kept names the line that said it (cli.py's, the test's), never terminal.py's. Undone (the
    emitter's frame), every one named a line inside terminal.py."""
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(["pass"]) == 1
    cmd = terminal.Command("fetcher", "status")
    cmd.kept("warn", "kept, the probe's"); here = f"test_terminals.py:{sys._getframe().f_lineno}"  # noqa: E702
    lib.logbook.terminal_end(2.0)
    got = {r["msg"]: r for r in recs(folder)}
    (nobody,) = [r for m, r in got.items() if m.startswith("no fetcher answered (and none")]
    assert nobody["src"].startswith("cli.py:") and got["kept, the probe's"]["src"] == here


def test_a_page_that_cannot_be_served_is_one_error_record(folder, settings, monkeypatch, capsys):
    """m5: the page's failure is recorded where it failed, with its traceback; the command line prints it and keeps
    no second record. Undone, `main` kept it again (two error records). A settings failure is still kept (no one
    else recorded it: test_a_failure_before_the_settings_is_a_record_of_the_command)."""
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "8791")  # (the page is a stand-in: nothing is served or bound)
    monkeypatch.setattr(service, "CHECK_SECONDS", 0.01)

    def refused(settings, port, **kw):
        raise lib.LinkError("the helper did not answer, the probe's")
    monkeypatch.setattr(lib, "page", lambda: refused)
    assert cli.main(["serve", "--no-browser"]) == 2
    assert capsys.readouterr().err.count("the helper did not answer, the probe's") == 1
    lib.logbook.terminal_end(2.0)
    errors = [r for r in recs(folder) if r["level"] == "error" and "the probe's" in r["msg"]]
    assert len(errors) == 1 and "the helper did not answer" in errors[0]["exc"]


def test_a_page_whose_port_is_taken_is_one_error_record(folder, settings, monkeypatch, capsys):
    """1.19.2 (the T41 verify's not-blocking 1): m5 for any failure of the page, not only LinkError and Behind: a port
    that is taken (an OSError) is recorded where it failed, with its traceback; the command line prints it and returns
    2. Undone (`_run` caught LinkError and Behind only), the OSError went up to the library's excepthook, a second
    error record: 1.19.3 (the O17 review's n2) hands what goes up to that excepthook, as the interpreter does at the
    process's end, and counts the records it keeps. A failure no one recorded still goes up."""
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "8791")  # (the page is a stand-in: nothing is served or bound)
    monkeypatch.setattr(service, "CHECK_SECONDS", 0.01)

    def taken(settings, port, **kw):
        raise OSError(98, "address already in use, the probe's")
    monkeypatch.setattr(lib, "page", lambda: taken)
    code = None
    try:
        code = cli.main(["serve", "--no-browser"])
    except OSError as e:  # (undone: it goes up, and the interpreter would hand it to the library's excepthook)
        from liminal_libs.logbook import bridges
        assert sys.excepthook is bridges._main_hook
        sys.excepthook(type(e), e, e.__traceback__)
    lib.logbook.terminal_end(2.0)
    errors = [r for r in recs(folder) if r["level"] == "error" and "the probe's" in r["msg"]]
    assert len(errors) == 1 and "address already in use" in errors[0]["exc"]
    assert code == 2
    assert capsys.readouterr().err.count("OSError: [Errno 98] address already in use, the probe's") == 1

    def unrecorded(*a, **kw):
        raise RuntimeError("no one recorded this, the probe's")
    monkeypatch.setattr(lib.config, "load_settings", unrecorded)
    with pytest.raises(RuntimeError, match="no one recorded this"):
        cli.main(["status"])


def _fails(f, words: str, where: int = 0) -> None:
    """A tick's failure raised at one of two lines (`where`), handed to the fetcher as its loop does."""
    try:
        if where:
            raise ValueError(words)
        raise ValueError(words)
    except ValueError as e:
        f.tick_failed(e)


def test_a_tick_that_keeps_failing_writes_its_traceback_once(settings, monkeypatch):
    """m6 (Q2 (a)): the first failure of a kind (its type, the line that raised it) is error with its traceback; its
    repeats are counted and said as one error record every FOLD_SECONDS, and at the loop's end. Undone, every
    failing tick wrote its whole traceback (every 2 s: about 80 MB a day)."""
    f, said = _fetcher(settings, monkeypatch)
    said.got.clear()
    clock = lib.lifecycle.FakeClock()
    f.clock = clock
    for n in range(5):
        _fails(f, f"database is locked ({n})")
    f.say_repeats()
    tracebacks = [g for g in said.got if g[3]]
    assert len(tracebacks) == 1 and "database is locked (0)" in tracebacks[0][1] and len(said.got) == 1
    clock.sleep(fetcher.FOLD_SECONDS)
    f.say_repeats()
    level, text, fields, exc = said.got[-1]
    assert (level, fields, exc) == ("error", {"repeats": 4}, None) and "database is locked (4)" in text
    _fails(f, "another line", where=1)  # another kind: its own traceback
    _fails(f, "database is locked (5)")
    f.say_repeats()
    assert len([g for g in said.got if g[3]]) == 2 and len(said.got) == 3
    f.say_repeats(every=True)
    assert said.got[-1][2] == {"repeats": 1}
    said.got.clear()
    monkeypatch.setattr(fetcher, "TICK_SECONDS", 0.001)
    monkeypatch.setattr(lib, "close_instances", lambda: None)
    f.settings = replace(f.settings, read_only=True)  # (nothing claimed or reset on the test's database)
    ticks = [0]

    def tick(store, now):
        ticks[0] += 1
        if ticks[0] >= 20:
            f.stop.set()
        raise sqlite3.OperationalError("database is locked")
    f.tick = tick
    f._run()
    failed = [g for g in said.got if "database is locked" in g[1]]
    assert [bool(g[3]) for g in failed] == [True, False] and failed[-1][2] == {"repeats": 19}


def test_the_failures_remembered_are_bounded_and_the_oldest_said_and_forgotten(settings, monkeypatch):
    """1.19.2 (the T41 verify's not-blocking 3): m6's bound. At most FOLD_KINDS (64) kinds of failure are remembered;
    the 65th forgets the oldest, its repeats said first, so the oldest coming back writes its traceback again.
    Undone (no bound), the 65 kinds were all kept, the oldest's repeats never said and its return a silent repeat."""
    f, said = _fetcher(settings, monkeypatch)
    said.got.clear()
    f.clock = lib.lifecycle.FakeClock()
    kinds = [type(f"Kind{n}", (ValueError,), {}) for n in range(fetcher.FOLD_KINDS + 1)]  # 65 types: 65 kinds

    def fails(kind, words):
        try:
            raise kind(words)
        except ValueError as e:
            f.tick_failed(e)
    for n, kind in enumerate(kinds[:-1]):
        fails(kind, f"kind {n}")
    fails(kinds[0], "kind 0 again")  # one repeat of the oldest, counted
    assert len(f._failing) == fetcher.FOLD_KINDS and len([g for g in said.got if g[3]]) == fetcher.FOLD_KINDS
    said.got.clear()
    fails(kinds[-1], "kind 64")  # the 65th: the oldest said (its one repeat) and forgotten, the new one's traceback
    assert len(f._failing) == fetcher.FOLD_KINDS
    (said_level, said_text, said_fields, said_exc), (level, text, _, exc) = said.got
    assert (said_level, said_fields, said_exc) == ("error", {"repeats": 1}, None) and "kind 0 again" in said_text
    assert level == "error" and "kind 64" in text and exc
    said.got.clear()
    fails(kinds[0], "kind 0 back")  # forgotten: its traceback again (and now kind 1, the oldest, is forgotten)
    assert len(said.got) == 1 and said.got[0][3] and "kind 0 back" in said.got[0][1]
    assert len(f._failing) == fetcher.FOLD_KINDS


def test_mismatches_of_any_part_make_the_auditors_line_a_warning(settings, policy_apart, monkeypatch):
    """m7: the run's line is warn when any part counts mismatches (the cache's today; a sweep's once liminal-libs'
    Sweep.run counts them). Undone (the cache's only), a sweep's mismatch left it info."""
    class Sweep:
        def __init__(self, store, **kw):
            pass

        def run(self, only=None, stop=None):
            return {"series": 1, "days": 5, "pulls": 2, "holes": 0, "absent": 0, "closed": 0, "complete": True,
                    "mismatch": 1}
    monkeypatch.setattr(lib.auditing, "Sweep", Sweep)
    said = Said(terminal.SOURCE, "command")
    auditors.run(settings, said, sweep=True)
    level, _, fields, _ = said.of("auditors: sweep: 1 series")
    assert level == "warn" and fields["sweep_mismatch"] == 1


def test_a_logon_task_whose_start_failed_is_a_warning(settings, monkeypatch):
    """m8: registered, but its start refused: warn, said as not started now. Undone, info, "started now"."""
    said = Said(terminal.SOURCE, "command")
    monkeypatch.setattr(service, "_call", lambda args: 1 if "Start-ScheduledTask" in args[-1] else 0)
    assert service.LogonTask().install(said) == 0
    (level, text, fields, _), = [g for g in said.got if "runs `liminal-integrator" in g[1]]
    assert level == "warn" and "could not be started now (code 1)" in text and "started now:" not in text
    assert fields == {"code": 1}


def test_the_integrators_name_is_inherited_and_checked(monkeypatch):
    """n1: a named fetcher's children (its auditors) inherit LIMINAL_INTEGRATOR_NAME and name it; a name that cannot
    be one is named nowhere. Undone (`--name` only, unchecked), the auditors named none and "no good" was kept."""
    monkeypatch.setenv(fetcher.NAME_VAR, "paper")
    assert terminal.identity("audit", "run").fields == {"command": "audit run", "integrator": "paper"}
    assert terminal.identity("fetcher", "serve", "no good").fields == {}
    monkeypatch.delenv(fetcher.NAME_VAR)
    assert terminal.identity("audit", "run").fields == {"command": "audit run"}


def test_a_command_line_is_a_trace(folder, settings, monkeypatch, capsys):
    """n4 (Q3 (a), D23 §3.7): each command line starts a trace; its records carry it, the next command line's another.
    Undone, they carried none."""
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(["request", "aapl"]) == 1
    assert cli.main(["cancel", "--id", "1"]) == 0
    lib.logbook.terminal_end(2.0)
    got = {r["msg"]: r.get("trace") for r in recs(folder)}
    asked, nobody = got["fetcher request: #1 AAPL"], got["no fetcher answered: the requests wait on its stack for the "
                                                          "next one"]
    assert asked and len(asked["id"]) == 32 and nobody["id"] == asked["id"]
    assert got["#1: cancelled"]["id"] != asked["id"]


class SetEvent:
    def is_set(self):
        return True

    def close(self):
        pass


def test_the_services_helpers_write_through_their_emitters(folder, settings, monkeypatch, tmp_path):
    """The review's m3: the lines no other test held. The stop event's line is a record and reaches a given list
    (Ua); page_url names no old file (Ub); the task's and the unit's failures given a plain callable are said, not an
    AttributeError (Uc, Ud); a FetcherLink's log is an emitter (Ue)."""
    terminal.Command("service", "install")  # (the process's Terminal: the records have a file)
    lines: list[str] = []
    service.watch_stop_event(SetEvent(), threading.Event(), lines.append, every=0.001)
    assert lines and lines[0].startswith("service: asked to stop")
    assert "logs/liminal.log" not in service.page_url(0) and "its log says which" in service.page_url(0)
    monkeypatch.setattr(service, "_call", lambda args: 1)
    assert service.LogonTask().install(lines.append) == 1 and "could not be registered" in lines[-1]
    monkeypatch.setattr(service, "unit_path", lambda name="": tmp_path / "user" / "liminal-integrator.service")
    assert service.UserUnit(settings.db_path).install(lines.append) == 1 and "could not be enabled" in lines[-1]
    assert isinstance(service.FetcherLink(settings.db_path, lines.append).log, lib.logbook.Emitter)
    lib.logbook.terminal_end(2.0)
    got = [(r["level"], r["msg"]) for r in recs(folder)]
    assert ("info", lines[0]) in got and [g for g in got if g[0] == "error" and "could not be registered" in g[1]]


def test_said_after_the_terminal_ended_prints_once(folder, capsys):
    """Uf: with no Terminal running, a line said is printed once (its record has nowhere to go and prints nothing).
    Undone (kept through the emitter's call, which prints when no Terminal runs), it was printed twice."""
    cmd = terminal.Command("fetcher", "cancel")
    lib.logbook.terminal_end(2.0)
    cmd.said("info", "#7: not open, the probe's")
    assert capsys.readouterr().out.count("#7: not open, the probe's") == 1


def test_the_tests_keep_sigint(monkeypatch):
    """n7: the conftest gives back SIGINT too (a service's run in the test's main thread sets its handler): Ctrl+C on
    the run stops pytest. Undone (SIGTERM and SIGBREAK only), the service's handler stayed."""
    import signal

    from conftest import kept_signals

    was = signal.getsignal(signal.SIGINT)
    with kept_signals():
        signal.signal(signal.SIGINT, lambda signum, frame: None)
    assert signal.getsignal(signal.SIGINT) is was
