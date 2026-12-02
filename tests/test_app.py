"""The integrator as an app of the frame (app.py): its plugins attached with its login, the fetcher's and
the command line's hold on it."""
from __future__ import annotations

import os
from dataclasses import replace

from liminal_libs.apps import App, EnvironmentLogin
from liminal_libs.sources.registry import assistants, auditors, databases, providers, publishers

from liminal_integrator import cli, fetcher, lib
from liminal_integrator.app import IntegratorApp


def test_the_integrator_holds_its_plugins_through_the_frame(tmp_path, monkeypatch, capsys):
    app = IntegratorApp(log=lambda m: None)
    assert isinstance(app, App) and isinstance(app.login, EnvironmentLogin) and (app.NAME, app.ICON, app.PORT) == ("integrator", "scroll", 8785)
    # the database and auditor plugins count when installed (the test held whichever are there, 1.13.3)
    free = {n for n, p in [*providers().items(), *publishers().items(), *databases().items(), *auditors().items()]
            if p.app is None or p.app is app}
    names = app.attach_plugins()
    assert set(names) == free and not (set(names) & set(assistants()))  # the stock-data plugins, never the platform's
    assert all(app.plugin(n).login is app.login and app.plugin(n).app is app for n in names)
    assert app.interface()["plugins"] == sorted(names) and set(app.plugins()) == set(names)
    for n in names:
        app.detach(n)
    assert app.plugins() == {}
    settings = replace(lib.config.load_settings(env={"MASSIVE_API_KEY": "k"}, env_file=None), db_path=tmp_path / "liminal.db")
    f = fetcher.Fetcher(settings, lambda m: None)
    assert isinstance(f.app, IntegratorApp) and f.login is f.app.login and f.app.plugins() == {}  # run_host attaches
    # the command line reads the settings through the login
    seen: list[dict] = []
    monkeypatch.setattr(lib.config, "load_settings", lambda *a, **kw: seen.append(kw) or settings)
    assert cli.main(["status"]) == 0 and isinstance(seen[0]["login"], EnvironmentLogin)
    capsys.readouterr()


def test_an_integrator_given_no_login_keeps_a_setting_a_test_saves_in_the_process(monkeypatch):
    """1.16.3 (Monday list item 12): an integrator given no login holds the user's environment, whose save keeps a
    setting on Windows in this user's Environment key in the registry; in a test it stays in this process's
    environment, which the test's end undoes (conftest's _nothing_kept_in_this_users_environment). The registry's way
    in is stood in here by one that notes each key opened and refuses it, so nothing is written either way: without
    the guard the save is refused and this test fails."""
    app = IntegratorApp(log=lambda m: None)  # no login given: the user's environment
    assert isinstance(app.login, EnvironmentLogin)
    opened: list[str] = []
    if os.name == "nt":
        import winreg

        def refuse(key, sub_key, *args, **kwargs):
            opened.append(str(sub_key))
            raise OSError("the test opened this user's registry for real")
        monkeypatch.setattr(winreg, "OpenKey", refuse)
    app.login.save("LIMINAL_TEST_KEPT_NOWHERE", "x")
    assert os.environ.get("LIMINAL_TEST_KEPT_NOWHERE") == "x"
    app.login.save("LIMINAL_TEST_KEPT_NOWHERE", None)
    assert "LIMINAL_TEST_KEPT_NOWHERE" not in os.environ and opened == []
