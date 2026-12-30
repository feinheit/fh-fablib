import subprocess
import sys

import click
import pytest

from fh_fablib import cli
from fh_fablib.cli import Collection, parse, task


@task
def update(ctx):
    """Update everything"""


@task
def reset_pw(ctx):
    pass


@task(
    auto_shortflags=False, iterable=["also"], optional=["pr"], help={"force-push": "F"}
)
def deploy(ctx, app, path, also=[], pr=False, force_push=False):  # noqa: B006
    return app, path


@task(positional=["app", "cmd"], help={"cmd": "The command"})
def run(ctx, app, *, cmd="", timeout=60, limit=None, keep=True):
    pass


@task(name="production", aliases=["p"])
def production(ctx):
    pass


ns = Collection(
    update, reset_pw, deploy, run, production, Collection("nine", deploy, reset_pw)
)


def calls(*args):
    return [(task.name, kwargs) for task, kwargs in parse(ns, args)]


RUN = {"app": "a", "cmd": "", "timeout": 60, "limit": None, "keep": True}
DEPLOY = {"app": "a", "path": "b", "also": [], "pr": False, "force_push": False}


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ("update reset-pw", [("update", {}), ("reset-pw", {})]),
        ("p deploy a b", [("production", {}), ("deploy", DEPLOY)]),
        ("nine.reset-pw update", [("reset-pw", {}), ("update", {})]),
        ("deploy a b --also x --also=y", [("deploy", DEPLOY | {"also": ["x", "y"]})]),
        ("deploy --pr a b", [("deploy", DEPLOY | {"pr": True})]),
        (
            "deploy a b --pr=t update",
            [("deploy", DEPLOY | {"pr": "t"}), ("update", {})],
        ),
        ("deploy a --force-push b", [("deploy", DEPLOY | {"force_push": True})]),
        ("run a", [("run", RUN)]),
        ("run a ls", [("run", RUN | {"cmd": "ls"})]),
        ("run a update", [("run", RUN | {"cmd": "update"})]),
        ("run a ls update", [("run", RUN | {"cmd": "ls"}), ("update", {})]),
        ("run a -- --help", [("run", RUN | {"cmd": "--help"})]),
        ("run a --timeout 5 --limit 3", [("run", RUN | {"timeout": 5, "limit": "3"})]),
        ("run a --no-keep", [("run", RUN | {"keep": False})]),
    ],
)
def test_parse(args, expected):
    assert calls(*args.split()) == expected


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ("update resetpw", "No such task 'resetpw'. Did you mean reset-pw"),
        ("update deploy a", "Missing argument 'PATH'"),
        ("update --what", "No such option"),
        ("deploy a b -f", "No such option"),
        ("run a --timeout x", "not a valid integer"),
        ("run a --timeout", "requires an argument"),
    ],
)
def test_errors(args, message):
    with pytest.raises(click.UsageError) as exc_info:
        calls(*args.split())
    assert message in exc_info.value.format_message()


def test_tasks_are_functions():
    assert deploy(None, "a", path="b") == ("a", "b")


def test_unknown_parameters():
    for kw in ({"help": {"b": "x"}}, {"positional": ["b"]}, {"typo": 1}):
        with pytest.raises(TypeError):
            task(**kw)(lambda ctx, a: None)


def test_default_task():
    sub = Collection("nine", update, reset_pw)
    sub.default = "reset_pw"
    assert Collection(sub).find("nine") == ("nine.reset-pw", reset_pw)


def test_later_tasks_win():
    @task
    def update(ctx):
        pass

    collection = Collection(ns.tasks["update"], update)
    collection.add_task(reset_pw)
    assert collection.tasks == {"update": update, "reset-pw": reset_pw}


FABFILE = """\
import fh_fablib as fl

fl.config.update(host="example.com")

@fl.task
def show(ctx, fail=0):
    '''Show the domain'''
    fl.run_local(ctx, f"echo {fl.config.domain}; pwd; exit {fail}")

@fl.task
def terminate(ctx):
    fl.terminate("Stop")

ns = fl.Collection(
    *fl.GENERAL, *fl.NINE, *fl.REBUILD, show, terminate,
    fl.environment("production", {"domain": "example.com"}, aliases=["p"]),
)
"""


@pytest.fixture
def fl(tmp_path):
    (tmp_path / "fabfile.py").write_text(FABFILE)
    (tmp_path / "sub").mkdir()

    def fl(*args, cwd="sub"):
        return subprocess.run(
            [sys.executable, "-c", "from fh_fablib.cli import main; main()", *args],
            cwd=tmp_path / cwd,
            capture_output=True,
            text=True,
            check=False,
        )

    fl.path = tmp_path
    return fl


def test_run(fl):
    result = fl("p", "show")
    assert result.returncode == 0, result.stderr
    assert f"\nexample.com\n{fl.path.resolve()}\n" in result.stdout

    result = fl("p", "show", "--fail=3", "show")
    assert result.returncode == 3
    assert "status 3" in result.stderr
    assert result.stdout.count("\nexample.com\n") == 1

    result = fl("show")
    assert result.returncode == 1
    assert "'domain' not set" in result.stderr

    result = fl("p", "terminate", "show")
    assert result.returncode == 1
    assert "Stop" in result.stderr

    result = fl("p", "show", "shwo")
    assert result.returncode == 2
    assert result.stdout == ""


def test_list_and_help(fl):
    for args in ([], ["--list"]):
        assert "production (p)" in fl(*args).stdout
    result = fl("deploy", "--help")
    assert result.returncode == 0
    assert "Usage: fl deploy [OPTIONS]" in result.stdout
    assert "--fast" in result.stdout
    assert fl("--version").stdout.startswith("fh-fablib 1.")


def test_no_fabfile(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        cli.main(["update"])
    assert "Couldn't find a fabfile.py" in capsys.readouterr().err
