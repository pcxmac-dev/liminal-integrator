"""1.19.0 (D23, T41; Desktop/planning/logs/2026-12-03/net-logging/design-v2-final.md): the integrator's processes and
command lines as Terminals. Each way in (serve, host, the fetcher's other actions, the service's, the auditors') is a
Terminal of its own source and kind, started before its settings are read; the Fetcher, the Service and the
FetcherLink inherit the base; their failure lines have their levels; the records reach the process file. No process
starts and no port opens here: the hosts, the feeds' runs, the children and the page are stand-ins, and each Terminal
writes the test's own folder. Every test here fails with its change undone (CHANGELOG 1.19.0)."""
from __future__ import annotations

import io
import json
import sqlite3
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
        assert said.level("fetcher: MSFT: could not be assessed") == ["warn"]
    finally:
        store.close()


def test_a_request_taken_back_is_warn_when_it_waits_and_error_when_it_failed(settings, monkeypatch):
    f, said = _fetcher(settings, monkeypatch)
    with lib.Store(settings.db_path) as store:
        a = store.request_put("AAA", by="page", now=NOW)
        b = store.request_put("BBB", by="page", now=NOW)
        assert f._taken_failed(store, a, sqlite3.OperationalError("database is locked"), NOW) is True
        assert f._taken_failed(store, b, RuntimeError("the claims could not be read"), NOW) is False
    assert said.level("fetcher: AAA: waiting") == ["warn"] and said.level("fetcher: BBB: failed") == ["error"]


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
    assert service.run(settings, said, threading.Event()) == 2 and said.level("nothing to run") == ["warn"]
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
