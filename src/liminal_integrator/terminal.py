"""The integrator's processes and command lines as Terminals (D23 §1.2, T41; Desktop/planning/logs/2026-12-03/
net-logging/design-v2-final.md): each inherits liminal-libs' Terminal base (`terminal_identity()`, `log` its
emitter) and writes its records through the library's log (logbook): the process file
log/<source>/<source>.<start>-<pid>.jsonl, every record with its level and its three times.

Who each is, by D23's source table:

- `serve`, `service run` (the integrator's page; the daemon): app-integrator, kind app;
- `host` (the fetcher's own process; charts' `host fetcher` the same): host-fetcher, kind host;
- `status`, `request`, `pass`, `cancel`, `service install|remove|status`, `audit run|sweep|status`: app-integrator,
  kind command, the command in the records' fields (`command`: `fetcher request`, `audit run`, ...).

An integrator of its own (`--name`) adds `integrator: <name>` to the fields. The first frame of a process starts its
Terminal: the command line, before its settings are read, so their failures are records too. In a process whose
Terminal another frame started (charts' command line calling the integrator's), the command's source is registered
with it and its records go to that process's file.

Levels: a line that reports a failure says so (warn, error, error with its traceback: `exception`); every other line
stays `info`, as `log("text")` writes it. Nothing guesses a level from the words at run time (D23 Q16)."""
from __future__ import annotations

import sys
from pathlib import Path

from . import lib

SOURCE = "app-integrator"  # the integrator: its page, its daemon, its command lines
HOST_SOURCE = "host-fetcher"  # the fetcher's own process (the host `fetcher`)
APP_ACTIONS = (("fetcher", "serve"), ("service", "run"))  # the integrator's app itself, not a command


def identity(command: str, action: str, name: str = "") -> "lib.logbook.Identity":
    """Who a run of the command line is (the list above): `command` (fetcher, service, audit), `action` (serve,
    host, request, run, ...), `name` the integrator's own (`--name`), when it has one."""
    fields = {"integrator": name} if name else {}
    if (command, action) == ("fetcher", "host"):
        return lib.logbook.Identity(HOST_SOURCE, "host", None, fields)
    if (command, action) in APP_ACTIONS:
        return lib.logbook.Identity(SOURCE, "app", None, fields)
    return lib.logbook.Identity(SOURCE, "command", None, {"command": f"{command} {action}".strip(), **fields})


def emitter(log, source: str = SOURCE, kind: str = "app"):
    """The log given to one of the integrator's Terminals, as its emitter: an emitter (the command's, the host's) kept
    as it is, CURRENT the one current now; None or a shim (a Logger) gives `source`'s own; any other callable (print,
    a test's list) stays an extra output, called with the text, beside the record. Starts no Terminal: the process's
    first frame does that (liminal_libs.logbook.frame)."""
    return lib.logbook.frame(source, kind, log, start=False)


def app_log(log):
    """What an IntegratorApp made inside another of the integrator's Terminals is given as its `log`: a plain callable
    (a test's list) is passed on, an emitter or a shim is not (the app then has its own source, app-integrator, and its
    plugins' records name it as their app, whichever process holds them)."""
    if log is None or getattr(log, "liminal_emitter", False) or getattr(log, "liminal_shim", False):
        return None
    return log


class Command(lib.Terminal):
    """One run of the integrator's command line (`liminal-integrator fetcher|service|audit ACTION`), a Terminal: its
    identity from the list above, `log` its emitter. Made once the arguments are read, before the settings, so the
    process's Terminal is the command's (unless another frame started one in this process: then the command's
    source is registered with it)."""

    def __init__(self, command: str, action: str, name: str = ""):
        self.command, self.action, self.name = command, action, name
        self.identity = identity(command, action, name)
        ident = self.identity
        self.log = lib.logbook.frame(ident.source, ident.kind, None, fields=ident.fields or None)
        self.legacy: Path | None = None

    @classmethod
    def of(cls, args, command: str | None = None) -> "Command":
        """The command the parsed `args` run (their `terminal` when the command line made one already: cli.main);
        `command` names it when `args` do not (a caller's own parser: charts' `fetcher` and `service`)."""
        made = getattr(args, "terminal", None)
        if isinstance(made, cls):
            return made
        command = command or getattr(args, "command", None) or "fetcher"
        made = cls(command, getattr(args, "action", None) or "", getattr(args, "name", None) or "")
        try:
            args.terminal = made
        except AttributeError:
            pass
        return made

    def at(self, db_path) -> "Command":
        """The database it works on: logs/liminal.log beside it is the old file its records stand for (named in the
        process file's header: the apps' log panels follow it, liminal_libs.logbook.recent)."""
        if self.legacy is None and db_path is not None:
            shim = lib.log_to(db_path, source=self.identity.source)  # (the library's path rule: another system's drive)
            self.legacy = getattr(shim, "path", None)
        return self

    def said(self, level: str, text: str, *, err: bool = False, **fields) -> None:
        """`text` printed for the person at the console (stderr when `err`), as the command line always did, and kept
        as one record at `level` (not echoed again: the print is its console copy)."""
        try:
            print(text, file=sys.stderr if err else sys.stdout, flush=True)
        except (OSError, ValueError, AttributeError):
            pass  # no console (pythonw): the record keeps it
        self.kept(level, text, **fields)

    def kept(self, level: str, text: str, **fields) -> None:
        """`text` kept as one record at `level` and never echoed to the console: what the command line prints
        for the person already says it (`exception`: error, with the exception being handled)."""
        if not lib.logbook.running():
            return  # (no Terminal could start: the emitter would only print it)
        quiet = self.log.with_extras(echoed=True)
        if level == "exception":
            quiet.exception(text, **fields)
        else:
            quiet.log(level, text, **fields)
