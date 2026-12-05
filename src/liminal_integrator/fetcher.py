"""The fetcher: the program that collects the data and serves it; the chart app is its client.

The user, 2026-11-01: "the fetcher takes a symbol and uses the plugins 'to best effect (efficiency)
price / performance' retrieve all info about the symbol"; "the fetcher uses the plugins that it
knows about to assess the work, and then begin collecting data"; "the fetcher can take a
queue/stack of requests"; "the concept is to be able to use the app, which connects to the fetcher
for database access"; "so the app needs to funnel requests through the fetcher to the databases";
"i can look at the fetcher to see what the data looks like, i can use the 'app' to see what i want
to do".

The fetcher runs as the resident host `fetcher` (liminal_libs.host): one per database, up while
someone holds it (the integrator's page server while a page is in touch, `liminal-integrator serve`
or the app's `sync` by hand, a service that holds it for good: service.py) and gone once nobody
does. It owns the databases' writes, over its pipe alone: the page and the data API are served by
the integrator's own process (service.py, lib.page(): the monitoring views, the plugins, the
exchanges, the news, the globe) at LIMINAL_FETCHER_PORT, and the chart app is a front that funnels
every request of its pages there (the user, 2026-11-03: "for the webserver / ports, i just
integrator, and charts": two listeners on the machine).

Its work (Fetcher.run), between ticks of TICK_SECONDS while it is up:
- the requests (liminal_libs.storage.requests): the newest ask first, then its standing work in
  order. For each it assesses the work over the plugins set up here (`assess`: what each can give
  for the symbol, by cost and capability, from the delivery scheme in liminal_libs.sourcing), asks
  every feed of the plan for the symbol before anything else (collector.request_priority) and holds
  those feeds' runs (the hosts feed-NAME) until each has served it or its run has ended;
- the standing pass: every PASS_HOURS while it is up, once new data can exist (`next_due`: the
  feeds' calendars and their plans' publication delays) or a run stopped short (its caps): every
  feed's run held, the closed months' copy (the host history), the extras (the publishers' due
  feeds, the stores' pass, the composites and derived frames: the app's `sync --extras-only`) in a
  process of their own, and the plugins that fetch on their own through their queue (runner);
- its status in the main file (storage.requests.STATUS_KEY), for every page, and over its pipe
  (`handle`).

The plugins it loads are every plugin found, or the ones it is told (`--plugins twse,tiingo`, or
`none`: liminal_libs.sources.registry's selection, LIMINAL_PLUGINS_LOADED, inherited by every process
it starts); its status says which were loaded and which left out. An integrator of its own
(`--name`, LIMINAL_INTEGRATOR_NAME: the user, 2026-11-03, "multiple integrators can address
databases") runs on its own database (store/data/<name>/liminal.db unless `--db`) with its own page
port and plugins, beside the one and only; the host `fetcher` is one per database, so each database
has one fetcher, and the machine's ledgers (a key's uses) are shared by key, whichever spends them.
"""
from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import lib, terminal

HOST = lib.FETCHER
KINDS = lib.KINDS  # what a request can ask about a symbol today (the contract's verbs bring the rest)
TICK_SECONDS = 2.0  # the loop looks at its requests and runs this often
FOLD_SECONDS = 600.0  # a tick failing the same way: its traceback once, then its repeats counted this often
FOLD_KINDS = 64  # the distinct failures of the tick remembered (the oldest forgotten first)
PASS_HOURS = 1.0  # the standing pass, at most this often (LIMINAL_SYNC_HOURS)
PAGE_PORT = 8785  # its page and data API (LIMINAL_FETCHER_PORT; 0: a free one; none: no page)
NAME_VAR = "LIMINAL_INTEGRATOR_NAME"  # this integrator's name when it is not the only one (an instance of its own)
SERVE_TIMEOUT_S = 6 * 3600  # a request whose feeds have not served it by then has failed
STATUS_EVERY_S = 30.0  # the status written at least this often while something goes on
SWEEP_LOOK_S = 60.0  # whether the auditors' sweep is due is looked at this often (auditors.py)
PLANS_S = 60.0  # the plans the plugins' capability scans found are read again this often (Fetcher.planned)
OWNER = "integrator"  # the owner the extras and the auditors are written under in the process ledger (lifecycle)
CHILD_STOP_S = 10.0  # the extras and the auditors are given this long to stop when asked, then killed with their trees
STOP_VAR = "LIMINAL_STOP_EVENT"  # a child's own stop event (Windows), named in its environment (listen_for_stop)
Log = Callable[[str], None]


# What a fetcher that can serve requests says of itself on its database (claims.present): another installation's
# fetcher there (the suite inside WSL, on Windows' database) cannot look this process up, and reads this instead
AT_WORK = "the fetcher"
NOT_FETCHING = "the fetcher (offline or reading only)"


def pass_hours() -> float:
    try:
        return float(lib.config.setting("LIMINAL_SYNC_HOURS") or PASS_HOURS)
    except ValueError:
        return PASS_HOURS


def page_port() -> int | None:
    """The port of the fetcher's page and data API (0: a free one; none, off: no page at all)."""
    raw = (lib.config.setting("LIMINAL_FETCHER_PORT") or "").strip().lower()
    if raw in ("none", "off"):
        return None
    try:
        return int(raw) if raw else PAGE_PORT
    except ValueError:
        return PAGE_PORT


def instance_name() -> str:
    """This integrator's name (LIMINAL_INTEGRATOR_NAME): "" for the one and only, else the name it was
    installed or served under (`--name`), on a database of its own."""
    return (lib.config.setting(NAME_VAR) or "").strip()


def check_name(name: str) -> str:
    """A name an integrator can be installed under: letters, digits, `-` and `_` (up to 40, the first
    a letter or digit): a task's or a unit's name, a folder's. ValueError otherwise."""
    if not name or len(name) > 40 or not name[0].isalnum() or not all(c.isalnum() or c in "-_" for c in name):
        raise ValueError(f"an integrator's name is letters, digits, - and _ (up to 40), not {name!r}")
    return name


def instance_db(name: str) -> Path:
    """The database an integrator named `name` runs on unless told another (`--db`): a folder of its
    own in the data folder (store/data/<name>/liminal.db), its feeds' files beside it."""
    return lib.layout.data_dir() / check_name(name) / lib.layout.MAIN


def plugins_state() -> dict:
    """The plugins this process loaded (lib.plugins_loaded) and the selection that applied
    (lib.selection: `--plugins`, LIMINAL_PLUGINS_LOADED): all, the names, or none."""
    chosen = lib.selection()
    return {"selection": chosen.text, "loaded": lib.plugins_loaded(), "leftOut": list(chosen.left_out),
            "unknown": list(chosen.unknown)}


def plugins_line(state: dict) -> str:
    """One line on the plugins loaded, for the log, the status and the page."""
    loaded = ", ".join(state.get("loaded") or []) or "none"
    asked = state.get("selection") or "all"
    return (f"plugins loaded: {loaded}" + (f" ({asked} asked for)" if asked != "all" else "")
            + (f"; left out: {', '.join(state['leftOut'])}" if state.get("leftOut") else "")
            + (f"; unknown: {', '.join(state['unknown'])}" if state.get("unknown") else ""))


def next_due(settings, profiles: dict, now: datetime, exchanges: dict[str, set[str]] | None = None) -> datetime | None:
    """The earliest moment any feed set up here can have new data (freshness.expected, per feed
    and asset class on its plan; a feed's stocks listed outside the US by their exchanges' days:
    `exchanges` is {feed: {MIC}}, Store.watch_exchanges): the standing pass waits for it. None:
    not known."""
    due = []
    for name, p in profiles.items():
        try:
            tier = settings.for_source(name).tier
        except Exception:  # noqa: BLE001 - a feed not set up here says nothing
            continue
        for asset in sorted(p.assets):
            abroad = sorted((exchanges or {}).get(name, ())) if asset == "stock" else []
            for exchange in (None, *abroad):
                e = lib.freshness.expected(lib.freshness.hours(name, asset), tier, now, exchange)
                if e.next_due is not None:
                    due.append(e.next_due)
    return min(due) if due else None


def _aware(t: datetime | None) -> datetime | None:
    return t.replace(tzinfo=timezone.utc) if t is not None and t.tzinfo is None else t


def _where(held) -> str:
    """Where another's run of a feed goes on, in words: on the other installation, or in a process of this one."""
    return f"in process {held.pid}" if held.mine else f"on {held.instance}"


# -- assessing a symbol ------------------------------------------------------------------------
@dataclass
class Assessment:
    """What the plugins can do for one symbol, and the plan: each job (an era of one resolution in
    one market) to the plugin that delivers it by the scheme (sourcing: unique eras to the only
    plugin that has them, common ones to the plugin finishing soonest within its caps)."""
    symbol: str
    asset: str | None
    offers: list[dict] = field(default_factory=list)  # what each plugin can give: resolution, since, latency, cost
    jobs: list[dict] = field(default_factory=list)  # the plan, in the user's order: days, minutes, seconds
    feeds: list[str] = field(default_factory=list)  # the plugins of the plan, in order
    live: list[list[str]] = field(default_factory=list)  # [(plugin, what)] for the current session, freshest first
    note: str = ""  # why nothing can be done, when nothing can
    retired: str | None = None  # no longer listed since this day: its history completed, no new data asked for

    def as_dict(self) -> dict:
        return {"symbol": self.symbol, "asset": self.asset, "offers": self.offers, "jobs": self.jobs,
                "feeds": self.feeds, "live": self.live, "note": self.note, "retired": self.retired}


class Assessor:
    """What the plugins set up here can do for a symbol, and when any of them can have new data: the
    feed profiles (lib.feed_profiles) read once for a moment, with the store and the settings; one
    per tick of the fetcher (take_requests, standing_pass), one per command."""

    def __init__(self, store, settings, now: datetime | None = None):
        self.store, self.settings = store, settings
        self.now = now or datetime.now(timezone.utc)
        self.profiles = {n: p for n, p in lib.feed_profiles(settings).items() if p.assets}

    def assess(self, symbol: str, kinds=("bars",)) -> Assessment:
        """Assess the work for `symbol` (as typed: SPCX::NASDAQ, EUR/USD, TSE:7203; the assessment is
        under the stored ticker, SPCX, EURUSD, 7203.T) over the plugins set up here. A symbol nobody
        watches yet goes on the watchlist of every feed that can collect it first; then each feed's
        offers for its asset class (the standing scheme's), and the plan's jobs to the feeds holding it."""
        store, now, profiles = self.store, self.now, self.profiles
        spec = lib.resolve(symbol)
        symbol = spec.ticker
        today = now.astimezone(lib.ET).date()
        rows = store.watchlist(ticker=symbol)
        if not rows:
            for name, p in profiles.items():
                if spec.asset in p.assets and lib.supports(name, spec):
                    store.watch_spec(name, spec)
            rows = store.watchlist(ticker=symbol)
        if not rows:
            abroad = spec.asset == "stock" and lib.is_foreign(spec.exchange)
            return Assessment(symbol, None, note=f"no feed set up here carries {spec.exchange} listings" if abroad
                              else "no feed set up here collects it")
        asset = rows[0]["asset"]
        # A retired symbol (no longer listed) is held too: the user, 2026-11-02: "if however, the retired
        # stock data is still available on any of the sources, complete the retired symbol". Its feeds'
        # runs fill what history they still have and ask for nothing after its last listed day
        # (collector.retired_end); the app asks for it only while some feed's history is incomplete.
        retired = max((str(r["retired_on"]) for r in rows if r.get("retired_on")), default=None) \
            if all(r.get("retired_on") for r in rows) else None
        holding = [r["source"] for r in rows
                   if r["source"] in profiles and asset in profiles[r["source"]].assets and r.get("closed_at") is None]
        scheme = lib.sourcing.Scheme.standing(store, profiles, now)
        offers = []
        for o in scheme.offers:
            if o.asset != asset or o.source not in holding:
                continue
            years = max((today - o.since).days, 0) / 365.25
            offers.append({"plugin": o.source, "resolution": o.resolution, "market": o.market, "since": o.since.isoformat(),
                           "latency": o.latency, "requests": round(o.requests(years), 1), "capacity": round(o.capacity, 1)})
        jobs = []
        for e in scheme.eras:
            if e.asset != asset:
                continue
            first = next((s for s in e.sources if s in holding), None)
            if first is None:
                continue
            jobs.append({"plugin": first, "resolution": e.resolution, "market": e.market, "start": e.start.isoformat(),
                         "end": e.end.isoformat() if e.end else None, "unique": e.unique,
                         "days": round(e.days.get(first, 0.0), 3)})
        if spec.asset == "stock" and lib.is_foreign(spec.exchange):
            # a listing abroad: the eras are the US market's cuts between feeds that do not carry it, so
            # each holding feed's work is one job per resolution, from its earliest era on (600519.SS on
            # Tiingo showed three day eras cut at Massive's and Alpaca's starts: 2026-11-03)
            merged: dict[tuple, dict] = {}
            for j in jobs:
                key = (j["plugin"], j["resolution"], j["market"])
                was = merged.get(key)
                if was is None:
                    merged[key] = {**j, "unique": True}
                else:
                    was["start"] = min(was["start"], j["start"])
                    was["end"] = None if was["end"] is None or j["end"] is None else max(was["end"], j["end"])
                    was["days"] = round(was["days"] + j["days"], 3)
            jobs = list(merged.values())
        order = {r: i for i, r in enumerate(lib.sourcing.JOBS)}
        jobs.sort(key=lambda j: (order.get(j["resolution"], len(order)), j["start"]))
        feeds = list(dict.fromkeys(j["plugin"] for j in jobs))
        live = [[s, w] for s, w in scheme.live.get(asset, []) if s in holding and not retired] if "live" in kinds else []
        note = "" if feeds else ("no plugin set up here delivers its history" if holding
                                 else "its feeds are closed, or not set up here")
        return Assessment(symbol, asset, offers, jobs, feeds, live, note, retired)

    def next_due(self, exchanges: dict[str, set[str]] | None = None) -> datetime | None:
        """The earliest moment any feed set up here can have new data (next_due)."""
        return next_due(self.settings, self.profiles, self.now, exchanges)


def assess(store, settings, symbol: str, kinds=("bars",), now: datetime | None = None) -> Assessment:
    """A symbol assessed once (Assessor.assess): the feed profiles read for it alone."""
    return Assessor(store, settings, now).assess(symbol, kinds)


def _failure_of(e: BaseException) -> tuple:
    """A failure told from another by its type and the line that raised it (its words may differ each time)."""
    tb = e.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    where = (tb.tb_frame.f_code.co_filename, tb.tb_lineno) if tb is not None else (None, None)
    return (type(e).__module__, type(e).__qualname__, *where)


# -- the fetcher ---------------------------------------------------------------------------------
class Fetcher(lib.Terminal):
    """The fetcher's work and state (one per process: the host `fetcher`). A Terminal (1.19.0, D23 T41): `log` its
    emitter, source host-fetcher (a given emitter kept as it is; a plain callable an extra output beside the records);
    a line that reports a failure has its level (warn, error, error with its traceback)."""

    def __init__(self, settings, log: Log = print, db_path: Path | None = None, login=None):
        from .app import IntegratorApp  # app.py imports lib; nothing of the fetcher

        self.settings = settings
        self.db_path = Path(db_path or settings.db_path)
        self.log = terminal.emitter(log, terminal.HOST_SOURCE, "host")
        # The integrator as an app of the frame (app.py): its plugins, attached at the host's start
        # (run_host) with its login, the one way to their keys (the user environment until a daemon
        # holds a login session of its own). 1.16.0: with this fetcher's database, so its database plugins speak of
        # the same data folder when a store's pick names one of their instances (liminal-libs 1.91.0 stores.py: the
        # instance is opened through its plugin's `open`, here, in this process).
        # (T41: the app's own source, app-integrator, which its plugins' records name as their app; a test's list given
        # as `log` is passed on)
        self.app = IntegratorApp(log=terminal.app_log(log), login=login, db_path=self.db_path)
        self.app.fetcher = self  # one of its parts (IntegratorApp.parts): its writes secured before its plugins end
        self.login = self.app.login
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.lock = threading.RLock()
        self.feeds: dict[str, object] = {}  # feed -> its run's attachment (liminal_libs.host), held
        self.by_pass: set[str] = set()  # the feeds the standing pass holds (until their runs end)
        self.history = None  # the closed months' copy, held
        self.extras = None  # the extras' process
        self.auditors = None  # the auditors' process (auditors.py): the sweep, and an audit asked for
        # How the extras and the auditors are started and told to stop (1.14.0, Monday list item 38): lifecycle.spawn,
        # tied to this process (its job object on Windows, PR_SET_PDEATHSIG on Linux), each with a stop event of its
        # own on Windows (a console-less pythonw hears no signal), SIGTERM elsewhere. A test's stand-ins replace these.
        self.spawner = lib.lifecycle.spawn
        self.by_event = os.name == "nt"
        self.make_event = lib.lifecycle.StopEvent
        self.set_event = lib.lifecycle.set_stop_event
        self.stop_events: dict[int, object] = {}  # id(child) -> the stop event held for it (Windows)
        self.clock, self.sleep = time.monotonic, time.sleep  # what the children's end is timed by
        self._spawned = 0
        self.running = False  # run is at work (its writes not yet secured)
        self.ended = threading.Event()  # set once run's end has secured its writes (signal waits for it)
        self.audit_asks: dict[int, bool] = {}  # an audit asked for -> whether a process was started for it
        self._sweep_looked = 0.0  # when the sweep was last looked at for being due (monotonic)
        self._planned: tuple | None = None  # (the settings, when, them with the scans' plans): Fetcher.planned
        self.workers: threading.Thread | None = None  # the plugins that fetch on their own
        self.active: dict[int, dict] = {}  # request id -> its symbol, feeds, when asked, its detail
        self.taken_back: dict[int, tuple[str, str]] = {}  # a request taken whose step raised -> (state, detail) still to write
        self.last_pass: float | None = None
        self.last_pass_at: datetime | None = None
        self.next_due: datetime | None = None
        self.pass_asked = False
        self.page_url: str | None = None
        self.host = None  # the Host serving this fetcher (its clients, for the status)
        self.ticks = 0
        self._failing: dict[tuple, list] = {}  # a tick's failure (its type, where raised) -> [since, repeats, words]
        self._status_at = 0.0
        self._status_last: str | None = None

    def planned(self):
        """The settings with the plans the plugins' capability scans found, each where the user set none
        (lib.sourcing.Scans.apply, as every liminal_charts command applies them at its start; 1.18.0). The feeds'
        runs always had them (each is a liminal_charts process); the fetcher's own assessing, standing pass and wake-up
        (next_due) saw only the user's or the default plans, so a plan the scan found paid (Massive's futures, the
        user's 2026-12-03 subscriptions) was planned here as free. Read again every PLANS_S, and at once when the
        settings are replaced; the database, reading and offline settings stay this fetcher's own. A scan that cannot
        be read: the settings as they are."""
        now = time.monotonic()
        held = self._planned
        if held is not None and held[0] is self.settings and now - held[1] < PLANS_S:
            return held[2]
        s = self.settings
        try:
            out = lib.sourcing.Scans.apply(s)
        except Exception as e:  # noqa: BLE001 - the scans kept are a help; fetching goes on without them
            self.log.warn(f"fetcher: the plugins' scanned plans could not be read ({type(e).__name__}: {e}); your "
                          "settings as they are")
            out = s
        if out is not s:
            from dataclasses import replace

            out = replace(out, db_path=s.db_path, read_only=s.read_only, offline=s.offline)
        self._planned = (s, now, out)
        return out

    # -- what clients ask (the host's handle, and the fetcher's own page) -------------------------
    def wake_up(self) -> None:
        self.wake.set()

    def ask_pass(self) -> None:
        """A standing pass now (resuming fetching, `sync` by hand, the page)."""
        with self.lock:
            self.pass_asked = True
        self.wake.set()

    def handle(self, msg: dict) -> dict:
        if msg.get("status"):
            return self.status()
        if msg.get("pass"):
            self.ask_pass()
            return {"ok": True}
        if msg.get("wake"):
            self.wake_up()
            return {"ok": True}
        return {"error": "nothing to ask the fetcher: status, pass or wake"}

    def status(self) -> dict:
        with self.lock:
            feeds = {n: a for n, a in self.feeds.items() if a is not None}
            return {
                "pid": os.getpid(), "page": self.page_url, "name": instance_name(), "plugins": plugins_state(),
                "busy": bool(self.active or feeds or self.pass_asked or (self.history is not None and self._alive(self.history))),
                "active": [{"id": i, "symbol": a["symbol"], "feeds": a["feeds"], "detail": a.get("detail")}
                           for i, a in self.active.items()],
                "feeds": sorted(feeds), "passFeeds": sorted(self.by_pass),
                "history": self.history is not None and self._alive(self.history),
                "auditors": self.auditors is not None and self.auditors.poll() is None,
                "lastPass": self.last_pass_at.isoformat(timespec="seconds") if self.last_pass_at else None,
                "nextDue": self.next_due.isoformat(timespec="seconds") if self.next_due else None,
                "passHours": pass_hours(), "clients": self.host.clients() if self.host is not None else [],
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }

    # -- the loop ------------------------------------------------------------------------------
    def run(self, stop: threading.Event | None = None) -> None:
        """The fetcher's work until `stop` (the host's: its clients gone). Its own store, opened
        here and closed at the end; the feeds' runs let go at the end (each stops at its next
        request)."""
        if stop is not None:
            self.stop = stop
        self.ended.clear()
        self.running = True
        try:
            self._run()
        finally:
            self.running = False
            self.ended.set()

    def _run(self) -> None:
        store = lib.Store(self.db_path, check_same_thread=False)
        here = None
        try:
            name = instance_name()
            self.log(f"fetcher{' ' + name if name else ''}: {plugins_line(plugins_state())}")
            s = self.settings
            if not s.read_only:  # at work here, for whoever else is on this database (nothing written when reading only)
                here = lib.claims.present(self.db_path, what=NOT_FETCHING if s.offline else AT_WORK, log=self.log)
            # only what a fetcher that is gone left: another at work keeps its own (reading only: nothing is written)
            n = 0 if s.read_only else store.request_reset()
            if n:
                self.log(f"fetcher: {n} request(s) left by the fetcher before: waiting again")
            while not self.stop.is_set():
                now = datetime.now(timezone.utc)
                try:
                    self.tick(store, now)
                except Exception as e:  # noqa: BLE001 - a tick's failure is logged, with its traceback; the next comes
                    self.tick_failed(e)
                self.say_repeats()
                self.wake.wait(TICK_SECONDS)
                self.wake.clear()
        finally:
            self.say_repeats(every=True)
            self.let_go()
            try:
                self.write_status(store, datetime.now(timezone.utc), force=True)
            except Exception:  # noqa: BLE001 - the status is a courtesy at the end
                pass
            if here is not None:
                try:
                    lib.claims.release(self.db_path, here)
                except Exception:  # noqa: BLE001 - given back at exit all the same
                    pass
            store.close()
            # 1.16.0: the connections this process kept to the instances its plugins' picks name (a PostgreSQL or
            # MariaDB database, a MongoDB server the user added) closed with its store, each after its last write
            try:
                lib.close_instances()
            except Exception:  # noqa: BLE001 - one that will not close is gone with the process
                pass

    def signal(self, sig, deadline: float, sender=None) -> dict:  # noqa: ARG002 - the lifecycle's signature
        """Told to end as a part of its app (1.14.0; IntegratorApp.parts, told before the plugins): TERM ends the
        loop and waits, until `deadline`, for its end to have let go of the runs, ended the extras and the auditors
        and closed its store, so its writes are secured before the plugins are let go; KILL ends the extras' and the
        auditors' trees first, then the same."""
        sig = lib.lifecycle.Signal.of(sig)
        if sig is lib.lifecycle.Signal.KILL:
            self.end_children(timeout=0)
        self.stop.set()
        self.wake.set()
        if self.running:
            self.ended.wait(lib.lifecycle.left(deadline))
        return {"name": "fetcher", "signal": sig.value, "ended": not self.running}

    def tick(self, store, now: datetime) -> None:
        self.ticks += 1
        self.take_requests(store, now)
        self.check_active(store, now)
        self.check_auditors(store, now)
        if self.pass_due(store, now):
            # its planning's time (liminal-libs 1.115.0): the feeds' runs it starts go on in their own processes,
            # each timed there (`sync <feed>: its run`)
            with lib.timed(self.log, "fetcher: its pass planned and started"):
                self.standing_pass(store, now)
        self.settle_feeds()
        self.write_status(store, now)

    # -- requests ------------------------------------------------------------------------------
    def take_requests(self, store, now: datetime) -> None:
        """Every waiting request taken: assessed, its feeds asked for the symbol first and their
        runs held. Halted: they wait (a pause leaves the asks their fetches). One whose step raises is never
        left assessing: waiting again or failed (_taken_failed)."""
        self.settle_taken_back(store, now)
        paused = lib.collector.pause_state(store, now)
        if paused and paused.get("halt"):
            return
        s = self.planned()  # 1.18.0: the scans' plans too
        if s.read_only:
            return  # reading only (LIMINAL_READONLY): a request is another fetcher's to take; nothing is written here
        if s.offline and self.fetcher_elsewhere():
            return  # this one could only refuse them: they are left to the fetcher that can serve them
        assessor = None  # the profiles read once for the tick, when a request comes
        while (r := store.request_next(now)) is not None:
            try:
                if r["kinds"] == (lib.AUDIT,):  # an audit asked for (1.13.0): the auditors' to take, not a feed's run's
                    store.request_update(r["id"], state="collecting", detail="handed to the auditors", now=now)
                    with self.lock:
                        self.audit_asks[r["id"]] = False
                    self.log(f"fetcher: an audit asked for ({r['by']}): {r['symbol']}")
                    continue
                kinds = r["kinds"]
                if lib.AUDIT in kinds:
                    # bars and an audit in one request (`request --kinds bars,audit`, or an audit joined onto the
                    # symbol's open fetch): until 1.13.3 only a request of the audit alone reached the auditors and
                    # the audit was lost (the review of 2026-11-21, item 26). The audit is asked of the auditors as a
                    # request of its own, as the page asks it, and this one fetches the rest
                    audit = store.request_put(r["symbol"], kinds=(lib.AUDIT,), by=r["by"], now=now)
                    kinds = tuple(k for k in kinds if k != lib.AUDIT) or ("bars",)
                    self.log(f"fetcher: {r['symbol']}: the audit asked with it is request #{audit['id']}")
                if s.offline:
                    # offline: assessed all the same (no request: the plugins' records and the watchlist), so
                    # the page shows which feeds would be asked (the user, 2026-11-03: going through the UI
                    # plugin by plugin on an offline copy)
                    try:
                        assessor = assessor or Assessor(store, s, now)
                        plan = assessor.assess(r["symbol"], kinds).as_dict()
                    except Exception:  # noqa: BLE001 - the plan is a courtesy here
                        plan = None
                    asked = f"; it would ask {', '.join(plan['feeds'])}" if plan and plan.get("feeds") else \
                        f"; {plan['note']}" if plan and plan.get("note") else ""
                    store.request_update(r["id"], state="failed", plan=plan, now=now,
                                         detail="nothing fetched: this fetcher is offline (LIMINAL_OFFLINE)" + asked)
                    continue
                try:
                    assessor = assessor or Assessor(store, s, now)
                    a = assessor.assess(r["symbol"], kinds)
                except Exception as e:  # noqa: BLE001 - this request fails; the next goes on
                    store.request_update(r["id"], state="failed", detail=f"could not be assessed: {type(e).__name__}: {e}", now=now)
                    # (1.19.1, the T41 review's m9: an unexpected failure, error with its traceback)
                    self.log.exception(f"fetcher: {r['symbol']}: could not be assessed: {type(e).__name__}: {e}",
                                       request=r["id"])
                    continue
                if not a.feeds:
                    store.request_update(r["id"], state="failed", plan=a.as_dict(), detail=a.note or "nothing to collect", now=now)
                    self.log.warn(f"fetcher: {r['symbol']}: {a.note or 'nothing to collect'}", request=r["id"])
                    continue
                lib.collector.request_priority(store, a.symbol, now)
                # a feed another installation is fetching is not started here (its run would be refused): that run
                # reads the same stack and takes the symbol next
                away = self.feeds_held_by_others()
                there = [name for name in a.feeds if name in away]
                held = [name for name in a.feeds if name not in away and self.hold_feed(name)]
                detail = f"on {', '.join(held)}" if held else "" if there else "no feed's run could be started"
                hand = [name for name in a.feeds if lib.manual_only(name)]
                if hand:  # 1.17.0: nothing is fetched for them; their runs read the files the person imported
                    detail += ("; " if detail else "") + "; ".join(
                        f"{name}: manual downloads only: it reads the files you imported (its page lists the ones it "
                        "still wants)" for name in hand)
                if there:
                    detail += ("; " if detail else "") + ", ".join(f"{name} fetching {_where(away[name])}" for name in there)
                if a.retired:
                    detail += f" (retired since {a.retired}: its history completed, no new data asked for)"
                store.request_update(r["id"], state="collecting", plan=a.as_dict(), detail=detail, now=now)
                with self.lock:
                    self.active[r["id"]] = {"symbol": a.symbol, "feeds": a.feeds, "asked": now, "asked_iso": r["asked_at"],
                                            "since": time.monotonic(), "detail": detail, "away": set(there)}
                self.log(f"fetcher: {a.symbol} ({r['by']}): {', '.join(a.feeds)} asked for it first"
                         + (f"; live from {a.live[0][0]}" if a.live else ""))
            except Exception as e:  # noqa: BLE001 - never left assessing (the review of 2026-11-21, item 26)
                if self._taken_failed(store, r, e, now):
                    break  # a busy database: the rest wait for the next tick too

    def tick_failed(self, e: Exception) -> None:
        """A tick that raised (called in its `except`). 1.19.1 (the T41 review's m6, Q2 (a)): the first time a failure
        is seen (its type and the line that raised it), error with its traceback; its repeats are counted and said as
        one error record with their count every FOLD_SECONDS (say_repeats), so a tick that keeps failing (a database
        locked or closed under it) writes one traceback, not one every TICK_SECONDS (43,200 a day, about 80 MB)."""
        words = f"fetcher: {type(e).__name__}: {e}"
        key = _failure_of(e)
        seen = self._failing.get(key)
        if seen is not None:
            seen[1] += 1
            seen[2] = words
            return
        if len(self._failing) >= FOLD_KINDS:  # the oldest forgotten (its repeats said first)
            oldest = next(iter(self._failing))
            self._say(self._failing.pop(oldest))
        self._failing[key] = [self.clock(), 0, words]
        self.log.exception(words)

    def say_repeats(self, every: bool = False) -> None:
        """The repeats counted of each failure of the tick, said once FOLD_SECONDS have passed since they began to be
        counted (`every`: all of them now, the loop's end)."""
        now = self.clock()
        for seen in self._failing.values():
            if seen[1] and (every or now - seen[0] >= FOLD_SECONDS):
                self._say(seen, now)

    def _say(self, seen: list, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        if seen[1]:
            self.log.error(f"{seen[2]} ({seen[1]} more time{'s' if seen[1] != 1 else ''} in "
                           f"{now - seen[0]:.0f} s; its traceback above, once)", repeats=seen[1])
        seen[0], seen[1] = now, 0

    def _taken_failed(self, store, r: dict, e: Exception, now: datetime) -> bool:
        """A request taken whose next step raised. Until 1.13.2 it stayed assessing for the fetcher's life (the
        review of 2026-11-21, item 26): it was not in self.active, request_reset runs only at the start, so
        `request --wait` waited for ever. A busy database is waiting again, for the next tick, since trying again
        can help; anything else fails, in the error's words. True: it waits."""
        retry = isinstance(e, sqlite3.OperationalError) and any(w in str(e).lower() for w in ("locked", "busy"))
        state, detail = ("waiting", f"to be taken again: {e}") if retry else \
            ("failed", f"could not be started: {type(e).__name__}: {e}")
        with self.lock:
            self.active.pop(r["id"], None)
            self.audit_asks.pop(r["id"], None)
            self.taken_back[r["id"]] = (state, detail)
        words = f"fetcher: {r['symbol']}: {state}: {type(e).__name__}: {e}"
        if retry:  # a busy database: it waits for the next tick
            self.log.warn(words, request=r["id"])
        else:  # (1.19.1, the T41 review's m9: unexpected, error with its traceback; called in the `except`)
            self.log.exception(words, request=r["id"])
        self.settle_taken_back(store, now)
        return retry

    def settle_taken_back(self, store, now: datetime) -> None:
        """The requests whose step raised, moved on (waiting, or failed). Writing that can meet the same busy
        database: what is not written yet is tried again on the next tick, never dropped. One moved on
        meanwhile (cancelled, done) is left as it is."""
        for rid, (state, detail) in list(self.taken_back.items()):
            try:
                row = store.request_get(rid)
                if row is not None and row["state"] in ("assessing", "collecting"):
                    store.request_update(rid, state=state, detail=detail, now=now)
            except Exception:  # noqa: BLE001 - still busy: the next tick
                continue
            with self.lock:
                self.taken_back.pop(rid, None)

    def check_active(self, store, now: datetime) -> None:
        """Each request being collected: done once every feed of its plan has served the symbol
        (synced since it was asked), or its run has ended; failed when none served it. A feed another
        installation is fetching is waited for: its run there serves the symbol from the same stack; if
        that run ends without it, the feed's run is held here."""
        away = self.feeds_held_by_others() if self.active else {}
        for rid, a in list(self.active.items()):
            r = store.request_get(rid)
            if r is None or r["state"] != "collecting":  # cancelled, or gone
                with self.lock:
                    self.active.pop(rid, None)
                continue
            if r["asked_at"] != a["asked_iso"]:  # asked anew: the feeds are asked again, from now
                a["asked"], a["asked_iso"] = now, r["asked_at"]
                lib.collector.request_priority(store, a["symbol"], now)
                for name in a["feeds"]:
                    if name not in away:
                        self.hold_feed(name)
            served, ended, pending = [], [], []
            for name in a["feeds"]:
                row = next(iter(store.watchlist(name, a["symbol"])), None)
                synced = _aware(row["synced_at"]) if row is not None else None
                # 1.18.1: weighed to the second, as the run stamps it (Store.set_synced): a run that served the symbol
                # in the second it was asked (B3 reading its files in under a second) read as one that ended without
                # it, and the request failed ("served by no feed") with its bars stored
                if synced is not None and synced >= a["asked"].replace(microsecond=0):
                    served.append(name)
                elif name in away:  # another's run of the feed (installation, or a run started by hand): pending, not ended
                    a.setdefault("away", set()).add(name)
                    pending.append(name)
                elif name in a.get("away", ()):  # its run there ended without the symbol: this fetcher's to run now
                    a["away"].discard(name)
                    (pending if self.hold_feed(name) else ended).append(name)
                elif name not in self.feeds or not self._alive(self.feeds[name]):
                    ended.append(name)
                else:
                    pending.append(name)
            if pending and time.monotonic() - a["since"] < SERVE_TIMEOUT_S:
                waited = ", ".join(f"{n} (fetching {_where(away[n])})" if n in away else n for n in pending)
                detail = (f"served by {', '.join(served)}; " if served else "") + f"waiting for {waited}"
                if detail != a.get("detail"):
                    a["detail"] = detail
                    store.request_update(rid, detail=detail)
                continue
            state = "done" if served else "failed"
            detail = (f"served by {', '.join(served)}" if served else "served by no feed") \
                + (f"; {', '.join(ended)}: its run ended without it" if ended else "") \
                + (f"; {', '.join(pending)}: not served within {SERVE_TIMEOUT_S // 3600:g} h" if pending else "")
            store.request_update(rid, state=state, detail=detail, now=now)
            with self.lock:
                self.active.pop(rid, None)
            self.log.log("info" if served else "warn", f"fetcher: {a['symbol']}: {detail}", request=rid)

    # -- the other installations on this database ----------------------------------------------
    def feeds_elsewhere(self) -> dict:
        """The feeds another installation on this database is fetching now: {feed: who} (its claims)."""
        prefix = lib.claims.FEED
        return {h.key[len(prefix):]: h for h in lib.claims.held(self.db_path, prefix, elsewhere=True)}

    def feeds_held_by_others(self) -> dict:
        """The feeds another process is fetching now: another installation's (feeds_elsewhere), and a run of this
        one that this fetcher does not hold (`--source NAME sync` started by hand). Until 1.13.3 only the other
        installation's counted (the review of 2026-11-21, item 26): a request for a feed run by hand started a run
        that the claim refused, and the request failed with "its run ended without it" while the run by hand went
        on. Such a run is waited for like the other installation's; when it ends without the symbol, the feed's
        run is held here."""
        out = self.feeds_elsewhere()
        prefix = lib.claims.FEED
        for h in lib.claims.held(self.db_path, prefix):
            name = h.key[len(prefix):]
            if h.mine and not h.own and name not in out:
                with self.lock:
                    ours = self.feeds.get(name)
                if not self._alive(ours):  # not the run this fetcher holds
                    out[name] = h
        return out

    def fetcher_elsewhere(self) -> bool:
        """Whether another installation's fetcher that can serve requests is at work on this database."""
        return any(h.what == AT_WORK and h.quiet < lib.claims.STALE_S
                   for h in lib.claims.held(self.db_path, lib.claims.PROCESS, elsewhere=True))

    # -- the feeds' runs -----------------------------------------------------------------------
    @staticmethod
    def _alive(attachment) -> bool:
        try:
            return bool(attachment is not None and attachment.alive())
        except Exception:  # noqa: BLE001 - a broken pipe is a run gone
            return False

    def hold_feed(self, name: str) -> bool:
        """Hold feed `name`'s run (the host feed-NAME, started if none answers). Whether it is held."""
        with self.lock:
            held = self.feeds.get(name)
        if self._alive(held):
            return True
        att = lib.feed_run(name, self.db_path, log=self.log)
        with self.lock:
            if att is None:
                self.feeds.pop(name, None)
                return False
            self.feeds[name] = att
        return True

    def settle_feeds(self) -> None:
        """Runs that ended are forgotten; a run held for nobody (no request needs it, the standing
        pass does not hold it) is let go: it stops at its next request."""
        with self.lock:
            needed = {name for a in self.active.values() for name in a["feeds"]}
            for name, att in list(self.feeds.items()):
                if not self._alive(att):
                    self.feeds.pop(name)
                    self.by_pass.discard(name)
                elif name not in needed and name not in self.by_pass:
                    att.detach()
                    self.feeds.pop(name)
            if self.history is not None and not self._alive(self.history):
                self.history = None

    def let_go(self) -> None:
        """Every run let go (each stops at its next request); the extras and the auditors told to stop and waited
        for (end_children). Until 1.14.0 the extras were left to finish: the derived-bar build ran on 20-60 minutes
        past a stop, holding MongoDB and the `post` claim (the shutdown audit of 2026-11-24)."""
        with self.lock:
            for att in list(self.feeds.values()) + [self.history]:
                if att is not None:
                    try:
                        att.detach()
                    except Exception:  # noqa: BLE001 - a run gone already
                        pass
            self.feeds, self.by_pass, self.history = {}, set(), None
        self.end_children()

    # -- the extras' and the auditors' processes (1.14.0, Monday list item 38) ------------------
    def end_children(self, timeout: float | None = None) -> dict:
        """The extras and the auditors ended in good order: each told TERM (its stop event on Windows, SIGTERM
        elsewhere: both look for it between symbols and series and give back what they hold), waited for together
        until `timeout` (CHILD_STOP_S), then what is left killed with its tree (KILL at once with `timeout` 0).
        Returns {kind: terminated | killed | gone}."""
        timeout = CHILD_STOP_S if timeout is None else max(float(timeout), 0.0)
        clock, sleep = self.clock, self.sleep
        with self.lock:
            children = [(kind, child) for kind, child in (("extras", self.extras), ("auditors", self.auditors))
                        if child is not None]
        out: dict[str, str] = {}
        going = []
        for kind, child in children:
            if child.poll() is not None:
                out[kind] = "gone"
                self._forget_child(child)
            else:
                going.append((kind, child))
        if timeout > 0:
            for kind, child in going:
                self._term(child)
            end = clock() + timeout
            while clock() < end and any(child.poll() is None for _, child in going):
                sleep(min(lib.lifecycle.STEP_S, max(end - clock(), 0.0)))
        for kind, child in going:
            if child.poll() is not None:
                out[kind] = "terminated"
            else:
                self._kill(child)
                out[kind] = "killed"
                self.log.warn(f"fetcher: the {kind} did not end within {timeout:g} s of being asked to stop: killed")
            self._forget_child(child)
        if out:
            self.log("fetcher: " + ", ".join(f"the {k} {how}" for k, how in out.items()))
        return out

    def _term(self, child) -> None:
        event = self.stop_events.get(id(child))
        if self.by_event:
            if event is None or not self.set_event(getattr(event, "name", "")):
                self.log.warn("fetcher: a child's stop event could not be set: it is killed at its deadline")
            return
        try:
            child.send_signal(signal.SIGTERM)
        except (OSError, ValueError):
            pass  # ended already

    def _kill(self, child) -> None:
        """The child and what it started ended now: its tree from the ledger's row (the venv's redirector and the
        base interpreter it started), then the child itself."""
        pid = getattr(child, "pid", None)
        rows = [r for r in lib.lifecycle.mine(OWNER) if r.pid == pid]
        if rows:
            lib.lifecycle.end_trees([r.as_proc() for r in rows], lib.lifecycle.Signal.KILL, 0, protect={os.getpid()})
        try:
            child.kill()
        except (OSError, ValueError):
            pass

    def _forget_child(self, child) -> None:
        event = self.stop_events.pop(id(child), None)
        if event is not None:
            try:
                event.close()
            except Exception:  # noqa: BLE001 - a handle given back at exit all the same
                pass
        with self.lock:
            if self.extras is child:
                self.extras = None
            if self.auditors is child:
                self.auditors = None

    # -- the auditors ----------------------------------------------------------------------------
    def check_auditors(self, store, now: datetime) -> None:
        """The auditors' process (auditors.py) started when there is work for it and none runs: an audit asked
        for, or the sweep due (looked at once a minute). It ends by itself. An audit handed to a process that
        ended without settling it is failed and said; nothing here while this copy reads only."""
        if self.settings.read_only:
            return
        if self.auditors is not None and self.auditors.poll() is None:
            return  # at work
        from . import auditors

        if any(h.key == auditors.CLAIM and not h.own for h in lib.claims.held(self.db_path, auditors.CLAIM)):
            # another process holds the auditors' claim (a hand-started `audit run`, the other installation's): one
            # started here would only find it taken and end. Until 1.13.3 one was started every minute while the
            # sweep was due (the review of 2026-11-21, item 26). The sweep under way there is not due here, and an
            # audit asked for waits for the claim to be free (that process read its asks when it began)
            with self.lock:
                self.audit_asks = {i: False for i in self.audit_asks}
            return
        with self.lock:
            asks = dict(self.audit_asks)
        waiting = False
        for request_id, given in asks.items():
            row = store.request_get(request_id)
            if row is None or row["state"] not in lib.OPEN:
                with self.lock:
                    self.audit_asks.pop(request_id, None)  # settled (or taken back)
            elif given:
                store.request_update(request_id, state="failed", detail="the auditors ended before it", now=now)
                with self.lock:
                    self.audit_asks.pop(request_id, None)
                self.log.warn(f"fetcher: the auditors ended before the audit asked for (#{request_id})",
                              request=request_id)
            else:
                waiting = True
        due = False
        if not waiting and time.monotonic() - self._sweep_looked >= SWEEP_LOOK_S:
            self._sweep_looked = time.monotonic()
            due = auditors.sweep_due(store, auditors.policy_of(self.app)[0], now)
        if not (waiting or due):
            return
        exe = Path(sys.executable)
        quiet = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
        self.auditors = self._spawn([str(quiet), "-m", "liminal_integrator", "audit", "run"], "auditors")
        with self.lock:
            self.audit_asks = {i: True for i in self.audit_asks}
        self.log("fetcher: the auditors started in a process of their own ("
                 + ("an audit asked for" if waiting else "the sweep is due") + ")")

    # -- the standing pass ---------------------------------------------------------------------
    def pass_due(self, store, now: datetime) -> bool:
        """Whether a standing pass is due: asked for, or never run; else PASS_HOURS after the last
        and new data possible since (next_due), or a run stopped short (its caps: more to do)."""
        s = self.planned()
        if s.offline or s.read_only:
            return False
        with self.lock:
            if self.pass_asked:
                return True
            if self.last_pass is None:
                return True
            if time.monotonic() - self.last_pass < pass_hours() * 3600:
                return False
            if self.next_due is None or now >= self.next_due:
                return True
        return any(r.get("status") == "stopped" for r in store.last_runs().values())

    def standing_pass(self, store, now: datetime) -> dict:
        """One pass: every feed set up here held (its run started if none goes; a closed archive and
        a feed fetching elsewhere left alone), the closed months' copy, the extras in a process of
        their own, the plugins that fetch on their own. Not while fetching is paused or halted."""
        s = self.planned()  # 1.18.0: the scans' plans too (each feed's offers and the next wake-up)
        with self.lock:
            self.pass_asked = False
            self.last_pass, self.last_pass_at = time.monotonic(), now
        paused = lib.collector.pause_state(store, now)
        if paused:
            self.log("fetcher: fetching is " + ("halted" if paused.get("halt") else "paused") + ": no pass")
            return {"started": [], "why": "halted" if paused.get("halt") else "paused"}
        busy = lib.claims.feed_runs(self.db_path)  # every system's runs on this database, not this one's alone
        if None in busy:
            self.log("fetcher: the whole database is locked (its data is being moved): no pass")
            return {"started": [], "why": "the whole database is locked"}
        assessor = Assessor(store, s, now)
        profiles = assessor.profiles  # the feeds set up here
        started, going, unset, manual = [], [], [], []
        for name in lib.providers():
            if not (profiles.get(name) and profiles[name].assets):
                unset.append(name)  # not set up here (its key): nothing it could fetch
                continue
            if lib.feed_closed(s, name):
                continue  # a closed archive: every symbol's archive is complete
            if lib.manual_only(name) and not self._import_waiting(store, name):
                # 1.17.0: its source's terms forbid automated collection (plugin API 2.5): nothing is ever fetched for
                # it, and its run (which reads only the files the person imported) is held only when an import waits
                manual.append(name)
                continue
            if name in busy and name not in self.feeds:
                going.append(name)
                continue
            if self.hold_feed(name):
                with self.lock:
                    self.by_pass.add(name)
                started.append(name)
        if lib.history_due(s) and not self._alive(self.history):
            self.history = lib.history_run(self.db_path, log=self.log)
        if self.extras is None or self.extras.poll() is not None:
            exe = Path(sys.executable)
            quiet = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
            self.extras = self._spawn([str(quiet), "-m", lib.host.APP_MODULE, "sync", "--extras-only"], "extras")
        if lib.plugin_fetchers() and (self.workers is None or not self.workers.is_alive()):
            self.workers = threading.Thread(target=self._run_plugins, name="fetcher-plugins", daemon=True)
            self.workers.start()
        with self.lock:
            self.next_due = assessor.next_due(store.watch_exchanges())
        self.log(f"fetcher: pass: {', '.join(started) or 'no feed'} held"
                 + (f"; fetching already: {', '.join(going)}" if going else "")
                 + (f"; not set up here: {', '.join(unset)}" if unset else "")
                 + (f"; manual downloads only (their sources' terms forbid automated collection), nothing new "
                    f"imported: {', '.join(manual)}" if manual else "")
                 + "; the extras in a process of their own"
                 + (f"; nothing new before {self.next_due.astimezone(lib.ET):%a %H:%M} ET" if self.next_due else ""))
        return {"started": started, "going": going, "unset": unset, "manual": manual}

    @staticmethod
    def _import_waiting(store, name: str) -> bool:
        """Whether a file the person imported for a manual feed waits for its run (liminal_libs.sources.manual:
        imported after its latest run began). A ledger that cannot be read: no (nothing is held on a guess)."""
        try:
            return bool(lib.manual.awaiting_load(store, name))
        except Exception:  # noqa: BLE001
            return False

    def _run_plugins(self) -> None:
        try:
            with lib.timed(self.log, "fetcher: the plugins' own fetching"):  # each plugin's pass is timed too
                out = lib.runner.Runner(lambda: lib.Store(self.db_path, check_same_thread=False), self.settings,
                                        self.log).run()
            for p, o in out.items():
                self.log(f"fetcher: {p}: " + ", ".join(f"{k} {v}" for k, v in o.items() if v))
        except Exception as e:  # noqa: BLE001 - the plugins' workers failing is theirs
            self.log.exception(f"fetcher: the plugins' own fetching failed: {type(e).__name__}: {e}")

    def _spawn(self, args: list[str], kind: str = "child"):
        """A process of the fetcher's own (the extras, the auditors) through lifecycle.spawn (1.14.0): written in
        the ledger as the integrator's, tied to this process (it ends with it, however it ends), no window; on
        Windows with a stop event of its own named in its environment (STOP_VAR), made here before it starts so it
        can be set at any time. Until 1.14.0 a bare Popen that nothing tied to the fetcher (the shutdown audit)."""
        env = dict(os.environ)
        event = None
        if self.by_event:
            self._spawned += 1
            name = lib.lifecycle.stop_event_name(f"integrator-{kind}-{os.getpid()}-{self._spawned}")
            event = self.make_event(name)
            env[STOP_VAR] = name
        try:
            child = self.spawner(args, owner=OWNER, kind=kind, tied=True, env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except BaseException:
            if event is not None:
                event.close()
            raise
        if event is not None:
            self.stop_events[id(child)] = event
        return child

    # -- the status ----------------------------------------------------------------------------
    def write_status(self, store, now: datetime, force: bool = False) -> None:
        """The status into the main file (storage.requests.STATUS_KEY) when it changed, and at least
        every STATUS_EVERY_S while something goes on: every page reads it there."""
        if self.settings.read_only:
            return  # reading only: the status in the file is the one of the fetcher that writes there, not this one's
        st = self.status()
        text = json.dumps({k: v for k, v in st.items() if k != "at"}, sort_keys=True)
        due = force or text != self._status_last or (st["busy"] and time.monotonic() - self._status_at >= STATUS_EVERY_S)
        if not due:
            return
        self._status_last, self._status_at = text, time.monotonic()
        lib.write_status(store, st)


def listen_for_stop(env=None, k32=None, every: float = 0.25) -> threading.Event:
    """A child's side of being asked to stop (1.14.0; the auditors' process, `audit run`): an Event set by SIGTERM
    (SIGBREAK on Windows; on the main thread only), and on Windows by the stop event its starter named in STOP_VAR,
    looked at every `every` seconds. Its work looks at it between series and ends in good order. `env`, `k32`: a
    test's stand-ins."""
    stop = threading.Event()
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGTERM", "SIGBREAK"):
            number = getattr(signal, name, None)
            if number is not None:
                try:
                    signal.signal(number, lambda signum, frame: stop.set())
                except (OSError, ValueError):
                    pass
    name = (os.environ if env is None else env).get(STOP_VAR, "")
    if name and (os.name == "nt" or k32 is not None):
        event = lib.lifecycle.StopEvent(name, k32=k32)

        def watch() -> None:
            try:
                while not stop.wait(every):
                    if event.is_set():
                        stop.set()
            finally:
                event.close()

        threading.Thread(target=watch, name="stop-event", daemon=True).start()
    return stop


def page_url_of(port: int | None) -> str | None:
    """Where the integrator serves its page and the data API (service.py): None without a port."""
    return f"http://127.0.0.1:{port}/" if port else None


def run_host(settings, log: Log | None = None, port: int | None = None, rescan: bool | None = None) -> str:
    """The fetcher's process: the host `fetcher` of this database and the fetcher's work under it,
    over its pipe alone (no HTTP: the integrator's own process serves the page and the data API at
    `port`, LIMINAL_FETCHER_PORT by default, which the status names). `rescan` is the integrator's
    page server's now (kept for the callers). Returns why the host stopped (its clients gone). Once its work has
    ended, the integrator's app is stopped (1.14.0): its parts first (the fetcher, its writes secured), then its
    plugins told together under one deadline and let go; until then they were left attached at the host's end."""
    log = log or lib.log_to(settings.db_path, source="fetcher")
    # 1.19.0 (D23, T41): the host's emitter, source host-fetcher (a shim given by charts' `host fetcher`, or the
    # command's emitter, made the same): the Host, the Fetcher and these lines write its records
    log = terminal.emitter(log, terminal.HOST_SOURCE, "host")
    h = lib.Host(HOST, settings.db_path, log=log)
    with lib.timed(log, "fetcher: its objects built"):  # its start's phases (liminal-libs 1.115.0)
        f = Fetcher(settings, log)
    f.host = h
    with lib.timed(log, "fetcher: plugins attached"):
        attached = f.app.attach_plugins()  # the stock-data plugins, with the integrator's login
    log(f"fetcher: {len(attached)} plugins attached: {', '.join(attached) or 'none'}")
    f.page_url = page_url_of(page_port() if port is None else port)
    return h.serve(f.run, secure=f.app.stop, handle=f.handle)
