# Changelog

## 1.19.3 (2026-12-07)

The O17 review's fixes for 1.19.2 (Desktop/planning/logs/2026-12-07/O17-followups/integrator/review.md: no blocker,
no major, two minors, four nits). Words and one test; no behaviour changed.

- **cli.py's comment on traces names the right threads** (m1): the fetcher's loop under `host` runs on the main
  thread (liminal-libs' `Host.serve` runs its work on the caller's thread), inside the command line's span, so its
  records carry the trace, as the daemon's loop's do. The threads with no trace are serve's page and its request
  threads, and under `host` the host's accept, watch and client threads and the fetcher's plugin workers.
- **1.19.2's "one error record" is scoped to the integrator's own command line** (m2): `liminal-integrator serve`,
  `service run` and `python -m liminal_integrator service run` (the installed task or unit, the platform's boot
  service). Charts' pass-through (`liminal-charts fetcher serve`, `liminal-charts service run`) calls `cmd_fetcher`
  and `cmd_service` itself, not `_run`, so there a taken port is still two error records, as in 1.19.1: a follow-up
  of liminal-charts (its `main` given the same clause) or of liminal-libs (its excepthook keeps no record of an
  exception marked `liminal_recorded`).
- **"A thread begins with an empty context" is qualified** (n1): on Python 3.14 and later a thread copies its
  starter's context when `sys.flags.thread_inherit_context` is set (free-threaded builds' default,
  `-X thread_inherit_context=1`, PYTHON_THREAD_INHERIT_CONTEXT=1), and serve's page then carries the command line's
  trace. The CHANGELOG lines and cli.py's comment say so.
- **The m5 test counts the records the interpreter would keep** (n2): undone, the failure goes up out of `cli.main`,
  and the test hands it to the library's excepthook, as the interpreter does at the process's end, so the second
  error record is counted, not inferred.
- 1.19.1's m5 line is noted as 1.19.2 extended it (n3); tests/test_terminals.py's docstring names 1.19.2's tests and
  1.19.3's change (n4).

Tests: one changed in tests/test_terminals.py; undone (1.19.2's handler removed) it fails on two error records
(logs/2026-12-07/O17-followups/integrator/).

## 1.19.2 (2026-12-07)

O17's follow-ups of the T41 verify (Desktop/planning/logs/2026-12-05/t41/verify.md, not blocking 1 to 3).

- **A page that cannot be served is one error record whatever failed, under the integrator's own command line**
  (not-blocking 1; scoped in 1.19.3: charts' pass-through calls `cmd_fetcher` and `cmd_service` itself and is still
  two): `cli._run` now prints any failure marked `liminal_recorded` (the service's page marks what it recorded with its
  traceback: a port that is taken, any OSError) and returns 2, as it did for LinkError and Behind only. Until now such
  a failure went up to the library's excepthook, a second error record with its traceback, though 1.19.1's line said
  one. A failure no one recorded still goes up.
- **n4's words** (not-blocking 2): 1.19.1's line and cli.py's comment said the threads a command line starts "begin
  their own" trace. They carry none: a thread begins with an empty context (unless it copies its starter's: Python
  3.14 and later with `sys.flags.thread_inherit_context` set; qualified in 1.19.3), and nothing starts a trace per page
  request yet. The comment now says so, and that `host`, `serve` and `service run` stay inside the span, so their
  main thread's records carry one trace id for the process's whole life.
- **m6's bound has a test** (not-blocking 3): with 65 kinds of failure (`FOLD_KINDS` is 64) the oldest is said (its
  repeats) and forgotten, and when it comes back its traceback is written again. No code changed there.

Tests: two new in tests/test_terminals.py; each fails with its change undone
(logs/2026-12-07/O17-followups/integrator/).

## 1.19.1 (2026-12-05)

The T41 review's fixes (Desktop/planning/logs/2026-12-05/t41/review.md: no blocker, one major, nine minors, seven
nits), its three questions taken as recommended: Q1 (a), Q2 (a), Q3 (a).

- **A command's log lines reach a stdout that is not a console again** (M1). From 1.19.0 they reached a person's
  console only (the log thread's echo), so a pipe, a file, a script, CI, `| tee` and an agent's Bash tool lost
  `service install`'s outcome and errors, the instructions after it, and the progress of `request --wait` and `pass`.
  A Command of kind command now prints each of its lines wherever stdout goes, in `logs.line`'s form as 1.18.3's shim
  did, masked as the record is when it is not a person's console; the record is marked echoed, so a console shows it
  once. `serve`, `service run` and `host` (kinds app and host) keep D23's echo, a person's console only.
- **Every print of ours is a console copy, never a second record** (m1, n2): `said` and the auditors' summary are
  printed inside the library's `echoing()` (`terminal.shown`), as `logs.Logger.write` prints, so a windowless process
  (pythonw; the auditors, started with DEVNULL) keeps one record of each, not two; off a console they are masked.
- **A record said or kept names its caller's line** in `src` (cli.py's), not one line inside terminal.py (m4).
- **A page that cannot be served is one error record** (m5), with its traceback, where it failed; the command line
  prints it and keeps no second one (for LinkError and Behind only until 1.19.2, which extended it to any failure the
  page recorded). A settings failure, which no one else recorded, is still kept.
- **A tick that keeps failing writes its traceback once** (m6, Q2 (a)): the first failure of a kind (its type and the
  line that raised it) is `error` with its traceback; its repeats are counted and said as one `error` record with the
  count (`repeats`) every 10 minutes (`FOLD_SECONDS`) and at the loop's end. Every 2 s it had been about 80 MB a day.
- **The auditors' run line is `warn` when any part counts mismatches** (m7): the cache's today; a sweep's or the
  symbols' once liminal-libs' `Sweep.run` counts them (a libs follow-up: a sweep's mismatching pull stays `info`
  until then).
- **A logon task whose start was refused** is `warn`, said as registered but not started now (its code), never as
  "started now" (m8; the Windows twin of 1.19.0's systemd fix).
- **A request that could not be assessed, and one that could not be started**, are `error` with their tracebacks
  (m9); a busy database stays `warn`.
- **The integrator's name in the records** (n1) is `--name`, else LIMINAL_INTEGRATOR_NAME (a named fetcher's
  auditors inherit it), and only a name that can be one (a refused name is named nowhere).
- **Each command line is a trace** (n4, Q3 (a), D23 §3.7): its records carry one trace id, the next command line's
  another. The threads it starts (serve's page) carry no trace (corrected in 1.19.2: this line said they "begin
  their own"; a thread begins with an empty context unless it copies its starter's (Python 3.14 and later with
  `sys.flags.thread_inherit_context` set, qualified in 1.19.3), and nothing starts a trace per page request yet).
- `docs/CLASSES.md`'s `Command` lists `of`, `at`, `identity`, `legacy` and `log` (n5).

Tests: 14 new in tests/test_terminals.py, three updated there (m9's levels and tracebacks; the "nothing to run"
call's stop-event watcher ended with its test, n7) and one in test_service.py (m2: it imports the bridges itself, so
it passes alone). The conftest gives back SIGINT too (n7: `kept_signals`). The review's m3, six lines of 1.19.0 no
test held, each has one now. Every change fails its test undone (logs/2026-12-05/t41/fix-undo.log). Left as they
were: lib.py's `install_logs` fallback (n6: dead with the floor at 1.116.5, kept for the conftest's recorder; its
removal has no behaviour a test could hold); the libs findings (host.py's work failure at `info`, auditing.py's
mismatching pull at `info`), liminal-libs' own.

## 1.19.0 (2026-12-05)

D23's T41 (Desktop/planning/logs/2026-12-03/net-logging/design-v2-final.md, §1.2 and §5.1 step 2): the integrator's
command lines and auditors as Terminals, their failure lines leveled. On liminal-libs 1.116.5 (its floor now: the
Terminal base, App and Host as Terminals, `logbook.frame`, the bridges; T37 to T37d).

- **Each run of the command line is a Terminal** (`terminal.Command`, a `liminal_libs.terminal.Terminal`), started as
  soon as the arguments are read, before the settings, so a failure there is a record too. By D23's source table:
  `host` is `host-fetcher` (kind host); `serve` and `service run` are `app-integrator` (kind app); `status`,
  `request`, `pass`, `cancel`, `service install|remove|status` and `audit run|sweep|status` are `app-integrator` of kind
  command, with `fetcher request`, `audit run` and the like in their records' `command` field (until now the fetcher's
  and the service's commands wrote as the app itself, and the auditors as `auditor`); an integrator named with
  `--name` adds `integrator`. The Terminal's start installs the library's bridges (logging's records, warnings, an
  uncaught traceback), so `lib.install_logs` is no longer called; `logs/liminal.log` beside the database is named in
  the process file's header as its old file, for the apps' panels. Charts' `fetcher` and `service`, which call these
  entry points with their own parser's arguments, get the same.
- **`Fetcher`, `Service` and `FetcherLink` inherit the Terminal base.** Their `log` is an emitter: the one given kept
  as it is, a shim (charts' `host fetcher`) made into host-fetcher's own, a plain callable (a test's list) an extra
  output beside the records. `run_host` gives the Host and the Fetcher one emitter, host-fetcher's. The Fetcher's app
  keeps its own source, app-integrator, which its plugins' records name as their app.
- **Failure lines have their levels** (no level guessed from the words at run time, D23 Q16): a tick that raised and
  the plugins' own fetching failing are `error` with their tracebacks; a request served by no feed, with nothing to
  collect or not assessed, a request waiting again after a busy database, a child killed at its deadline, a stop event
  that could not be set, an audit whose process ended first, scans that could not be read, no fetcher answering, the
  fetcher ended, no platform that installs, nothing to run, and a database change not asked of a platform that is down
  are `warn`; a request that could not be started, the task not registered and the page not served are `error`.
  Everything else stays `info`.
- **The command line's outcomes are records as well as printed:** a request asked (its ids and kinds), no fetcher
  answering (warn), a request cancelled, the settings' failure and a name that cannot be one (error). Each is printed
  once for the person and kept unechoed, so a person's console never shows it twice (in a windowless process it was
  kept twice: 1.19.1). The command's other log lines reached a person's console only (1.19.1 prints them again
  wherever stdout goes).
- **The auditors' run line** carries its numbers as fields (`sweep_series`, `sweep_holes`, `cache_pulls`,
  `cache_mismatch`, ...) and is `warn` when a pull audited from the cache did not match its copy.
- **A systemd unit that could not be enabled and started** is said as an `error` and its code returned; until now
  the same words as a success followed systemctl's refusal.
- `page_url` names "its log" for a free port, not `logs/liminal.log`, which no process writes since liminal-libs
  1.116.0.

Tests (tests/test_terminals.py, 23 new; three updated in test_service.py and test_auditors.py): each way in a
Terminal of its own source, kind and fields; the work given the command's emitter and the old file named in the
header; a failure before the settings an `error` record; the command line's outcomes kept once, never echoed to a
person's console; the Fetcher, the Service and the FetcherLink Terminals, the app's own source; every leveled line at
its level, the tracebacks kept; the auditors' figures and their `warn`; the unit's refusal; and, end to end, the
auditors' command's records in its process file. No process starts and no port opens; each Terminal writes the test's
own folder. Every new test fails with its change undone (13 undo checks, logs/2026-12-05/t41/undo.log); six lines of
the change no test held (the review's m3) have tests in 1.19.1.

## 1.18.3 (2026-12-04)

On liminal-libs 1.116.1 (D23's T37 and its review fixes; its floor now): each process writes its own file of records
under the log folder, and the library's Logger is a shim. No source change here; the tests follow D23's names (the T37
review's M2): serve's and the service's log source is `app-integrator` and the fetcher host's `host-fetcher` (the
names given kept as `short`), and a named integrator no longer makes a `logs` folder beside its database. The tests
fail on liminal-libs 1.115.1 and pass on 1.116.1.

## 1.18.2 (2026-12-04)

Timestamps on every log for performance review (the user, 2026-12-04; liminal-libs 1.115.0, its floor now). Each
line of liminal.log names its source: `integrator` (serve, the service), `fetcher` (the fetcher's host process),
`auditor` (`audit run|sweep`), after the standard stamp and pid. Each of those processes installs the library's
`logging` and traceback handlers, so a record or an uncaught traceback lands stamped in the log. Timed with
`timed` (`label: 123.4 ms`): the fetcher's standing pass (`fetcher: pass`), the plugins' own fetching (and each
plugin's pass, in the library), the fetcher's start and its plugins' attaching, and an auditors' run.

The review's fixes (Desktop/planning/logs/2026-12-04/log-timestamps/review.md): the pass's line says what it times
(`fetcher: its pass planned and started`: the feeds' runs go on in their own processes, each timed there), the
start's (`fetcher: its objects built`); `lib.py` has stand-ins for `install_logs` and `timed` beside a liminal-libs
older than 1.115.0, so the integrator still starts; the tests record each `install_logs` call, and serve, the
fetcher's host, the service's run and the auditors are each checked for it, the pass for its timing line.

## 1.18.1 (2026-12-04)

A request is served by a run that synced its symbol in the second it was asked. `check_active` weighed the feed's
`synced_at` (stamped to the second, `Store.set_synced`) against the tick's time of the ask (to the microsecond): B3's
run reads its files in under a second, so PETR4.SA asked at 08:20:36.6 and synced at 08:20:36 read as not served,
and once the run ended the request failed ("served by no feed; b3: its run ended without it") with its daily bars
stored. The ask is weighed to the second now. Found while making a watched B3 listing open at once (liminal-charts
0.2.28: opening, or watching, a manual feed's listing asks the fetcher for it; its end-to-end test drives this
fetcher and fails on 1.18.0 for this). `__version__` said 1.17.0 since 1.18.0; it says 1.18.1 with the project.
Tests: a run that served the symbol in the second it was asked serves the request (fails with the comparison to the
microsecond put back).

## 1.18.0 (2026-12-03)

The fetcher plans with what the plugins' capability scans found (the user, 2026-12-03, after changing their Massive
subscriptions: "did the capabilities scan catch it and adjust fetching?"). Every liminal_charts command applies the
plans the scans found where the user set none (`Scans.apply`), so each feed's run (a liminal_charts process) always
fetched on them; the fetcher itself read the settings once at its start without them, so its assessing (a request's
offers and jobs), its standing pass and its wake-up (`next_due`) saw the user's or the default plans: Massive's
classes found paid (plugin-integrator-massive 0.4.0 finds every class's plan) were planned here as free, with the free
plan's delays. `Fetcher.planned` gives the settings with the scans' plans, read again every `PLANS_S` (60 s) and at
once when the settings are replaced (the database, reading-only and offline settings stay the fetcher's own; scans
that cannot be read leave the settings as they are, said in the log); `tick`, `pass_due` and `standing_pass` use it.
Tests: the standing pass assesses with the plan a scan found (fails with the fix undone), the user's own setting wins,
unreadable scans change nothing.

## 1.17.0 (2026-12-03)

Manual downloads (liminal-libs 1.114.0, plugin API 2.5; the user, 2026-12-03: "in the case where downloading
automatically is forbidden, allow for the plugin tab, to either download them manually, or to proxy to a browser to
allow manually downloading, and then searching the computer for the recent download"). A feed whose source's terms
forbid automated collection (B3's COTAHIST files, plugin-integrator-b3 0.4.0) declares it, and the fetcher never
fetches for it:

- **The standing pass** (`Fetcher.standing_pass`) leaves such a feed alone and names it in its line ("manual downloads
  only (their sources' terms forbid automated collection), nothing new imported: b3"; the answer's `manual`). Its run
  reads only the files the person imported, so the pass holds it only when an import is newer than the feed's latest
  run (`liminal_libs.sources.manual.awaiting_load`), never on the clock alone. A ledger that cannot be read holds
  nothing on a guess.
- **A request** (`Fetcher.take_requests`) whose plan has such a feed says so in its detail ("b3: manual downloads only:
  it reads the files you imported (its page lists the ones it still wants)"); its run is held as any feed's, since it
  reads local files only.
- The page's part (the files wanted, Find my downloads, Import) is the charts' code the integrator serves
  (liminal-charts 0.2.24): no new route here, so routes.py and app.py are as they were. Requires liminal-libs >= 1.114.0.
- Tests: the pass leaving a manual feed alone and holding it once an import waits; a request's detail.

## 1.16.3 (2026-12-01, provisional)

Its tests keep nothing in this PC's data folder nor in the user's environment (Monday list item 12: tests that write
the user's real environment).
Tests only: the integrator's own code did not change.
- **Every test's data folder is its own** (tests/conftest.py, `data_apart`): LIMINAL_HOME names a workspace in the
  test's own folder, so the data folder (liminal_libs.layout.data_dir: the workspace's store/data, else ~/LiminalData)
  is there. The named-integrator test (`serve --name paper`, `service install` and `service run --name paper`, no
  --db) made that integrator's log folder in the real one: `store/data/paper/logs` and `~/LiminalData/paper/logs`
  were found on 2026-12-01, both empty and both from 2026-11-03, the day the test came in. They are left where they
  are: removing them is the user's.
- **A new test** (`test_an_integrator_named_on_the_command_line_keeps_its_folders_in_the_tests_own`): the data folder
  is the test's own, and a named integrator's database and log folder are made in it; without the guard its first
  assertion fails, before anything is made.
- **A setting a test saves stays in the process** (tests/conftest.py, `_nothing_kept_in_this_users_environment`,
  every test; the platform's suite has had its own since 2026-11-26): an integrator given no login holds the user's
  environment (EnvironmentLogin), whose save keeps a setting on Windows in this user's Environment key in the
  registry. In a test it is kept in this process's environment and undone at the test's end; a stand-in registry is
  written as before, and off Windows nothing changes. No test was found saving there on 2026-12-01 (a full run under
  an audit hook that refused every registry write); the guard keeps it so for the tests to come. Its test
  (`test_an_integrator_given_no_login_keeps_a_setting_a_test_saves_in_the_process`) refuses the registry's way in
  itself, so nothing is written either way; without the guard it fails.

## 1.16.2 (2026-11-30, provisional)

Its suite on liminal-libs 1.111.0 (the review's second pass, NL 6; the user, 2026-11-27: "An app started with its login
turned off: refuse page-only asks"). Tests only: the integrator's own code did not change.
- **The code base's test gives the integrator a stand-in login.** This suite starts the integrator with its login
  turned off (`LIMINAL_INTEGRATOR_LOGIN=none`, conftest), and since 1.111.0 such an app shows no one at its page, so
  the remotes' fetch (`POST /api/codebase/fetch`, a person's at the page alone) was refused there (401). The test now
  gives it the library's stand-in (`liminal_libs.apps.standins.PersonLogin`, through `use`) and asks the fetch for a
  person shown (202, as before) and for no one (401, and git asks no remote).
- **A new test** (`test_with_its_login_turned_off_no_remote_is_asked`): the integrator as this suite starts it refuses
  the fetch in words that name `LIMINAL_INTEGRATOR_LOGIN`, and asks no remote.
- On a library before 1.111.0, which answered that fetch with the login turned off, no stand-in is given and the new
  test is skipped, so the suite holds on either.

## 1.16.1 (2026-11-26)

The integrator's own External and Internal API (Monday list item 17; the user, 2026-11-16: "for all apps, and all
plugins, there should be an external api tab, and an internal api tab, the internal api is for interfaces the plugin
shares with the rest of the app, the external should be all the SDKs/APIs the plugin associates with"), drawn as
"This app", the first entry of its page's Plugins view (liminal-charts 0.2.10):
- **Its Internal API.** `GET /api/app/apis` (answered by its frame: the data API leaves it there) lists its routes as
  the server at its port answers them (`IntegratorApp.routes`): the data API's first, as the charts list them
  (`lib.page_routes`: liminal-charts' `gui/routes.py`), the frame's writes that server does not answer said so in
  the integrator's words (`POST /api/app/stop` ...: its service ends on its stop event, or on SIGINT or SIGTERM),
  then its own six (`routes.py`: the Databases view's three reads and its form, the auditors' read and their run).
  Beside them the platform it links over liminal-net (`LINKED`) and a few words of its own (`INTERNAL_NOTES`: the
  page is the charts' code here, the fetcher's host is reached over its pipe alone, the login is an object held
  here, the AI assistants are the platform's).
- **What its code calls on its plugins.** `CALLS` and `ATTRIBUTES` are what its own modules take of a plugin (the
  auditors' plugin, auditors.py); `calls_with_page()` adds the data API's (liminal-charts' `ChartsApp.CALLS`,
  `lib.page_calls`) on the object when an Internal API is first asked, so a plugin's Internal API on its page says
  what the data API calls on it.
- **Its External API.** `IntegratorApp.apis` (`apis.py`, imported when asked): SQLite through Python's sqlite3 and
  the files' own pages, DuckDB, MongoDB through PyMongo (the Databases view), the Task Scheduler's cmdlets and a
  systemd user unit (`service install`), Python's signal module (the service's stop) and git (Codebase). Every
  address is one already read on a maker's page for a card that landed before, with that card's day.
- A charts from before 0.2.10 has no table and no calls: its own six routes and its own calls alone, and nothing
  fails. Its page shows "This app" once the integrator is restarted (its index.html is kept for the process).

## 1.16.0 (2026-11-25)

A store's pick naming an instance (Monday list item 10; item 30, step 7), on liminal-libs 1.91.0:
- **Where the picks are opened.** A plugin's documents go where its Store pick says (liminal-libs `stores.py`): a bare
  engine as before, or an instance added on the platform's Databases section, `engine:instance` (`postgres:main`).
  The fetcher's writes (the plugins' own fetching, the headlines) open such an instance through its database plugin's
  `open`, in this process, with the integrator's login; no hop, and nothing moved: what the store left holds stays
  where it is. An instance that cannot be used is refused in words where it is written, never written elsewhere.
- The fetcher's app knows its database (`IntegratorApp(..., db_path=)`), so its database plugins speak of the fetcher's
  data folder (a SQLite file added there, a store's instances read for it).
- The fetcher's end closes the connections kept to those instances after its store (`lib.close_instances`), so each
  is let go after its last write.
- The libs floor is 1.91.0.

## 1.15.0 (2026-11-25)

The integrator inherits the platform core (Monday list item 30, step 4; the user, 2026-11-24: "through the rust
interface", then "inheritance bro"; 2026-11-25: the instance forms move to the platform's Databases section, the
platform the only writer of instance settings, the integrator keeping the figures), on liminal-libs 1.90.0:
- **`IntegratorApp(Platform)`.** The integrator's app is built on the library's platform core
  (`liminal_libs.apps.platform.Platform`), not on the liminal-platform app: `PLATFORM_NEEDS = ("database",)`, so it
  attaches the database plugins (platform plugins since liminal-libs 1.90.0) by that need with its own login, in its
  own process, and opens its databases there (the data path pays no hop). It is not the writer (`PLATFORM_WRITER`
  stays false) and serves no Databases section of its own. `attach_plugins` attaches its system's plugins and the
  kinds it needs, each once.
- **The instances' list is the library's.** `GET /api/databases/plugins` answers the platform core's
  `databases_overview` (liminal-libs `apps/databases.py`): the same rows, with `writer: false`, and each plugin's
  `can` all false with why: "change this on the platform's Databases section". `instances.py` is now the library's
  names imported (`overview`, `ask`, `elsewhere`, `Asked`, `ours`, ...), not copies of them.
- **A change goes to the platform, over liminal-net.** `POST /api/databases/instances` answers a test here, in this
  process; a change (new, connect, share, port, credentials, forget) is asked of the running platform through its
  node `platform-databases` (`Platform.change_on_platform`), reached without a launcher, and made there through its
  login, never written here. Its refusal comes back as it was said there (its status, its words, what accepts it),
  and the folder's figures are listed again after a change. With no platform running the integrator answers 503,
  "change this on the platform's Databases section; the platform is not running", writes nothing and starts nothing.
- **Fix: a refusal's `accept` reaches the page.** The route returns `e.status, e.answer()` on `Asked`, as the
  platform does: the frame's handler of a `Refused` sends only `{"error"}`, so the page's second question (a server
  off this machine: `accept_remote`) was never asked through the integrator's own server.
- **Fix: a database plugin left out at loading is said under either name.** `load_errors` is the library's, whose
  `ours` matches `plugin-platform-*` as well as `plugin-integrator-*`; the integrator's own matched only the old
  names, so a renamed plugin that failed to load was left off the page.
- The library's floor rises to `liminal-libs>=1.90.0`.
- Tests on stand-ins (`test_instances.py`): a running platform of the library's core with its own copies of the
  stand-in plugins and the same user's environment, served as a stand-in liminal-net node (nothing listens, nothing is
  started); the integrator's change made there, its refusals and `accept` back, the platform not running said in
  words; `conftest.py` refuses any real liminal-net node in a test.

## 1.14.0 (2026-11-24)

An end in good order (Monday list item 38; the shutdown audit of 2026-11-24: "service: ended" was in no day's log, and
the derived-bar build ran on 20-60 minutes past a stop), on liminal-libs 1.87.0's lifecycle:
- **The extras and the auditors end when the fetcher lets go.** `sync --extras-only` and `audit run` are started
  through `lifecycle.spawn(owner="integrator", tied=True)`: written in the process ledger and tied to the fetcher (its
  job object on Windows, PR_SET_PDEATHSIG on Linux), so they end with it however it ends. Spawned children rather than
  held hosts: a host outlives a fetcher that is killed, and the auditors' code is the integrator's, not the hosts'.
  `let_go` (the fetcher's stop) tells each TERM, its own stop event on Windows (`LIMINAL_STOP_EVENT` in its
  environment, a console-less pythonw hears no signal) and SIGTERM elsewhere, waits for both together up to
  `CHILD_STOP_S` (10 s), then kills what is left with its tree (`end_children`). They were left to finish.
- **The auditors stop between series.** `audit run` listens for that stop (`fetcher.listen_for_stop`) and passes it to
  `Sweep.run(stop=)`; stopped, no sweep is begun, the sweep's cursor keeps its place and an audit asked for is left
  open for the next run rather than marked done.
- **The fetcher is a part of its app.** `IntegratorApp.parts()` is the fetcher in the fetcher host's process
  (`Fetcher.signal`: its loop ended and waited for until its runs are let go, its children ended and its store
  closed), and the host's end now stops the integrator's app (`secure=app.stop`): the fetcher's writes secured first,
  then the plugins told together under one deadline and let go. They were left attached at the host's end.
- **The service ends on its stop event.** `service run` / `serve` waits on `Local\liminal-stop-integrator` (which
  liminal-signal sets) as well as SIGINT/SIGTERM, and at its end gives the page's server 5 s to go down, lets the
  fetcher go with a word (a detach: the fetcher host ends at once, where a service that was killed left it waiting
  out its idle time) and stops the page's frame.
- Tests on stand-ins (`test_stopping.py`): a spawn whose children record TERM and KILL (one heeding TERM, one killed at
  the deadline, by a stand-in clock), both on the stop event and on SIGTERM; the app's parts and the host's secure;
  the signal waiting for the run's end; the auditors stopping; a child hearing its event; the service ending on its
  event alone with the fetcher detached.

## 1.13.4 (2026-11-24)

Codebase on the integrator's page (Monday list item 15: "Codebase in the login's, the integrator's and the charts'
pages (the platform has it)"; the user, 2026-11-16: "this class will be added to all the 'apps' just like
connections"):
- The integrator's code base is the library's object its frame holds (`IntegratorApp.codebase`, liminal-libs 1.59.0):
  its repositories, how far each is behind its remote, each language's share, what the integrator runs from (its own
  code, the library, its plugins). Its page draws it as a view of its rail with liminal-charts 0.2.4, which also passes
  the page's `POST /api/codebase/fetch` (the remotes asked, on the user's click) to this frame; until then the page's
  `GET /api/codebase` already reached it and the fetch was a 404.
- A test holds the route's shape through the frame's own server (a workspace of the test's own, a stand-in runner: no
  git runs).

## 1.13.3 (2026-11-24)

The review of 2026-11-21 on your desktop (Monday list item 26), its P3s in the integrator:
- **No auditors' process while another holds their claim.** A fetcher that did not hold the claim `audit` started one
  every minute while the sweep was due, each finding the claim taken (`check_auditors`). While another process holds
  it (a hand-started `audit run`, the other installation's), none is started: the sweep under way there is not due
  here, and an audit asked for waits for the claim to be free.
- **A request for bars and an audit keeps its audit.** Only a request of the audit alone reached the auditors; one
  whose kinds held audit with others (`request --kinds bars,audit`) was fetched and its audit lost. The audit is now
  asked of the auditors as a request of its own, as the page asks it, and the request fetches the rest.
- **A feed run by hand is waited for.** A feed whose run was started by hand on this installation (it holds the claim
  `feed:NAME`) made a request for it fail: the run started for the request was refused, and the request was counted
  as served by no feed. Such a run is now waited for like the other installation's (`waiting for NAME (fetching in
  process PID)`); when it ends without the symbol, the feed's run is held here.
- **A named integrator's logon task on a path with a space.** The task's arguments were joined with plain spaces, so a
  database on such a path was split in two; each is now quoted for Windows (`subprocess.list2cmdline`).
- Three tests no longer assume the auditor and database plugins absent: they hold whichever are installed.

## 1.13.2 (2026-11-24)

The review of 2026-11-21 on your desktop (Monday list item 26): a request could stay assessing until the fetcher
restarted. Once taken (`request_next`), a step after it that raised (a busy database writing its priority, a
feed's run that could not start) left it assessing and out of the fetcher's hands, and `request --wait` waited
for ever. Such a request is now waiting again when trying again can help (the database locked or busy, taken on
the next tick), else failed in the error's words; a write that meets the same busy database is tried again on
the next tick.

## 1.13.1 (2026-11-24)

The review of 2026-11-21 on your desktop (Monday list item 26), checked against the checkout: a page's request could race the quiet watcher. It decided under its lock that no page was in touch,
then let the attachment go and ended the server (`serve --until-quiet`) outside it, so a request in between lost the
fetcher it had just attached to and the server ended under it. The decision and the taking of the attachment are now
one step under the lock (`FetcherLink._quiet_step`), and the server ends only if no page came in touch meanwhile.

## 1.13.0 (2026-11-18)

The auditors: what runs them, and what their page asks (the user, 2026-11-15: "auditors should run if a symbol is
updated, or periodically"; "For the integrator, there needs to be a plugin called auditor and it will manage the
configuration of auditing data"; and 2026-11-18: "an auditor plugin, for auditing sources and maintaining the integrity
of the feeds; for the integrator"). Needs liminal-libs>=1.64.0 (the fetch cache and the auditors: `spool.py`,
`storage/pulls.py`, `auditing.py`; plugin API 2.4). Their options are a package of their own
(plugin-integrator-auditor); without it they keep to the defaults.
- **A pull is audited as it closes**, by the feed's run that made it (the library's). What is left runs in a process
  of its own, `liminal-integrator audit run` (`auditors.py`): the audits asked for, a sweep when one is due, else what
  still waits in the fetch cache. It ends when its work is done or the policy's minutes are spent: nothing stays
  running. One at a time on a database (the claim `audit`), whichever installation starts it. A copy that reads only
  audits nothing.
- **The fetcher starts it** (`Fetcher.check_auditors`): when a request of the kind `audit` waits, and when the sweep is
  due by the policy's interval (looked at once a minute). An audit asked for is on the fetcher's stack like any other
  ask and is said there as handed to the auditors; one whose process ended without finishing it is said as failed.
  The fetcher's status says whether the auditors run.
- **`GET /api/auditor`**: the auditors for their page: the policy as the login has it now (a choice made a moment ago
  counts), the fetch cache by state and size against its cap, the pulls verified so far (counted: a pull that passed
  is not kept in the ledger), the last sweep, whether one is due, the findings, the
  audits asked for, the plugin, and whether a process is at work. A setting that is none of an option's choices is
  said in words, and the defaults apply meanwhile.
- **`POST /api/auditor/run`** `{what: "audit" | "sweep", symbol?}`: what waits in the cache (or one symbol) audited
  now, or a sweep now, asked as a request. A copy that reads only refuses.
- **`liminal-integrator audit run [SYMBOLS...] | sweep | status [--limit N]`**: what the fetcher starts, a sweep now,
  and where the auditors stand in a terminal.
- Every command sets the auditors' policy once it knows its settings (the plugin's, else the defaults).

## 1.12.0 (2026-11-16)

The database plugins' instances on the integrator's page (the user, 2026-11-15: "for the integrator i need plugins for
each type of database and in each plugin can setup either new databases or connections to existing databases using
many different types of IP or IPC methods. each instance in the plugin has it's own configuration how it's shared,
ports, permissions etc"). Needs liminal-libs>=1.61.0 (its database kind: `storage/databases.py`, plugin API 2.3). The
plugins are packages of their own (plugin-integrator-sqlite, -duckdb, -mongodb); with none installed the page is as it
was.
- **The integrator holds the database plugins** (`instances.py`): attached with its login, so what you add to an
  engine's own instances is kept through it.
- **`GET /api/databases/plugins`**: every engine's plugin with its instances as the page draws them: what each
  holds, where it is, the method it is reached by, who else may attach, its state; its API card and what it knows of
  its engine; and for a plugin's own instances the figures the Databases view already has of the data folder (its
  files and their size: nothing more is opened). Who is on this database now, by its claims, is listed for the Share
  form. A database plugin left out when the plugins were loaded is said, with why.
- **`POST /api/databases/instances`**: one of the page's forms answered by its plugin: test, new, connect, share,
  port, credentials, forget. A change is made only once the page confirmed it. A refusal that names what accepts it
  (a server off this machine) goes back with that name, for the page's second question. A password is never logged
  or echoed, and is taken out of whatever an engine says of its failure.
- **The Databases view lists the instances too**: a database made in the data folder's `instances/` has a group of
  its own, and a file connected from outside the data folder is listed with the folder's own, so its tables can be
  looked into like any other's.

## 1.11.0 (2026-11-15)

The integrator on a database that another system holds (the suite a second time inside WSL, on Windows' own files).
Needs liminal-libs>=1.57.0 (its link: a SQLite file on another system's drive is opened by that system alone).
- **The Databases view** opens each SQLite file through the library's link (`storage.link.connect`, read-only), and
  its time limit on a count is the link's (`link.time_limit`), so its figures come from the system that holds the
  files.
- **A fetcher that reads only writes nothing** (LIMINAL_READONLY, as the suite in WSL first comes in). It used to
  write its status, take back the requests of a fetcher before it, and mark the waiting requests failed. Now a
  request is another fetcher's to take, the status in the file stays that fetcher's own, and the command line seals
  every store the process opens (`storage.set_read_only`), as the charts' does.
- **A page that reads only starts and holds no fetcher** (`FetcherLink(held=False)`; `serve --daemon` too): one
  here would have nothing to do. The page shows the status the fetcher that writes on the database left in it.
- **A database that is behind this software** on another system's drive is said at the command line, in the
  library's words (`storage.common.Behind`), and left as it is: its own system brings it up to date. So is a
  helper that cannot be reached (`storage.link.LinkError`: the other system has no link yet). One line, exit 2.
- **A page that cannot be served ends the service.** The page's thread ended on such a database and the process
  stayed up with no page; it now ends with the reason, so whoever keeps it running sees it failed.

## 1.10.0 (2026-11-15)

The fetcher beside another installation's on the same database (the user: "If i run integrator on both sides, there
cannot be any conflicts, so if one symbol is being operated on, the other integrator would have to operate on another
symbol"). Needs liminal-libs>=1.56.0 (its `claims.py`). With one installation on a database nothing changes.
- **The runs going are every system's.** The standing pass looked at lock files, which name a process only its own
  system can look up: from the other system a held run looked dead. It now asks the claims (`claims.feed_runs`) and
  leaves a feed the other installation is fetching.
- **A request waits for a feed fetched elsewhere.** Its feed's run is not started here, where it would be refused, and
  the request says so ("waiting for massive (fetching on linux::Ubuntu)") instead of failing with "its run ended
  without it". That run reads the same stack and takes the symbol next. If it ends without the symbol, the feed's run
  is held here.
- **A fetcher starting takes back only what a fetcher that is gone left.** Each fetcher says it is at work
  (`claims.present`), and the library's `request_reset` leaves the requests another fetcher is collecting. Until now it
  reset every one.
- **A fetcher that is offline or reads only leaves the requests** to a fetcher that can serve them, when one is at
  work on the database. It used to take each and fail it.

## 1.9.1 (2026-11-15)

Found running the suite on Linux (the user: "check for bugs in the linux environment"): the systemd user unit
`liminal-integrator service install` writes had its interpreter's and its database's paths bare. systemd splits those
lines on spaces, so a data folder with a space in its name gave the service half a path and it opened another
database; a percent sign was read as one of systemd's specifiers. The unit's words are now written as systemd reads
them (liminal-libs 1.53.1's `systemd.py`). Needs liminal-libs>=1.53.1. Windows' scheduled task is unchanged.

## 1.9.0 (2026-11-15)

The integrator inherits the login (the user, 2026-11-14: "the platform and integrator inherit the login function, they
are separate login instances, class vs object"): `IntegratorApp.LOGIN`, an object of the login class its frame holds
(liminal-libs 1.52.0 `App.login_object`), its users the integrator's own (the login's folder `integrator`), answered
under /login/ at 8785 by its page's server (liminal-charts' serve_integrator): the page is its sign-in until signed in
there, its lambda at the rail's foot. The data API is not behind it (the chart app's front reads it); nothing is started
for it and it has no port of its own ("i only want ports for liminal-login ; liminal-platform ; liminal-charts ;
liminal-integrator"). LIMINAL_INTEGRATOR_LOGIN "none" or "off": none. Tests keep every login off and apart.

## 1.8.0 (2026-11-08)

The databases themselves on the integrator's page (the user, 2026-11-07: "the integrator will have stats for the
databases themselves, the platform only cares about hardware"): `databases.py`, answered by the integrator's frame
(`IntegratorApp.api`: `GET /api/databases`, the list; `GET /api/databases/detail?id=`, one database), shown by the
charts app's Databases view on the integrator's page (list | the one picked | its specifics, before the rail; the
charts server passes its frame the routes it does not answer).

- Every SQLite and DuckDB file in the data folder (liminal.db, feeds/, datasets/, gov/, the login's, the backups,
  an integrator of its own), its size on disk with its -wal and -shm, its growth an hour, when it was last written
  (the file or its -wal), and each table's rows. A feed's closed months in history/<feed>/ are one entry, their rows
  from the manifest in the feed's SQLite file (counted when each month was copied), so no month file is opened;
  a copy going on and a superseded file are said so.
- A count never scans a large table: counted outright only in a file under 64 MB, or a table its B-tree puts under
  200,000 rows, within 2 s a database; else SQLite's own statistics (sqlite_stat1) when analysed, or an estimate
  from 48 random root-to-leaf paths read straight from the file (Knuth's estimator: within 0.4% of the exact count
  on real files; 139 ms for the 979 GB massive.db's 8.6 billion rows). Any other DuckDB file: its own table
  statistics (`duckdb_tables().estimated_size`), opened read-only.
- Liminal's MongoDB only while it already runs (its port checked, then a ping; never started, never attached to
  its keeper): its databases with dbStats, each collection's count and sizes from `$collStats` (the `collStats`
  command on a server without it), its version and uptime; not running, its folder's size on disk.
- Nothing runs for nobody: no thread of its own; the folder listed (stat calls) at most every 5 s while the page
  asks; a database opened read-only (SQLite `mode=ro` and query-only, DuckDB `read_only`) for the moment its
  figures are read, one at a time, closed at once, its figures kept a minute; a MongoDB client for one read, closed
  after. Growth comes from the sizes the page's own asks sample (at most a minute apart, a little over an hour
  kept): over the last hour, or the span since the page last looked.
- Tests on stand-ins only (conftest's `no_real_databases`: the real openers refuse, MongoDB's port answers
  nothing); the service hands its frame the database (`IntegratorApp(db_path=)`).

## 1.7.0 (2026-11-06)

The integrator as an app of the frame (liminal-libs 1.10.0's `apps.App`; the user: "the app itself
(either chart or integrator) has plugin ABC as well"; "the plugin ABC will enumerate attached plugins and
their API"): `app.IntegratorApp` (integrator, the fetcher's scroll icon, port 8785) holds the stock-data
plugins and the integrator's login, the one authorization interface they read their keys through. The
fetcher's process attaches them at the host's start (`Fetcher.app`, `Fetcher.login`); the page's process
holds one too (`serve_integrator(frame=...)`), so the integrator's page answers `GET /api/interface` with
the plugins attached and their API; the command line reads the settings through the login
(`load_settings(login=)`). The login is the user environment (`EnvironmentLogin`) until a daemon can hold a
login session of its own, so no key changes hands differently yet. The library at 1.11.0 or later.

## 1.6.1 (2026-11-04)

On liminal-libs 1.5.0's classes (Phase 5 of the object-oriented rewrite): the fetcher's workers for the
plugins that fetch on their own are `runner.Runner(store_factory, settings, log).run()` (`run_all`
before), the assessment's delivery scheme `sourcing.Scheme.standing(store, profiles, now)`; the library
at 1.5.0 or later.

## 1.6.0 (2026-11-03)

Two listeners on the machine (the user: "for the webserver / ports, i just integrator, and charts"): the
integrator's process serves its page and the data API itself at LIMINAL_FETCHER_PORT (`lib.page()`: the
charts app's `serve_integrator`, reading the data here) and holds the fetcher host over the pipe through
`service.FetcherLink` (attached at a page's first request, started if none answers, let go once none has
been in touch for LIMINAL_QUIET_SECONDS; the status, a wake and a pass over the pipe). The fetcher host
has no HTTP of its own any more (`fetcher.run_host`: the host and the work alone; its status names the
integrator's page). `serve --until-quiet` ends the server once no page has been in touch for a while:
what the chart app's front starts for itself when nothing answers at the integrator's port. `lib.front()`
is gone (the charts front no longer attaches to the fetcher: it proxies to the integrator).

## 1.5.0 (2026-11-03)

On liminal-libs 1.4.0 and liminal-charts (the library and the charts app renamed: the naming by system, the
user, 2026-11-03: apps `liminal-<app>`, the library `liminal-libs`, plugins `plugin-<app>-<name>`); every
import of `liminal_lib` is `liminal_libs`, the page served is `liminal_charts`'s. The integrator's own name
stays (`liminal-integrator`, `liminal_integrator`, the task `LiminalIntegrator`).

## 1.4.0 (2026-11-03)

The plugins an integrator loads, and integrators of their own (the user, 2026-11-03: "the default case
is to load all plugins, however the integrator can be loaded with select plugins or none"; "multiple
integrators can address databases"). `--plugins twse,tiingo` or `--plugins none` on `serve`, `host`,
`service install` and `service run` (liminal-libs 1.3.1's selection, LIMINAL_PLUGINS_LOADED, inherited by
every process the integrator starts; every plugin found without it); the fetcher's status and log say
which plugins were loaded, which left out and which names nobody answered to (`fetcher status`, the
Fetcher view). `--name NAME` installs or serves an integrator of its own: on its own database
(`store/data/NAME/liminal.db` unless `--db`), its own page port (`--port`, on the service too) and
plugins, as the task `LiminalIntegrator-NAME` (the unit `liminal-integrator-NAME`), its name
(LIMINAL_INTEGRATOR_NAME) in its status; `service status|remove --name NAME` ask after it. The host
`fetcher` stays one per database, the machine's ledgers shared by key. `cli.apply_instance` applies
the three to the process before its settings load (the app's `liminal-charts fetcher|service ...` does the
same); `service.Service(settings, log, daemon, name, port, plugins, db_path)`, `task_name`, `unit_name`,
`command(daemon, name, db_path, port, plugins)`.

## 1.3.0 (2026-11-03)

On liminal-libs 1.3.0 (the class contract, plugin API 2.0: a plugin's capability scan asked for with
`has_scan`). The fetcher's assessment is a class, `fetcher.Assessor(store, settings, now)`: the feed
profiles read once a tick for every request taken and for the standing pass's `next_due`; `assess()`
stays, one assessment on its own. The service is `service.Service(settings, log, daemon)` with
`LogonTask` (Windows) and `UserUnit` (Linux) as its installers; `install`, `remove`, `status` and `run`
stay as the command line's functions. CI tests against the library's and the app's `release/0.2.0`.

## 1.2.3 (2026-11-03)

A listing abroad's plan is one job per feed and resolution, from the feed's earliest era on: the delivery scheme's
eras are the US market's cuts between feeds that do not carry the listing (600519.SS on Tiingo showed three day eras
cut at Massive's and Alpaca's starts).

## 1.2.2 (2026-11-03)

`liminal-integrator request` puts a symbol on the stack under its stored name (`twse:2330` as `2330.TW`, `eur/usd` as
`EURUSD`), as the app's page does, so the stack shows one request however a symbol is typed.

## 1.2.1 (2026-11-03)

An offline copy of the fetcher still assesses a request before failing it, so its page shows which feeds would be
asked (or why none would) without a request being sent: going through the UI plugin by plugin on the offline
copy (the user, 2026-11-03), a request showed only "nothing fetched: offline".

## 1.2.0 (2026-11-02)

A symbol is assessed under its stored ticker however it is typed (`SPCX::NASDAQ`, `EUR/USD`, `TSE:7203`: the
library's `resolve` first; before, the typed text was looked up and a request for `SPCX::NASDAQ` failed). Stocks
listed outside the US (liminal-libs 1.2.0, plugin API 1.12): `7203.T`, `2330.TW`, `600519.SS` go to the feeds
whose plugins carry their exchange, and a listing no feed here carries says so ("no feed set up here carries
XTKS listings"); the standing pass's next due moment counts each feed's listings abroad by their exchanges' days
(`next_due(..., exchanges=store.watch_exchanges())`). Requires liminal-libs 1.2.0.

## 1.1.2 (2026-11-02)

The app is liminal-charts (package `liminal_charts`): the page and the front are imported from there, the extras pass
runs `python -m liminal_charts sync --extras-only` (the library's `host.APP_MODULE`), and the distribution depends on
`liminal-charts`; CI installs it from its renamed repository.

## 1.1.1 (2026-11-02)

On Windows the logon task is registered through the Task Scheduler cmdlets (Register-ScheduledTask, a trigger at
your own logon): `schtasks /Create /SC ONLOGON` answers "Access is denied" without elevation. `service install` says
so when the Task Scheduler refuses.

## 1.1.0 (2026-11-02)

Its page from the browser, like the app's (the user: "i need a way to run it from the browser like the other
liminals"): `liminal-integrator serve` keeps the fetcher's page at its port (8785) through the app's front in
fetcher mode, the fetcher started when a page comes and let go once none has been in touch for a while (its own
page takes a free port, learnt from it), and `service install` keeps that page there from your logon (the task
LiminalIntegrator on Windows, the unit liminal-integrator on Linux). A daemon when you want one (the user: "the
integrator needs to be able to run autonomously in a 'daemon' mode"): `--daemon` on `serve` or `service install`
holds the fetcher for good, started again if it ends, so it collects what it can on its own. `host` runs one
fetcher in the foreground with nothing holding it, and `--port` picks the page's port.

## 1.0.1 (2026-11-02)

A retired symbol (no longer listed) is assessed and held on the feeds that still have its history, so a source
that has it completes it (the user: "if however, the retired stock data is still available on any of the
sources, complete the retired symbol"); nothing of its current session is asked for. The databases live beside
this program in the workspace's `store/data/`.

## 1.0.0 (2026-11-01)

The fetcher as a program of its own: the resident host `fetcher`, a stack of requests in front of its standing
work, the work for each symbol assessed over the plugins set up here, the feeds' runs held until each has served
the symbol, a standing pass once new data can exist, its status for every page, the app's page and data API
served in its process, and the service (`service install`: a task at logon on Windows, a systemd user unit on
Linux) by the user's decision.
