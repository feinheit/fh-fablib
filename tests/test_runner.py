import io
import os
import signal
import subprocess
import sys
import textwrap

import pytest

from fh_fablib.runner import CommandFailed, Connection, Context


def test_hidden_output():
    result = Context().run("echo out; echo err >&2", hide=True)
    assert (result.stdout, result.stderr, result.exited) == ("out\n", "err\n", 0)
    assert result.ok
    assert result


def test_hidden_pty_merges_stderr():
    result = Context().run("echo out; echo err >&2", hide=True, pty=True)
    assert (result.stdout, result.stderr) == ("out\nerr\n", "")


def test_visible_output_is_not_captured(capfd):
    result = Context().run("echo out")
    assert capfd.readouterr().out == "out\n"
    with pytest.raises(RuntimeError, match="hide=True"):
        result.stdout  # noqa: B018


def test_failure():
    with pytest.raises(CommandFailed, match="status 3(.|\n)*oops") as exc_info:
        Context().run("echo oops >&2; exit 3", hide=True)
    assert exc_info.value.result.exited == 3

    result = Context().run("exit 3", warn=True)
    assert result.failed
    assert result.exited == 3


def test_bash():
    result = Context().run("[[ abc == a* ]] && cat <(echo yes)", hide=True)
    assert result.stdout == "yes\n"


def test_quoting():
    inner = r"""bash -c "echo \"COPY (SELECT 'a') TO stdout\"" | cat"""
    assert Context().run(inner, hide=True).stdout == "COPY (SELECT 'a') TO stdout\n"


def test_env(monkeypatch):
    monkeypatch.setenv("FL_TEST", "outer")
    command = "echo $FL_TEST $OTHER"
    run = Context().run
    assert run(command, hide=True).stdout == "outer\n"
    assert run(command, hide=True, env={"OTHER": "x"}).stdout == "outer x\n"
    env = {"OTHER": "x"}
    assert run(command, hide=True, env=env, replace_env=True).stdout == "x\n"


def test_cd(tmp_path):
    path = tmp_path / "it's a dir"
    (path / "sub").mkdir(parents=True)
    ctx = Context()
    with ctx.cd(path):
        assert ctx.run("pwd -P", hide=True).stdout.strip() == str(path.resolve())
        with ctx.cd("sub"):
            assert ctx.run("pwd", hide=True).stdout.strip().endswith("a dir/sub")
        with ctx.cd("~"):
            assert ctx.run("pwd", hide=True).stdout.strip() == os.path.expanduser("~")
    assert ctx.cwd == ""


def test_connection(ssh):
    (ssh.home / "site").mkdir()
    with Connection("www-data@example.com") as conn:
        assert conn.host == "example.com"
        with conn.cd("site"):
            assert conn.run("pwd", hide=True).stdout.strip().endswith("home/site")
        env = {"PATH": "/usr/bin:/bin:~/.local/bin", "PGPASSWORD": "a$b 'c'"}
        result = conn.run('echo "$PATH $PGPASSWORD"', hide=True, env=env)
        assert result.stdout == f"/usr/bin:/bin:{ssh.home}/.local/bin a$b 'c'\n"
        assert conn.run("exit 4", warn=True).exited == 4
        with pytest.raises(CommandFailed):
            conn.run("exit 4")
        directory = conn._directory.name
    assert not os.path.exists(directory)

    log = ssh.log.read_text().splitlines()
    assert sum("-M" in line for line in log) == 1
    assert "-O exit" in log[-1]
    assert all(line.startswith("-a ") for line in log[:-1])


def test_lost_connection_ignores_warn(ssh):
    with Connection("example.com") as conn, pytest.raises(CommandFailed):
        conn.run("exit 255", warn=True)


def test_forward_agent(ssh):
    with Connection("example.com", forward_agent=True) as conn:
        conn.run("true")
    assert all(line.startswith("-A ") for line in ssh.log.read_text().splitlines()[:-1])


def test_transfer(ssh, tmp_path):
    with Connection("example.com") as conn:
        conn.put(io.StringIO("Zürich\n"), "it's.txt")
        assert (ssh.home / "it's.txt").read_text() == "Zürich\n"

        f = io.BytesIO()
        conn.get("it's.txt", f)
        assert f.getvalue().decode() == "Zürich\n"

        local = tmp_path / "script"
        conn.get("it's.txt", local)
        local.chmod(0o750)
        conn.put(local, "script")
        assert (ssh.home / "script").stat().st_mode & 0o777 == 0o750

        with pytest.raises(FileNotFoundError):
            conn.get("missing", io.BytesIO())
        with pytest.raises(OSError, match="missing"):
            conn.put(io.BytesIO(b""), "missing/file")


def _interrupt(tmp_path, command):
    script = tmp_path / "script.py"
    script.write_text(
        textwrap.dedent(
            f"""\
            from fh_fablib.runner import Context
            try:
                print("result", Context().run({command!r}, warn=True).exited)
            except KeyboardInterrupt:
                print("interrupted")
            """
        )
    )
    process = subprocess.Popen(
        [sys.executable, script],
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    assert process.stdout.readline() == "ready\n"
    os.killpg(process.pid, signal.SIGINT)
    return process.communicate(timeout=20)[0]


def test_ctrl_c_waits_for_cleanup(tmp_path):
    command = "trap 'sleep 0.6; kill $!; echo cleaned; exit 130' INT; sleep 9 & echo ready; wait"
    assert _interrupt(tmp_path, command) == "cleaned\ninterrupted\n"


def test_ctrl_c_handled_by_the_command(tmp_path):
    command = "trap 'echo cancelled' INT; echo ready; sleep 0.3; exit 0"
    assert _interrupt(tmp_path, command) == "cancelled\nresult 0\n"
