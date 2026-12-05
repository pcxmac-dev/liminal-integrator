"""Guards copied from liminal's tests/conftest.py: tests never read the user's real keys, never
start a process or a host, and never attach to one (the feeds' runs are fakes a test gives)."""
from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager

import pytest

KEPT_SIGNALS = ("SIGINT", "SIGTERM", "SIGBREAK")  # the handlers a test gives back (1.19.1, the T41 review's n7)


@contextmanager
def kept_signals():
    """The handlers of KEPT_SIGNALS as they were, given back at the end: a service run in a test's main thread sets
    its own (SIGINT among them: left, Ctrl+C on the test run set a dead event instead of stopping pytest)."""
    import signal

    old = {n: signal.getsignal(getattr(signal, n)) for n in KEPT_SIGNALS if hasattr(signal, n)}
    try:
        yield
    finally:
        for n, was in old.items():
            signal.signal(getattr(signal, n), was)


@pytest.fixture(autouse=True)
def logins_apart(monkeypatch, tmp_path):
    """Tests never open the machine's real logins: the login the integrator holds is off (a test that wants it turns it
    on with a stand-in), and a login a test makes keeps its users in the test's own folder."""
    monkeypatch.setenv("LIMINAL_INTEGRATOR_LOGIN", "none")
    monkeypatch.setenv("LIMINAL_CHARTS_LOGIN", "none")
    monkeypatch.setenv("LIMINAL_LOGIN_DIR", str(tmp_path / "login"))


@pytest.fixture(autouse=True)
def data_apart(monkeypatch, tmp_path):
    """Every test (1.16.3, Monday list item 12): the data folder is the test's own. Unless LIMINAL_HOME names one, the
    data folder is the workspace's store/data, else ~/LiminalData (liminal_libs.layout.data_dir), and a test that named
    an integrator of its own with no --db made that one's log folder there: store/data/paper/logs and
    ~/LiminalData/paper/logs, both empty and both from 2026-11-03, were found on 2026-12-01. LIMINAL_HOME names a
    workspace in the test's own folder (nothing makes it), so whatever a test makes in the data folder is made there."""
    monkeypatch.setenv("LIMINAL_HOME", str(tmp_path / "workspace"))


@pytest.fixture(autouse=True)
def _nothing_kept_in_this_users_environment(monkeypatch):
    """Every test (1.16.3, Monday list item 12; the platform's suite has had its own since 2026-11-26, when two
    stand-in plugins' grants were found in the user's real environment): an integrator given no login holds the
    user's environment (EnvironmentLogin), whose save keeps a setting on Windows in this user's Environment key in the
    registry (liminal_libs.config.UserEnvironment.save, under save_user_variable), so a test that saved one through it
    would write this user's real variables. In a test it is kept in this process's environment alone, and that is
    undone when the test ends. A stand-in registry a test hands the code is written as before, and off Windows nothing
    changes."""
    if os.name != "nt":
        return
    from liminal_libs import config

    save = config.UserEnvironment.save

    def kept_here(self, name, value):
        if not self.real:
            return save(self, name, value)  # a test's stand-in registry
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    monkeypatch.setattr(config.UserEnvironment, "save", kept_here)


@pytest.fixture(autouse=True)
def no_saved_keys(monkeypatch):
    """Tests never read the user's saved keys (their user environment variables)."""
    from liminal_libs import config
    from liminal_libs.sources.registry import variables

    monkeypatch.setattr(config, "saved_user_keys", lambda: {})
    for name in variables():
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def every_plugin(monkeypatch):
    """Every plugin loaded unless a test selects otherwise (lib.select); the selection undone after."""
    import os

    from liminal_libs.sources import registry

    monkeypatch.delenv(registry.SELECTION_VAR, raising=False)
    yield
    if os.environ.pop(registry.SELECTION_VAR, None) is not None or not registry._selection.everything:
        registry.reload()


@pytest.fixture(autouse=True)
def no_found_limits(monkeypatch):
    """Nor the limits kept from the user's last capability scans (in their database)."""
    from liminal_libs.sources import registry

    monkeypatch.setattr(registry, "found_limits", lambda name, settings: [])


@pytest.fixture(autouse=True)
def no_stop_events_or_signals(monkeypatch, tmp_path):
    """1.14.0 (Monday list item 38): tests never open, set or wait on a real stop event (the integrator's named events
    on Windows), never end a process through the lifecycle (its table, killer and ledger are stand-ins), and never
    leave a test's SIGTERM, SIGBREAK or (1.19.1) SIGINT handler behind (kept_signals). A test that wants the real
    StopEvent class gives it a stand-in kernel32."""
    from liminal_libs import lifecycle

    class Never:
        def __init__(self, name, k32=None):
            self.name = name

        def is_set(self):
            return False

        def close(self):
            pass

    monkeypatch.setattr(lifecycle, "StopEvent", Never)
    monkeypatch.setattr(lifecycle, "set_stop_event", lambda name, k32=None: False)
    monkeypatch.setenv(lifecycle.LEDGER_VAR, str(tmp_path / "processes.json"))
    table = lifecycle.FakeTable()
    with kept_signals(), lifecycle.standins(table=table, killer=table, ledger=lifecycle.MemoryLedger()):
        yield
    with lifecycle._MINE_LOCK:
        lifecycle._MINE.clear()


@pytest.fixture(autouse=True)
def no_processes_or_hosts(monkeypatch, tmp_path):
    """Tests never start a process (the extras, a host) nor attach to a host: a test that wants a
    feed's run gives a fake (lib.feed_run)."""
    from liminal_libs import host

    from liminal_integrator import fetcher, lib

    def no_spawn(args, **kw):
        raise AssertionError(f"a test started a process: {args}")
    monkeypatch.setenv("LIMINAL_IPC_DIR", str(tmp_path / "ipc"))
    monkeypatch.setattr(host, "start_host", lambda name, db_path: no_spawn(["host", name]))
    monkeypatch.setattr(host, "attach_or_start", lambda name, db_path, log=print: None)
    monkeypatch.setattr(lib, "attach_fetcher", lambda db_path, log=print: None)
    monkeypatch.setattr(lib, "feed_run", lambda name, db_path, log=print: None)
    monkeypatch.setattr(lib, "history_run", lambda db_path, log=print: None)
    monkeypatch.setattr(fetcher.subprocess, "Popen", no_spawn)
    monkeypatch.setattr(subprocess, "Popen", no_spawn)


@pytest.fixture(autouse=True)
def no_real_databases(monkeypatch):
    """The Databases view's figures never open a real database in a test, nor reach a real MongoDB:
    its openers refuse (a test gives stand-ins), MongoDB's port answers nothing; a refusal fails the
    test even where the view would only show it as the database's error."""
    from liminal_integrator import databases

    refused: list = []

    def refuse(*args, **kw):
        refused.append(args)
        raise AssertionError(f"a test opened a real database: {args}")
    for name in ("connect_sqlite", "connect_duckdb", "mongo_client"):
        monkeypatch.setattr(databases, name, refuse)
    monkeypatch.setattr(databases, "port_open", lambda host, port, timeout=0.3: False)
    yield
    assert not refused, f"a test opened a real database: {refused}"


@pytest.fixture(autouse=True)
def no_real_nodes(monkeypatch):
    """1.15.0 (Monday list item 30, step 4): tests never make a real liminal-net node, so nothing listens and the
    running platform's node is never reached: a node is made only from a test's stand-in (node_factory)."""
    from liminal_libs import nodes

    made = nodes.make_node

    def stand_ins_only(name, kind, hillock, interface, scope=None, node_factory=None, timing=None):
        if node_factory is None:
            raise AssertionError(f"a test made a real liminal-net node: {name}")
        return made(name, kind, hillock, interface, scope, node_factory, timing)
    monkeypatch.setattr(nodes, "make_node", stand_ins_only)


@pytest.fixture(autouse=True)
def installed_logs(monkeypatch):
    """A command run here installs no logging handler or excepthook in the test process (liminal-libs 1.115.0's
    logs.install, which serve, host, the service and the auditors call): each call is recorded instead, as
    (source, log's source), for a test to see that its entry point asked for it. 1.18.3: the log's source is D23's
    (liminal-libs 1.116.0: app-integrator, host-fetcher), its `short` the name the entry point gave. 1.19.0 (T41): no
    entry point calls it any more (each is a Terminal, whose start installs the library's bridges): kept, so a call
    that comes back is recorded here rather than installed in the test process, and a test can see none came."""
    from liminal_integrator import lib

    said = []
    monkeypatch.setattr(lib, "install_logs", lambda source, log=None: said.append((source, getattr(log, "source", None))))
    return said
