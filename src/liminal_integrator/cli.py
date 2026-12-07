"""The integrator's command line: `liminal-integrator serve|status|request|pass|cancel|host`,
`liminal-integrator audit run|sweep|status` (the auditors: auditors.py) and
`liminal-integrator service install|remove|status|run`, `--daemon` on serve, install and run for
the fetcher held for good; `--until-quiet` on serve for a server that ends once no page has been in
touch for a while; `--plugins` for the plugins loaded (names, or none); `--name` (with
`--db`, `--port`) for an integrator of its own, on its own database. The app's own command line
answers the same (`liminal-charts fetcher ...`, `liminal-charts service ...`), through here."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import fetcher, lib, service
from .terminal import Command, shown


def cmd_fetcher(args, settings) -> int:
    """`serve` serves the integrator's page and data API here at its port (LIMINAL_FETCHER_PORT, 8785),
    open in the browser, the fetcher running while a page is in touch, or with `--daemon` held for
    good so it collects what it can on its own (service.py), until Ctrl+C (`--until-quiet`: or until
    no page has been in touch for a while); `status` shows its stack and state;
    `request SYMBOL...` asks it for symbols; `pass` asks for a standing pass now; `cancel --id N`
    takes a request back; `host` runs a fetcher here, in the foreground, nothing holding it."""
    # 1.19.0 (D23, T41): the command is a Terminal (terminal.Command): host-fetcher for the fetcher's own process,
    # app-integrator for serve (the app) and for the other actions (kind command, `fetcher ACTION` in their fields);
    # its records, its logging records and an uncaught traceback go to its process file (the library's bridges)
    cmd = Command.of(args, "fetcher").at(settings.db_path)
    log = cmd.log
    if args.action == "host":
        fetcher.run_host(settings, log, port=args.port)
        return 0
    if args.action == "serve":
        return service.run(settings, log, open_browser=not args.no_browser, port=args.port, daemon=args.daemon,
                           until_quiet=bool(getattr(args, "until_quiet", False)))
    if args.action == "status":
        with lib.Store(settings.db_path) as store:
            status = lib.read_status(store)
            rows = store.request_rows(limit=args.limit)
        if status is None:
            print("the fetcher has never run on this database")
        else:
            who = f"fetcher {status['name']}" if status.get("name") else "fetcher"
            print(f"{who}: pid {status.get('pid')}, {'busy' if status.get('busy') else 'idle'}, page {status.get('page') or 'none'}, "
                  f"clients {status.get('clients')}, last pass {status.get('lastPass') or 'never'}, "
                  f"next due {status.get('nextDue') or 'unknown'}, feeds held: {', '.join(status.get('feeds') or []) or 'none'}")
            if status.get("plugins"):
                print(f"  {fetcher.plugins_line(status['plugins'])}")
        for r in rows:
            print(f"  #{r['id']:<5} {r['symbol']:<12} {r['state']:<11} {r['by']:<8} {','.join(r['kinds']):<10} {r['asked_at'][:19]}  "
                  f"{r['detail'] or ''}")
        if not rows:
            print("  no requests")
        return 0
    if args.action == "request":
        if not args.symbols:
            print("request: which symbols?")
            return 2
        with lib.Store(settings.db_path) as store:
            rows = [store.request_put(stored_ticker(t), kinds=args.kinds.split(","), by="cli") for t in args.symbols]
        for r in rows:
            print(f"#{r['id']} {r['symbol']}: {r['state']} ({','.join(r['kinds'])})")
        cmd.kept("info", "fetcher request: " + ", ".join(f"#{r['id']} {r['symbol']}" for r in rows),
                 requests=[r["id"] for r in rows], kinds=args.kinds)
        held = lib.attach_fetcher(settings.db_path, log)
        if held is None:
            cmd.said("warn", "no fetcher answered: the requests wait on its stack for the next one",
                     requests=[r["id"] for r in rows])
            return 1
        try:
            held.ask(wake=True)
            if args.wait:
                lib.wait_for_requests(settings.db_path, [r["id"] for r in rows], held, log)
        finally:
            held.detach()
        return 0
    if args.action == "cancel":
        if args.id is None:
            print("cancel: which request (--id)?")
            return 2
        with lib.Store(settings.db_path) as store:
            ok = store.request_cancel(args.id)
        cmd.said("info", f"#{args.id}: {'cancelled' if ok else 'not open'}", request=args.id, cancelled=ok)
        return 0 if ok else 1
    held = lib.attach_fetcher(settings.db_path, log)  # pass
    if held is None:
        cmd.said("warn", "no fetcher answered (and none could be started): see the host-fetcher records in the "
                         f"log folder ({lib.logbook.folder()})")
        return 1
    try:
        print(json.dumps(held.ask(**{"pass": True})))
        lib.wait_for_fetcher(held, log)
    finally:
        held.detach()
    return 0


def cmd_audit(args, settings) -> int:
    """The auditors (auditors.py): `run` what the fetcher starts (the audits asked for, a sweep when one is due, else
    what waits in the fetch cache), `sweep` one now, `status` where they stand; symbols after `run` are gone over
    now."""
    from . import auditors

    return auditors.command(args, settings)


def cmd_service(args, settings) -> int:
    """The integrator's service from your logon (service.py): install, remove, status, or run (what
    the installed service runs: `serve` without the browser); `--daemon` holds the fetcher for good."""
    log = Command.of(args, "service").at(settings.db_path).log  # 1.19.0 (T41): `service run` the app, the rest commands
    daemon = bool(getattr(args, "daemon", False))
    name = getattr(args, "name", None) or ""
    port = getattr(args, "port", None)
    if args.action == "run":
        return service.run(settings, log, daemon=daemon, port=port)
    if args.action == "install":
        return service.install(settings, log, daemon=daemon, name=name, port=port, plugins=getattr(args, "plugins", None),
                               db_path=Path(args.db).expanduser() if getattr(args, "db", None) else None)
    if args.action == "remove":
        return service.remove(settings, log, name=name)
    return service.status(settings, log, name=name)


def apply_instance(args) -> bool:
    """`--name`, `--db` and `--plugins` applied to this process before its settings load, and so to
    the ones it starts (its environment): the integrator's name (LIMINAL_INTEGRATOR_NAME) and its
    own database (LIMINAL_DB: `--db`, else store/data/<name>/liminal.db: fetcher.instance_db), the
    plugins loaded (LIMINAL_PLUGINS_LOADED: names, or none; lib.select). Whether anything was set.
    ValueError: a name that cannot be one."""
    name = getattr(args, "name", None)
    db = getattr(args, "db", None)
    plugins = getattr(args, "plugins", None)
    changed = False
    if name:
        os.environ[fetcher.NAME_VAR] = fetcher.check_name(name)
        changed = True
    if db:
        os.environ["LIMINAL_DB"] = str(Path(db).expanduser())
        changed = True
    elif name:
        os.environ["LIMINAL_DB"] = str(fetcher.instance_db(name))
    if plugins is not None:
        lib.select(plugins)
        changed = True
    return changed


def add_instance_arguments(p: argparse.ArgumentParser, actions: str) -> None:
    """`--name`, `--db`, `--plugins`: an integrator of its own, and the plugins it loads."""
    p.add_argument("--name", help=f"{actions}: this integrator's name when it is not the only one (LIMINAL_INTEGRATOR_NAME): "
                                  "on a database of its own (store/data/NAME/liminal.db unless --db) and a page port of its "
                                  "own (--port)")
    p.add_argument("--db", help=f"{actions}: the database, its main file (LIMINAL_DB)")
    p.add_argument("--plugins", help=f"{actions}: the plugins loaded, their names comma separated (a part's name keeps its "
                                     "plugin), or none for no plugin at all; every plugin found without it "
                                     "(LIMINAL_PLUGINS_LOADED)")


def add_fetcher_arguments(p: argparse.ArgumentParser) -> None:
    """The `fetcher` command's arguments (the app's parser adds the same)."""
    p.add_argument("action", nargs="?", default="serve", choices=["serve", "status", "request", "pass", "cancel", "host"])
    p.add_argument("symbols", nargs="*", help="request: the symbols")
    p.add_argument("--id", type=int, help="cancel: the request")
    p.add_argument("--kinds", default="bars", help="request: what about them, comma separated (bars, live)")
    p.add_argument("--wait", action="store_true", help="request: wait here until each request has ended")
    p.add_argument("--limit", type=int, default=40, help="status: requests shown")
    p.add_argument("--port", type=int, help="serve, host: the page's port (LIMINAL_FETCHER_PORT, 8785; 0: a free one)")
    p.add_argument("--no-browser", action="store_true", help="serve: do not open its page")
    p.add_argument("--daemon", action="store_true",
                   help="serve: hold the fetcher for good as well, so it collects what it can on its own; otherwise it "
                        "runs only while a page is in touch")
    p.add_argument("--until-quiet", action="store_true",
                   help="serve: end once no page has been in touch for LIMINAL_QUIET_SECONDS (what the chart app's "
                        "front starts for itself when nothing answers at the integrator's port)")
    add_instance_arguments(p, "serve, host")


def add_service_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("action", nargs="?", default="status", choices=["install", "remove", "status", "run"])
    p.add_argument("--daemon", action="store_true",
                   help="install, run: the fetcher held for good (it collects what it can on its own); otherwise it "
                        "runs only while a page is in touch")
    p.add_argument("--port", type=int, help="install, run: the page's port (LIMINAL_FETCHER_PORT, 8785; 0: a free one)")
    add_instance_arguments(p, "install, run (status, remove: --name)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="liminal-integrator", description=__doc__)
    sub = p.add_subparsers(dest="command")
    f = sub.add_parser("fetcher", help="the fetcher: serve (its page here, in the browser; --daemon holds the fetcher "
                                      "for good), status, request SYMBOL..., pass, cancel --id N, host")
    add_fetcher_arguments(f)
    f.set_defaults(func=cmd_fetcher)
    s = sub.add_parser("service", help="the integrator's service from your logon (its page; --daemon: the fetcher held "
                                      "for good): install, remove, status, run")
    add_service_arguments(s)
    s.set_defaults(func=cmd_service)
    a = sub.add_parser("audit", help="the auditors: run (what the fetcher starts: the audits asked for, a sweep when "
                                    "due, else what waits in the fetch cache), sweep (one now), status")
    a.add_argument("action", nargs="?", default="status", choices=["run", "sweep", "status"])
    a.add_argument("symbols", nargs="*", help="run: symbols gone over now, out of turn")
    a.add_argument("--limit", type=int, default=20, help="status: findings shown")
    a.set_defaults(func=cmd_audit)
    return p


ACTIONS = ("serve", "status", "request", "pass", "cancel", "host")


def stored_ticker(symbol: str) -> str:
    """The name a symbol is stored under, from the text typed (TSE:7203: 7203.T; EUR/USD: EURUSD),
    or the text itself when the library cannot read it (the fetcher then says why)."""
    try:
        return lib.resolve(symbol).ticker
    except ValueError:
        return symbol.strip().upper()


def main(argv: list[str] | None = None) -> int:
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ACTIONS:  # `liminal-integrator serve`: the fetcher's actions at the top
        argv = ["fetcher", *argv]
    args = build_parser().parse_args(argv)
    # 1.19.0 (D23, T41): the command line is the process's first frame: its Terminal started now, before the settings
    # are read, so whatever fails from here on is a record of its source too (terminal.Command)
    cmd = Command.of(args)
    # 1.19.1 (D23 §3.7, the T41 review's n4): each command line starts a trace, its main thread's records in it. The
    # threads it starts (serve's page and its request threads; under `host` the host's accept, watch and client threads
    # and the fetcher's plugin workers) carry no trace: a thread begins with an empty context unless it copies its
    # starter's (Python 3.14 and later with sys.flags.thread_inherit_context set: free-threaded builds' default,
    # `-X thread_inherit_context=1`, PYTHON_THREAD_INHERIT_CONTEXT=1; there they carry this trace), and nothing starts a
    # trace per page request yet (1.19.2 and 1.19.3, the T41 verify's wording and its review's fixed). `host`, `serve`
    # and `service run` stay inside this span, so their main thread's records carry one trace id for the process's
    # whole life: the fetcher's loop under `host` (lib.Host.serve runs its work on the caller's thread) and the
    # daemon's loop are among those records.
    with cmd.log.span(f"{cmd.command} {cmd.action}".strip()):
        return _run(cmd, args)


def _run(cmd: Command, args) -> int:
    try:
        apply_instance(args)
    except ValueError as e:
        cmd.said("error", str(e))
        return 2
    # The settings read through the integrator's login (apps.Login, the root authorization): the user
    # environment until a daemon holds a login session of its own, so nothing changes hands differently yet.
    try:
        settings = lib.config.load_settings(login=lib.EnvironmentLogin())
        lib.set_read_only(settings.read_only)  # LIMINAL_READONLY: every store this process opens reads only
        lib.auditing.set_policy(lib.auditing.policy_of(settings))  # the auditors' policy: its plugin's, else the defaults
        return args.func(args, settings)
    except (lib.Behind, lib.LinkError) as e:  # a database on another system's drive that this software is ahead of
        if getattr(e, "liminal_recorded", False):  # (1.19.1, m5: recorded where it failed, with its traceback: the
            shown(str(e), err=True)                # service's page) printed for the person only
        else:
            cmd.said("error", str(e), err=True)  # (said, not altered), or one whose own system cannot be reached
        return 2
    except Exception as e:  # noqa: BLE001 - 1.19.2 (the T41 verify's not-blocking 1): any other failure already
        if not getattr(e, "liminal_recorded", False):  # recorded where it failed (the service's page: a port that is
            raise  # taken, any OSError) is printed only, one record as m5 meant; an unmarked one goes up to the
        shown(f"{type(e).__name__}: {e}", err=True)  # library's excepthook, its traceback kept there
        return 2
