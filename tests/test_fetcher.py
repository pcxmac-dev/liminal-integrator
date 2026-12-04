"""The fetcher (fetcher.py): a stack of requests in front, the plugins behind. It assesses the work
for a symbol over the plugins set up here and holds the runs of the feeds that deliver it; its
standing pass runs once new data can exist. No process starts here: the feeds' runs are fakes."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from liminal_integrator import cli, fetcher, lib

NOW = datetime(2026, 11, 3, 15, 0, tzinfo=timezone.utc)  # a Tuesday, 10:00 ET: the session is on


class FakeAttachment:
    def __init__(self, name, lives=999):
        self.name, self.lives, self.detached, self.host_pid = name, lives, False, 4242
        self.asked: list[dict] = []

    def alive(self):
        if self.detached:
            return False
        self.lives -= 1
        return self.lives >= 0

    def detach(self):
        self.detached = True

    def ask(self, **what):
        self.asked.append(what)
        return {"busy": False} if what.get("status") else {"ok": True}


@pytest.fixture
def settings(tmp_path):
    return replace(lib.config.load_settings(env={"MASSIVE_API_KEY": "k", "TIINGO_API_KEY": "t"}, env_file=None),
                   db_path=tmp_path / "liminal.db")


@pytest.fixture
def runs(monkeypatch):
    """The feeds' runs as the fetcher holds them (lib.feed_run): fakes, by feed."""
    made: dict[str, FakeAttachment] = {}

    def feed_run(name, db_path, log=print):
        made[name] = FakeAttachment(name)
        return made[name]
    monkeypatch.setattr(lib, "feed_run", feed_run)
    monkeypatch.setattr(lib, "history_due", lambda s: False)
    monkeypatch.setattr(lib, "feed_closed", lambda s, n: False)
    monkeypatch.setattr(lib.proc, "run_holders", lambda p: {})
    return made


class Spawned:
    """A stand-in for the extras' or the auditors' process (fetcher._spawn): runs until told TERM (1.14.0: the
    fetcher's end tells it so, and kills it at its deadline)."""

    def __init__(self, args=None):
        self.args, self.code = args, None

    def poll(self):
        return self.code

    def send_signal(self, number):
        self.code = 0

    def kill(self):
        self.code = -9


def _fetcher(settings, monkeypatch):
    log: list[str] = []
    f = fetcher.Fetcher(settings, log.append)
    monkeypatch.setattr(f, "_spawn", lambda args, kind="": Spawned(args))
    f.by_event = False  # the stand-in hears SIGTERM's way (send_signal)
    return f, log


# -- assessing a symbol ------------------------------------------------------------------------
def test_assessing_a_symbol_plans_each_era_to_the_feed_that_delivers_it(settings):
    with lib.Store(settings.db_path) as store:
        for feed in ("massive", "tiingo"):
            store.watch(feed, ["SPCX"], "minute", exchange="XNAS")
        a = fetcher.assess(store, settings, "spcx", now=NOW)
    assert a.symbol == "SPCX" and a.asset == "stock" and a.note == ""
    assert a.jobs and a.feeds and set(a.feeds) <= {"massive", "tiingo"}
    assert all(j["plugin"] in ("massive", "tiingo") and j["resolution"] in ("day", "minute", "second") for j in a.jobs)
    order = [("day", "minute", "second").index(j["resolution"]) for j in a.jobs]
    assert order == sorted(order)  # the user's order: days, then minutes, then seconds
    assert {o["plugin"] for o in a.offers} == {"massive", "tiingo"}
    assert all({"resolution", "since", "latency", "requests", "capacity"} <= set(o) for o in a.offers)
    assert any(j["plugin"] == "tiingo" and j["resolution"] == "day" and j["unique"] for j in a.jobs)  # Tiingo's 1962 days: its alone
    assert json.loads(json.dumps(a.as_dict()))["feeds"] == a.feeds and a.live == []  # live not asked for
    # live asked for too: what can serve its current session, the freshest first (a stream, else requests)
    with lib.Store(settings.db_path) as store:
        live = fetcher.assess(store, settings, "SPCX", kinds=("bars", "live"), now=NOW).live
    assert live and all(plugin in ("massive", "tiingo") and what for plugin, what in live)


def test_a_symbol_nobody_watches_goes_on_the_feeds_that_can_collect_it_first(settings):
    with lib.Store(settings.db_path) as store:
        a = fetcher.assess(store, settings, "MSFT", now=NOW)
        assert a.asset == "stock" and a.feeds
        assert {w["source"] for w in store.watchlist(ticker="MSFT")} == {"massive", "tiingo"}
        no_futures = replace(lib.config.load_settings(env={"TIINGO_API_KEY": "t"}, env_file=None), db_path=settings.db_path)
        none = fetcher.assess(store, no_futures, "NQ1!", now=NOW)  # no feed set up here collects futures (Massive would)
        assert none.feeds == [] and none.note == "no feed set up here collects it" and store.watchlist(ticker="NQ1!") == []


def test_a_symbol_is_assessed_under_its_stored_ticker_however_it_is_typed(settings):
    with lib.Store(settings.db_path) as store:
        store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
        for typed in ("nasdaq:spcx", "SPCX::NASDAQ", " spcx "):
            a = fetcher.assess(store, settings, typed, now=NOW)
            assert a.symbol == "SPCX" and a.asset == "stock" and a.feeds  # its row, not a second one under the typed text
        assert [w["ticker"] for w in store.watchlist(ticker="SPCX")] == ["SPCX"]
        assert store.watchlist(ticker="SPCX::NASDAQ") == [] and store.watchlist(ticker="NASDAQ:SPCX") == []
        fx = fetcher.assess(store, settings, "EUR/USD", now=NOW)
        assert fx.symbol == "EURUSD" and fx.asset == "fx" and store.watchlist(ticker="EURUSD")


def test_a_listing_abroad_goes_to_the_feeds_carrying_its_exchange_and_to_none_otherwise(settings, monkeypatch):
    known = lib.providers()
    monkeypatch.setitem(known, "tiingo", known["tiingo"].with_(exchanges=frozenset({"US", "XSHG", "XSHE"})))
    with lib.Store(settings.db_path) as store:
        a = fetcher.assess(store, settings, "600519.SS", now=NOW)  # Shanghai: Tiingo carries it, Massive does not
        assert a.symbol == "600519.SS" and a.asset == "stock" and a.feeds == ["tiingo"] and a.note == ""
        assert [(j["plugin"], j["resolution"], j["end"], j["unique"]) for j in a.jobs] == [("tiingo", "day", None, True)]  # one job, not the US market's eras
        assert {w["source"] for w in store.watchlist(ticker="600519.SS")} == {"tiingo"}
        assert store.watchlist(ticker="600519.SS")[0]["exchange"] == "XSHG"
        none = fetcher.assess(store, settings, "TSE:7203", now=NOW)  # Tokyo: no feed set up here
        assert none.symbol == "7203.T" and none.feeds == [] and none.note == "no feed set up here carries XTKS listings"
        assert store.watchlist(ticker="7203.T") == []


def test_next_due_is_the_earliest_moment_a_feed_can_have_new_data(settings):
    profiles = {n: p for n, p in lib.feed_profiles(settings).items() if p.assets}
    due = fetcher.next_due(settings, profiles, NOW)
    assert due is not None and due > NOW  # on a Tuesday morning the next session's data is still to come
    assert fetcher.next_due(settings, {}, NOW) is None
    # a feed's listings abroad count by their exchanges' days: Thanksgiving, 10:00 ET, the US closed, Tokyo trading
    thanksgiving = datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc)
    stocks = {n: replace(p, assets={"stock"}) for n, p in profiles.items() if "stock" in p.assets}  # (fx and crypto: always on)
    us = fetcher.next_due(settings, stocks, thanksgiving)
    abroad = fetcher.next_due(settings, stocks, thanksgiving, {"tiingo": {"XTKS"}})
    assert us is not None and thanksgiving < abroad < us  # Tokyo's Thursday is due before the US Friday


# -- requests --------------------------------------------------------------------------------
def test_a_request_is_assessed_collected_on_its_feeds_runs_and_done_once_served(settings, monkeypatch, runs):
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)  # no standing pass here
    store = lib.Store(settings.db_path, check_same_thread=False)
    for feed in ("massive", "tiingo"):
        store.watch(feed, ["SPCX"], "minute", exchange="XNAS")
    r = store.request_put("SPCX", by="chart", now=NOW)
    f.tick(store, NOW)
    row = store.request_get(r["id"])
    assert row["state"] == "collecting" and set(row["plan"]["feeds"]) == set(f.feeds) == set(runs)
    assert "massive" in row["detail"] and "tiingo" in row["detail"]  # on its runs, waiting for them
    assert lib.collector.priority_requests(store, NOW)["SPCX"]["at"] == NOW
    st = f.status()
    assert st["busy"] and st["active"][0]["symbol"] == "SPCX" and st["feeds"] == sorted(runs)
    assert any("asked for it first" in m for m in log)
    f.tick(store, NOW + timedelta(seconds=2))
    assert store.request_get(r["id"])["state"] == "collecting"  # nothing served yet: waiting
    assert "waiting for" in store.request_get(r["id"])["detail"]
    for feed in row["plan"]["feeds"]:
        store.set_synced(feed, "SPCX", NOW + timedelta(seconds=5))
    f.tick(store, NOW + timedelta(seconds=10))
    row = store.request_get(r["id"])
    assert row["state"] == "done" and row["detail"].startswith("served by") and f.active == {}
    assert all(a.detached for a in runs.values()) and f.feeds == {}  # held for nobody any more: let go
    assert lib.read_status(store)["busy"] is False
    store.close()


def test_a_request_fails_when_its_feeds_runs_end_without_serving_it(settings, monkeypatch, runs):
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)
    store = lib.Store(settings.db_path, check_same_thread=False)
    store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
    r = store.request_put("SPCX", by="page", now=NOW)
    f.tick(store, NOW)
    runs["massive"].lives = 0  # its run ended (a cap, a refusal) before serving it
    f.tick(store, NOW + timedelta(seconds=2))
    f.tick(store, NOW + timedelta(seconds=4))
    row = store.request_get(r["id"])
    assert row["state"] == "failed" and "massive: its run ended without it" in row["detail"]
    # a symbol no feed here collects fails at once, with the reason
    r2 = store.request_put("NQ1!", by="page", now=NOW)
    f.settings = replace(lib.config.load_settings(env={"TIINGO_API_KEY": "t"}, env_file=None), db_path=settings.db_path)
    f.tick(store, NOW + timedelta(seconds=6))
    assert store.request_get(r2["id"])["state"] == "failed" and "no feed set up here" in store.request_get(r2["id"])["detail"]
    store.close()


def test_a_cancelled_request_is_dropped_and_one_asked_anew_asks_the_feeds_again(settings, monkeypatch, runs):
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)
    store = lib.Store(settings.db_path, check_same_thread=False)
    store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
    r = store.request_put("SPCX", by="chart", now=NOW)
    f.tick(store, NOW)
    assert r["id"] in f.active
    later = NOW + timedelta(minutes=5)
    store.request_put("SPCX", by="page", now=later)  # asked anew while collecting: asked of the feeds from now
    f.tick(store, later)
    assert lib.collector.priority_requests(store, later)["SPCX"]["at"] == later and f.active[r["id"]]["asked"] == later
    store.request_cancel(r["id"])
    f.tick(store, later + timedelta(seconds=2))
    assert f.active == {} and store.request_get(r["id"])["state"] == "cancelled"
    store.close()


def test_halted_the_requests_wait_and_offline_they_fail(settings, monkeypatch, runs):
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)
    store = lib.Store(settings.db_path, check_same_thread=False)
    store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
    r = store.request_put("SPCX", by="chart", now=NOW)
    lib.collector.set_pause(store, True, NOW, halt=True)
    f.tick(store, NOW)
    assert store.request_get(r["id"])["state"] == "waiting" and runs == {}
    lib.collector.set_pause(store, False, NOW)
    f.settings = replace(settings, offline=True)
    f.tick(store, NOW)
    row = store.request_get(r["id"])
    assert row["state"] == "failed" and "offline" in row["detail"] and "it would ask massive" in row["detail"]
    assert row["plan"]["feeds"] == ["massive"] and runs == {}  # assessed, so the page shows the plan; nothing asked
    r2 = store.request_put("TSE:7203", by="page", now=NOW)
    f.tick(store, NOW + timedelta(seconds=1))
    assert "no feed set up here carries XTKS listings" in store.request_get(r2["id"])["detail"]
    store.close()


def test_a_request_taken_is_never_left_assessing_when_a_step_after_it_raises(settings, monkeypatch, runs):
    """The review of 2026-11-21, item 26: a step after request_next that raised left the request assessing for the
    fetcher's life (not in self.active; request_reset runs only at the start), and `request --wait` waited for ever."""
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)
    store = lib.Store(settings.db_path, check_same_thread=False)
    store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
    real_priority, real_update = lib.collector.request_priority, store.request_update
    busy = {"priority": 1, "update": 0}

    def priority(*a, **k):  # the kv write meeting a busy database, as many times as asked
        if busy["priority"]:
            busy["priority"] -= 1
            raise sqlite3.OperationalError("database is locked")
        return real_priority(*a, **k)

    def update(*a, **k):
        if busy["update"]:
            busy["update"] -= 1
            raise sqlite3.OperationalError("database is locked")
        return real_update(*a, **k)
    monkeypatch.setattr(lib.collector, "request_priority", priority)
    monkeypatch.setattr(store, "request_update", update)
    r = store.request_put("SPCX", by="chart", now=NOW)
    f.tick(store, NOW)  # a busy database: trying again can help, so it waits
    row = store.request_get(r["id"])
    assert row["state"] == "waiting" and "database is locked" in row["detail"] and r["id"] not in f.active
    f.tick(store, NOW + timedelta(seconds=1))  # and the next tick takes it
    assert store.request_get(r["id"])["state"] == "collecting" and r["id"] in f.active
    # the write putting it back meets the same busy database: it is tried again on the next tick, then taken
    r2 = store.request_put("MSFT", by="chart", now=NOW)
    busy.update(priority=1, update=1)
    f.tick(store, NOW + timedelta(seconds=2))
    assert store.request_get(r2["id"])["state"] == "assessing" and f.taken_back
    f.tick(store, NOW + timedelta(seconds=3))
    assert store.request_get(r2["id"])["state"] == "collecting" and r2["id"] in f.active and not f.taken_back
    # a step that trying again cannot help: failed, in the error's words
    monkeypatch.setattr(f, "feeds_elsewhere", lambda: (_ for _ in ()).throw(RuntimeError("the claims could not be read")))
    r3 = store.request_put("AAPL", by="chart", now=NOW)
    f.take_requests(store, NOW + timedelta(seconds=4))
    row = store.request_get(r3["id"])
    assert row["state"] == "failed" and "RuntimeError: the claims could not be read" in row["detail"]
    assert r3["id"] not in f.active and store.request_next(NOW) is None
    store.close()


# -- the standing pass -----------------------------------------------------------------------
def test_the_standing_pass_holds_every_feed_and_waits_for_new_data(settings, monkeypatch, runs):
    monkeypatch.setattr(lib, "history_due", lambda s: True)
    monkeypatch.setattr(lib, "history_run", lambda db, log=print: FakeAttachment("history"))
    monkeypatch.setattr(lib, "feed_closed", lambda s, n: n == "tiingo")  # a closed archive: not run
    f, log = _fetcher(settings, monkeypatch)
    spawned: list[list[str]] = []
    monkeypatch.setattr(f, "_spawn", lambda args, kind="": spawned.append(args) or Spawned(args))
    set_up = {n for n, p in lib.feed_profiles(settings).items() if p.assets}  # with keys, or keyless (the crypto exchanges)
    store = lib.Store(settings.db_path, check_same_thread=False)
    assert f.pass_due(store, NOW)  # never run
    f.tick(store, NOW)
    manual = {n for n in set_up if lib.manual_only(n)}  # a feed whose source forbids automated collection (b3)
    assert set(runs) == set_up - {"tiingo"} - manual and f.by_pass == set(runs) and f.history is not None
    assert "massive" in runs and "tiingo" not in runs
    assert spawned[-1][1:] == ["-m", "liminal_charts", "sync", "--extras-only"]  # the app's module (host.APP_MODULE)
    assert f.next_due is not None and f.next_due > NOW and f.last_pass_at == NOW
    assert any("pass: " in m and "massive" in m and " held" in m and "nothing new before" in m for m in log)
    assert not f.pass_due(store, NOW + timedelta(minutes=5))  # within the hour: not again
    monkeypatch.setattr(fetcher, "pass_hours", lambda: 0.0)
    assert not f.pass_due(store, NOW)  # the hour over, but nothing new can exist before next_due
    assert f.pass_due(store, f.next_due)  # new data can exist now
    run_id = store.start_run("massive", "sync")
    store.finish_run(run_id, 10, 0, "stopped", "request cap reached")
    assert f.pass_due(store, NOW)  # a run stopped short: more to do
    f.ask_pass()
    assert f.pass_asked and f.wake.is_set()
    st = f.status()
    assert st["passFeeds"] == sorted(runs) and st["history"] is True and st["busy"] and st["passHours"] == 0.0
    assert st["name"] == "" and st["plugins"]["selection"] == "all" and "massive" in st["plugins"]["loaded"]
    assert st["plugins"]["leftOut"] == [] and st["plugins"]["unknown"] == []
    f.tick(store, NOW + timedelta(seconds=1))  # the pass asked for: the runs held already go on, held
    assert not f.pass_asked and not runs["massive"].detached
    f.let_go()
    assert all(a.detached for a in runs.values()) and f.feeds == {} and f.by_pass == set() and f.history is None
    # paused: no pass
    lib.collector.set_pause(store, True, NOW, minutes=30)
    assert f.standing_pass(store, NOW)["why"] == "paused"
    store.close()


def test_the_standing_pass_leaves_a_feed_fetching_elsewhere_alone_and_says_which_are_not_set_up(tmp_path, monkeypatch, runs):
    settings = replace(lib.config.load_settings(env={}, env_file=None), db_path=tmp_path / "liminal.db")  # no Massive key
    monkeypatch.setattr(lib.proc, "run_holders", lambda p: {"coinbase": 99})  # Coinbase's run, in another process
    f, log = _fetcher(settings, monkeypatch)
    store = lib.Store(settings.db_path, check_same_thread=False)
    out = f.standing_pass(store, NOW)
    assert "massive" in out["unset"] and "coinbase" in out["going"] and "coinbase" not in runs and "massive" not in runs
    assert "bitstamp" in runs  # keyless: set up by default
    assert any("fetching already: coinbase" in m and "not set up here: " in m and "massive" in m for m in log)
    monkeypatch.setattr(lib.proc, "run_holders", lambda p: {None: 99})  # the whole database locked (its data being moved)
    assert f.standing_pass(store, NOW)["why"] == "the whole database is locked"
    store.close()


def test_the_standing_pass_leaves_a_manual_feed_alone_until_an_import_waits(settings, monkeypatch, runs):
    """1.17.0 (liminal-libs 1.114.0, plugin API 2.5): a feed whose source's terms forbid automated collection is never
    fetched for; its run reads only the files the person imported, so the pass holds it only when an import is newer
    than its latest run, and names it in its line otherwise."""
    waiting = {"bitstamp": False}
    monkeypatch.setattr(lib, "manual_only", lambda name: object() if name == "bitstamp" else None)
    monkeypatch.setattr(lib.manual, "awaiting_load", lambda store, name: waiting.get(name, False))
    f, log = _fetcher(settings, monkeypatch)
    with lib.Store(settings.db_path, check_same_thread=False) as store:
        out = f.standing_pass(store, NOW)
        assert out["manual"] == ["bitstamp"] and "bitstamp" not in runs and "bitstamp" not in out["started"]
        assert "massive" in runs  # the others as before
        assert any("manual downloads only (their sources' terms forbid automated collection), nothing new imported: "
                   "bitstamp" in m for m in log)
        waiting["bitstamp"] = True  # a file imported after its latest run began: its run reads it
        out = f.standing_pass(store, NOW + timedelta(seconds=1))
        assert out["manual"] == [] and "bitstamp" in runs and "bitstamp" in out["started"]
    # a ledger that cannot be read holds nothing on a guess
    monkeypatch.setattr(lib.manual, "awaiting_load", lambda store, name: (_ for _ in ()).throw(sqlite3.OperationalError("x")))
    assert fetcher.Fetcher._import_waiting(None, "bitstamp") is False


def test_a_request_on_a_manual_feed_says_it_reads_the_files_you_imported(settings, monkeypatch, runs):
    monkeypatch.setattr(lib, "manual_only", lambda name: object() if name == "massive" else None)
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)
    with lib.Store(settings.db_path, check_same_thread=False) as store:
        store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
        r = store.request_put("SPCX", by="chart", now=NOW)
        f.take_requests(store, NOW)
        row = store.request_get(r["id"])
        assert row["state"] == "collecting" and "massive" in runs
        assert "massive: manual downloads only: it reads the files you imported (its page lists the ones it still "                "wants)" in row["detail"]


def test_a_run_that_served_the_symbol_in_the_second_it_was_asked_served_it(settings, monkeypatch, runs):
    """1.18.1: a run stamps a symbol synced to the second (Store.set_synced), the fetcher's tick its ask to the
    microsecond. B3's run reads its files in under a second (PETR4.SA opened on the live app, 2026-12-04): served in
    the second it was asked, it read as a run that ended without it, and the request failed ("served by no feed")
    with its bars stored. Fails with the comparison to the microsecond put back."""
    asked = NOW.replace(microsecond=600_000)
    f, log = _fetcher(settings, monkeypatch)
    f.last_pass, f.next_due = time.monotonic(), NOW + timedelta(days=1)
    with lib.Store(settings.db_path, check_same_thread=False) as store:
        store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
        r = store.request_put("SPCX", by="chart", now=asked)
        f.tick(store, asked)
        assert store.request_get(r["id"])["state"] == "collecting" and "massive" in runs
        store.set_synced("massive", "SPCX", asked + timedelta(milliseconds=300))  # stamped NOW's second
        runs["massive"].lives = 0  # and its run ended: it had nothing more to do
        f.tick(store, asked + timedelta(seconds=1))
        row = store.request_get(r["id"])
        assert row["state"] == "done" and row["detail"] == "served by massive", row["detail"]


def test_the_fetcher_answers_its_clients_and_runs_until_its_host_stops_it(settings, monkeypatch, runs):
    monkeypatch.setattr(fetcher, "TICK_SECONDS", 0.05)
    f, log = _fetcher(settings, monkeypatch)
    assert f.handle({"ask": True, "status": True})["pid"] and f.handle({"ask": True, "wake": True}) == {"ok": True}
    assert f.handle({"ask": True, "pass": True}) == {"ok": True} and f.pass_asked
    assert "error" in f.handle({"ask": True, "what": "else"})
    with lib.Store(settings.db_path) as store:
        store.watch("massive", ["SPCX"], "minute", exchange="XNAS")
        r = store.request_put("SPCX", by="cli")
        store.request_next()  # left assessing by a fetcher that died: waiting again at the start
    stop = threading.Event()
    t = threading.Thread(target=f.run, args=(stop,), daemon=True)
    t.start()
    end = time.monotonic() + 5
    while "massive" not in runs and time.monotonic() < end:
        time.sleep(0.02)
    assert "massive" in runs and any("waiting again" in m for m in log)
    stop.set()
    t.join(5)
    assert not t.is_alive() and runs["massive"].detached  # let go at the end
    with lib.Store(settings.db_path) as store:
        assert store.request_get(r["id"])["state"] == "collecting"  # its run let go; taken up by the next fetcher
        assert lib.read_status(store)["feeds"] == []


def test_run_host_runs_the_fetcher_under_its_host_with_no_http_of_its_own(settings, monkeypatch):
    """The user, 2026-11-03: "for the webserver / ports, i just integrator, and charts": the fetcher
    host is the host and the work alone, over its pipe; its status names the integrator's page."""
    seen: dict = {}

    class FakeHost:
        def __init__(self, name, db_path, log=print):
            self.name, self.db_path = name, db_path

        def serve(self, work, secure=None, handle=None):
            seen.update(work=work, handle=handle, secure=secure)
            return "ended"
    monkeypatch.setattr(lib, "Host", FakeHost)
    monkeypatch.setattr(lib, "page", lambda: pytest.fail("the fetcher host serves no page"))
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "none")
    assert fetcher.run_host(settings, lambda m: None) == "ended"
    f = seen["work"].__self__
    assert isinstance(f, fetcher.Fetcher) and seen["handle"] == f.handle and f.host.name == "fetcher" and f.page_url is None
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "8790")
    assert fetcher.page_port() == 8790
    assert fetcher.run_host(settings, lambda m: None) == "ended" and seen["work"].__self__.page_url == "http://127.0.0.1:8790/"
    assert fetcher.run_host(settings, lambda m: None, port=8791) == "ended" and seen["work"].__self__.page_url == "http://127.0.0.1:8791/"
    monkeypatch.setenv("LIMINAL_FETCHER_PORT", "0")
    assert fetcher.page_port() == 0 and fetcher.page_url_of(0) is None


# -- the command line ------------------------------------------------------------------------
def test_the_command_line(settings, monkeypatch, capsys):
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(["status"]) == 0 and "never run" in capsys.readouterr().out
    assert cli.main(["request"]) == 2  # which symbols?
    assert cli.main(["request", "aapl", "nq1!", "--kinds", "bars,live"]) == 1  # no fetcher answers: they wait on the stack
    out = capsys.readouterr().out
    assert cli.main(["request", "twse:2330", "eur/usd"]) == 1 and "2330.TW" in capsys.readouterr().out  # under the stored names
    with lib.Store(settings.db_path) as store:
        assert {r["symbol"] for r in store.request_rows()} >= {"AAPL", "NQ1!", "2330.TW", "EURUSD"}
    assert "#1 AAPL: waiting (bars,live)" in out and "#2 NQ1!: waiting" in out and "wait on its stack" in out
    assert cli.main(["cancel", "--id", "1"]) == 0 and cli.main(["cancel", "--id", "1"]) == 1
    assert cli.main(["fetcher", "status", "--limit", "5"]) == 0
    out = capsys.readouterr().out
    assert "NQ1!" in out and "cancelled" in out
    held = FakeAttachment("fetcher")
    monkeypatch.setattr(lib, "attach_fetcher", lambda db, log=print: held)
    monkeypatch.setattr(lib, "wait_for_fetcher", lambda h, log, every=2.0: None)
    assert cli.main(["pass"]) == 0 and held.asked == [{"pass": True}] and held.detached
    seen = []
    monkeypatch.setattr(fetcher, "run_host", lambda s, log=None, port=None, rescan=None: seen.append(s) or "ended")
    assert cli.main(["host"]) == 0 and seen == [settings]
    args = cli.build_parser().parse_args(["service"])
    assert args.action == "status"


def test_the_fetcher_loads_select_plugins_or_none(settings, runs, monkeypatch):
    """The user, 2026-11-03: "the default case is to load all plugins, however the integrator can be
    loaded with select plugins or none". `--plugins` (lib.select, LIMINAL_PLUGINS_LOADED) names the
    plugins loaded, each with its parts, or none; the status and the log say which were loaded and
    which left out; the standing pass holds the runs of the ones loaded alone."""
    chosen = lib.select("tiingo,nobody")
    assert "tiingo" in lib.providers() and "massive" not in lib.providers() and chosen.unknown == ("nobody",)
    assert "massive" in chosen.left_out and lib.plugins_loaded() == ["tiingo"]
    f, log = _fetcher(settings, monkeypatch)
    st = f.status()
    assert st["plugins"] == {"selection": "tiingo,nobody", "loaded": ["tiingo"], "leftOut": list(chosen.left_out), "unknown": ["nobody"]}
    with lib.Store(settings.db_path) as store:
        out = f.standing_pass(store, NOW)
        assert out["started"] == ["tiingo", "tiingofx"] and "massive" not in out["unset"]  # its part with it; massive not loaded: not even "not set up here"
        lib.select("none")
        assert lib.providers() == {} and lib.plugins_loaded() == [] and f.status()["plugins"]["selection"] == "none"
        assert f.standing_pass(store, NOW)["started"] == []
        store.request_put("SPCX", kinds=["bars"], by="test")
        f.take_requests(store, NOW)
        row = store.request_rows(limit=1)[0]
        assert row["state"] == "failed" and f.active == {}  # no plugin loaded: nothing can collect it
        f.run(stop=_stopped())
    assert any("plugins loaded: none (none asked for)" in m for m in log)
    hosted: list = []
    monkeypatch.setattr(fetcher, "run_host", lambda settings, log=None, port=None, rescan=None: hosted.append(lib.selection().text))
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: settings)
    assert cli.main(["host", "--plugins", "tiingo"]) == 0 and hosted == ["tiingo"] and "tiingo" in lib.providers()
    assert lib.select(None).everything and "massive" in lib.providers()


def _stopped():
    stop = threading.Event()
    stop.set()
    return stop


# -- the plans the plugins' scans found (1.18.0) ---------------------------------------------------------------------
def _future_plan(s) -> tuple[str, int | None]:
    t = lib.config.asset_tier(s.for_source("massive").tier, "future")
    return t.name, t.requests_per_minute


def test_the_fetcher_plans_with_what_the_scans_found_where_you_set_none(settings, monkeypatch, runs):
    """Every liminal_charts command applies the plans the scans found (Scans.apply); the fetcher's assessing, standing
    pass and wake-up did not, so Massive's futures found paid (the user's subscriptions, 2026-12-03) were planned here
    on the free plan's 5 requests a minute and 8 hours' delay."""
    from liminal_libs.sources.registry import Scanned

    store = lib.Store(settings.db_path, check_same_thread=False)
    lib.sourcing.Scans.keep(store, "massive", Scanned((), {"MASSIVE_TIER": "advanced", "MASSIVE_TIER_FUTURES": "advanced"}))
    f, _ = _fetcher(settings, monkeypatch)
    assert _future_plan(f.settings) == ("free", 5)  # the settings as read: the default plan
    planned = f.planned()
    assert _future_plan(planned) == ("advanced", None) and planned.for_source("massive").tier.name == "advanced"
    assert (planned.db_path, planned.read_only, planned.offline) == (settings.db_path, False, False)  # this fetcher's own
    assert f.planned() is planned  # read again only every PLANS_S
    seen = []
    real = fetcher.Assessor
    monkeypatch.setattr(fetcher, "Assessor", lambda store, s, now=None: seen.append(s) or real(store, s, now))
    f.standing_pass(store, NOW)
    assert seen and all(_future_plan(s) == ("advanced", None) for s in seen)  # its pass plans with the scans' plans
    # yours wins: the settings replaced, read again at once
    f.settings = replace(lib.config.load_settings(env={"MASSIVE_API_KEY": "k", "MASSIVE_TIER_FUTURES": "free"}, env_file=None),
                         db_path=settings.db_path)
    assert _future_plan(f.planned()) == ("free", 5) and f.planned().for_source("massive").tier.name == "advanced"
    store.close()


def test_scans_that_cannot_be_read_leave_the_settings_as_they_are(settings, monkeypatch):
    f, log = _fetcher(settings, monkeypatch)

    def broken(s):
        raise sqlite3.DatabaseError("file is not a database")
    monkeypatch.setattr(lib.sourcing.Scans, "apply", staticmethod(broken))
    assert f.planned() is f.settings and any("could not be read" in m for m in log)
