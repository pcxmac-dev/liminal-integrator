"""The integrator's processes and command lines as Terminals (D23 §1.2, T41; Desktop/planning/logs/2026-12-03/
net-logging/design-v2-final.md): each inherits liminal-libs' Terminal base (`terminal_identity()`, `log` its
emitter) and writes its records through the library's log (logbook): the process file
log/<source>/<source>.<start>-<pid>.jsonl, every record with its level and its three times.

Who each is, by D23's source table:

- `serve`, `service run` (the integrator's page; the daemon): app-integrator, kind app;
- `host` (the fetcher's own process; charts' `host fetcher` the same): host-fetcher, kind host;
- `status`, `request`, `pass`, `cancel`, `service install|remove|status`, `audit run|sweep|status`: app-integrator,
  kind command, the command in the records' fields (`command`: `fetcher request`, `audit run`, ...).

An integrator of its own adds `integrator: <name>` to the fields: `--name`, else LIMINAL_INTEGRATOR_NAME (what a named
fetcher's children inherit), and only a name that can be one (1.19.1). The first frame of a process starts its
Terminal: the command line, before its settings are read, so their failures are records too. In a process whose
Terminal another frame started (charts' command line calling the integrator's), the command's source is registered
with it and its records go to that process's file.

What a person reads (1.19.1, the T41 review's M1): a command's log lines (kind command) are printed wherever its
stdout goes, as 1.18.3's shim printed them: a console, a pipe, a file, a script's or an agent's capture (masked as the
record is when it is not a person's console); the app and the host (serve, service run, host) keep D23's echo, to a
person's console only. Every print of ours is the record's console copy: never a second record in a windowless process.

Levels: a line that reports a failure says so (warn, error, error with its traceback: `exception`); every other line
stays `info`, as `log("text")` writes it. Nothing guesses a level from the words at run time (D23 Q16)."""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from . import lib

SOURCE = "app-integrator"  # the integrator: its page, its daemon, its command lines
HOST_SOURCE = "host-fetcher"  # the fetcher's own process (the host `fetcher`)
APP_ACTIONS = (("fetcher", "serve"), ("service", "run"))  # the integrator's app itself, not a command


def named(name: str = "") -> str:
    """The integrator's own name for the records: `name` (`--name`), else LIMINAL_INTEGRATOR_NAME (a named fetcher's
    children inherit it: its auditors), and "" for one that cannot be a name (the command line refuses it: its
    record names no integrator)."""
    from .fetcher import NAME_VAR, check_name  # (fetcher.py imports this module)

    name = name or os.environ.get(NAME_VAR, "")
    try:
        return check_name(name) if name else ""
    except ValueError:
        return ""


def identity(command: str, action: str, name: str = "") -> "lib.logbook.Identity":
    """Who a run of the command line is (the list above): `command` (fetcher, service, audit), `action` (serve,
    host, request, run, ...), `name` the integrator's own (`--name`; else the one this process inherited)."""
    name = named(name)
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


def _a_console(stream) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def shown(text, *, err: bool = False, source: str | None = None) -> None:
    """`text` printed for the person (1.19.1, the T41 review's M1, m1, n2): to stdout (stderr when `err`), nowhere when
    there is none (pythonw); masked as its record is when the stream is not a person's console (a pipe, a file: the
    L1 rule of logs.Logger.write); in logs.line's form when `source` is given (a log line's console copy). Printed
    inside the library's echoing(), as Logger.write prints: a windowless process's capture makes no second record of
    it. Never raises."""
    out = sys.stderr if err else sys.stdout
    if out is None:
        return
    try:
        words = lib.log_records.text_of(text)
        if not _a_console(out):
            words = lib.log_redact.text(words)
        if source:
            words = lib.log_line(source, words)
        with lib.log_echoing():
            print(words, file=out, flush=True)
    except (OSError, ValueError, UnicodeError, AttributeError):
        pass  # a console closed: the record keeps it


def _caller() -> str | None:
    """Where the call to `said` or `kept` was made (file:line), for its record's `src` (the T41 review's m4)."""
    try:
        f = sys._getframe(2)
        return f"{os.path.basename(f.f_code.co_filename)}:{f.f_lineno}"
    except (ValueError, AttributeError):
        return None


class Command(lib.Terminal):
    """One run of the integrator's command line (`liminal-integrator fetcher|service|audit ACTION`), a Terminal: its
    identity from the list above, `log` its emitter (a command's: its lines printed wherever stdout goes, shown()).
    Made once the arguments are read, before the settings, so the process's Terminal is the command's (unless another
    frame started one in this process: then the command's source is registered with it)."""

    def __init__(self, command: str, action: str, name: str = ""):
        self.command, self.action = command, action
        self.identity = identity(command, action, name)
        ident = self.identity
        self.name = ident.fields.get("integrator", "")
        made = lib.logbook.frame(ident.source, ident.kind, None, fields=ident.fields or None)
        self._quiet = made.with_extras(echoed=True)  # (said and kept: the record of what was printed, or need not be)
        # 1.19.1 (the T41 review's M1, Q1 (a)): a command's lines printed wherever its stdout goes, as 1.18.3's shim
        # printed them, each its record's console copy (the record marked echoed: the log thread does not echo it
        # again); the app and the host keep D23's echo, a person's console only
        self.log = made.with_extras(self.copy) if ident.kind == "command" else made
        self.legacy: Path | None = None

    def copy(self, msg) -> None:
        """A command's log line printed for the person (shown, in logs.line's form)."""
        shown(msg, source=self.identity.source)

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
        """`text` printed for the person (stderr when `err`; shown(): masked off a console, never a second record), as
        the command line always did, and kept as one record at `level`, its `src` the caller's."""
        shown(text, err=err)
        self._keep(level, text, fields, _caller())

    def kept(self, level: str, text: str, **fields) -> None:
        """`text` kept as one record at `level` and never printed or echoed: what the command line prints for the
        person already says it (`exception`: error, with the exception being handled). Its `src` is the caller's."""
        self._keep(level, text, fields, _caller())

    def _keep(self, level: str, text: str, fields: dict, src: str | None) -> None:
        exc = None
        if level == "exception":
            level, (kind, value, tb) = "error", sys.exc_info()
            exc = "".join(traceback.format_exception(kind, value, tb)).rstrip() if kind is not None else None
        level = lib.log_records.level_of(level)
        # (Emitter.record: no Terminal running, nothing; never printed: the console copy is the caller's)
        self._quiet.record(level, text, fields=fields or None, exc=exc,
                           src=src if level not in ("info", "trace") else None)
