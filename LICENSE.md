# Licence requirements: liminal-integrator

## This repository's code

Everything in this repository is Liminal's own code, released under the **BSD Zero Clause License (0BSD)**. The full
text is in [LICENSE](LICENSE). You may use, copy, modify and distribute it for any purpose, with or without a fee, and
nothing is asked of you in return: no notice to keep, no credit to give, no conditions. It comes with no warranty.

The copyright holder (the Liminal authors, pcxmac-dev) may release *future* versions under a stricter licence if that is
ever needed. Every version already released stays 0BSD: a copy you have under 0BSD stays yours under 0BSD.
Contributions from outside are accepted only under 0BSD terms that keep that freedom: by offering one, you license it
under 0BSD, so it can go on with the code whatever licence a later version takes.

## Third-party parts in this repository

None. Every file here is Liminal's own.

## Dependencies (installed, not included)

None of these is in this repository: pip installs them.

- **liminal-libs** (>=1.91.0) and **liminal-charts**: Liminal's own (pcxmac-dev/liminal-libs and
  pcxmac-dev/liminal-charts), 0BSD under the same decision (D21). They bring pandas, numpy, requests, plotly, tzdata,
  exchange_calendars, duckdb and pymongo, and a few third-party files (maps, a chart library, star data, GSHHG's
  coastlines), all listed in their own LICENSE.md files. Among them is **certifi** (through requests), whose CA bundle
  is **MPL-2.0**, a file-level copyleft: unchanged it only needs its notice kept; a changed copy of its files would have
  to be offered under MPL-2.0.
- Tests only (`dev` extra): **pytest** (MIT).

All of these are notice-only apart from certifi as said: installing and using them asks nothing of you, and whoever
redistributes them (a frozen executable, an installer, an image) keeps their licence and notice files with them.

CI only: `.github/workflows/ci.yml` runs GitHub's `actions/checkout` and `actions/setup-python` on GitHub's runners.

## Software and services it drives

Separate programs and services the user installs and whose terms the user accepts. Liminal does not ship, bundle or
re-publish any of them, so their licences put no duty on Liminal or on anyone who copies this repository.

- **MongoDB Community Server** (the Databases section, `databases.py`, through liminal-libs): **SSPL-1.0**. No duty for
  local use; duties start only if MongoDB is redistributed or offered to others as a service.
- **DuckDB** (MIT) and **SQLite** (public domain, through Python's `sqlite3`): libraries in the process, as above.
- **The Windows Task Scheduler** through Windows PowerShell's ScheduledTasks module (`service.py`): part of Windows.
- **systemd** (`systemctl`, a user unit, on Linux): LGPL-2.1-or-later.
- **Git** (GPL-2.0-only), run as a command for the Codebase view.
- **The plug-ins** it runs (plugin-integrator-*): Liminal's own, 0BSD, each with a LICENSE.md naming the services it
  calls.

## Data terms

The integrator is the fetcher: it runs the plug-ins and keeps what they fetch in its data folder on the user's
machine (bars, ticks, data sets, GeoIP and infrastructure files). It adds no terms of its own and re-publishes nothing.
Each provider's terms stay with its data: what is allowed (personal or commercial use, redistribution, attribution) is
in the plug-in's LICENSE.md, and for the data sets liminal-libs reads (GeoIP, infrastructure, DataHub) in
liminal-libs' and liminal-charts' LICENSE.md. Several providers allow personal use only; a copy of the data folder
must not be shared or published unless every provider in it allows that.

Liminal's master licence summary: https://github.com/pcxmac-dev/liminal/blob/main/LICENSES.md
