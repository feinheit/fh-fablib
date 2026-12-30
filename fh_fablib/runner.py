"""Run commands locally with bash and remotely with the system's ssh"""

import os
import posixpath
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from contextlib import contextmanager


SSH_FAILED = 255


class Result:
    """The result of a command

    The output is only available if it has been hidden. Commands otherwise
    write directly to the terminal, and asking for the output is an error
    instead of an empty string.
    """

    def __init__(self, command, exited, stdout=None, stderr=None):
        self.command = command
        self.exited = exited
        self._stdout = stdout
        self._stderr = stderr

    def _output(self, name):
        output = getattr(self, f"_{name}")
        if output is None:
            raise RuntimeError(
                f"The {name} of {self.command!r} hasn't been captured, use hide=True"
            )
        return output

    @property
    def stdout(self):
        return self._output("stdout")

    @property
    def stderr(self):
        return self._output("stderr")

    @property
    def return_code(self):
        return self.exited

    @property
    def ok(self):
        return self.exited == 0

    @property
    def failed(self):
        return not self.ok

    def __bool__(self):
        return self.ok

    def __repr__(self):
        return f"<Result exited={self.exited} command={self.command!r}>"


class CommandFailed(Exception):  # noqa: N818
    """A command exited with a non-zero status and ``warn`` wasn't set"""

    def __init__(self, result):
        super().__init__(result)
        self.result = result

    def __str__(self):
        output = "".join(
            f"\n{text.rstrip()}"
            for text in (self.result._stdout, self.result._stderr)
            if text and text.strip()
        )
        return (
            f"Command exited with status {self.result.exited}:"
            f" {self.result.command}{output}"
        )


def _wait(process):
    """Wait for the process, return its output

    Ctrl-C reaches the process too, since it is in the same process group.
    Let it decide what to do: psql only cancels the query, and the script of
    ``_concurrently`` needs a few seconds to stop its jobs (``subprocess.run``
    would kill it after a quarter of a second).
    """
    interrupted = False
    while True:
        try:
            output = process.communicate()
        except KeyboardInterrupt:
            interrupted = True
        except BaseException:
            process.terminate()
            process.wait()
            raise
        else:
            break
    if interrupted and process.returncode in {-signal.SIGINT, 128 + signal.SIGINT}:
        raise KeyboardInterrupt
    return output


def execute(  # noqa: PLR0913
    args, *, command, hide=False, warn=False, merge=False, env=None
):
    """Run args, a list; command is what's shown in error messages"""
    # Our own output must appear before the command's
    sys.stdout.flush()
    sys.stderr.flush()
    kw = {}
    if hide:
        kw = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT if merge else subprocess.PIPE,
            "encoding": "utf-8",
            "errors": "replace",
        }
    process = subprocess.Popen(args, env=env, **kw)
    stdout, stderr = _wait(process)
    if hide and merge:
        stderr = ""
    result = Result(command, process.returncode, stdout, stderr)
    if result.failed and not warn:
        raise CommandFailed(result)
    return result


def _quote_path(path):
    """Quote a path for the shell, but let it expand a leading ~ or ~user"""
    home, rest = re.fullmatch(r"(~[\w.-]*(?=/|$))?(.*)", path, re.DOTALL).groups()
    return (home or "") + (shlex.quote(rest) if rest else "")


class _Directories:
    def __init__(self):
        self._cwds = []

    @property
    def cwd(self):
        """The current directory, an empty string if it hasn't been changed"""
        cwd = ""
        for path in self._cwds:
            cwd = path if path.startswith("~") else posixpath.join(cwd, path)
        return cwd

    @contextmanager
    def cd(self, path):
        self._cwds.append(str(path))
        try:
            yield
        finally:
            self._cwds.pop()


def in_directory(cwd, command):
    return f"cd {_quote_path(cwd)} && {command}" if cwd else command


def run_bash(command, *, cwd="", pty=False, env=None, replace_env=False, **kw):
    """Run a command locally

    The command uses our own terminal, so there is nothing to do for ``pty``
    except when hiding the output: stderr is a part of stdout, as in a
    terminal.
    """
    if env is not None and not replace_env:
        env = os.environ | env
    return execute(
        ["/bin/bash", "-c", in_directory(cwd, command)],
        command=command,
        merge=pty,
        env=env,
        **kw,
    )


class Context(_Directories):
    """The first argument of tasks"""

    def run(self, command, **kw):
        return run_bash(command, cwd=self.cwd, **kw)


class Connection(_Directories):
    """Run commands on a server using the system's ssh

    All commands share one connection, which is opened when it is first used.

    The agent isn't forwarded by default, not even if ``~/.ssh/config`` says
    so: Anyone with root access on the server (or any code running there as
    our user, e.g. package install scripts) can use a forwarded agent to log in
    elsewhere or to sign commits. Use ``_git_connection()`` for the Git
    commands which need it instead.
    """

    def __init__(self, host, *, forward_agent=False, gateway=None):
        super().__init__()
        self.destination = host
        self.host = host.rpartition("@")[2]
        self._options = ["-A" if forward_agent else "-a"]
        if gateway:
            self._options.append(f"-oProxyCommand={gateway}")
        self._directory = None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    @property
    def _socket(self):
        return f"{self._directory.name}/s"

    def open(self):
        if self._directory and os.path.exists(self._socket):
            return
        if not self._directory:
            # Not shared with other connections, since they may differ in
            # whether they forward the agent. macOS' $TMPDIR is long, and
            # paths of sockets are limited to about 100 characters.
            self._directory = tempfile.TemporaryDirectory(
                prefix="fl.", dir="/tmp", ignore_cleanup_errors=True
            )
        # ControlPersist: Don't stay around forever if we're killed
        execute(
            [
                "ssh",
                *self._options,
                *("-M", "-N", "-f", "-S", self._socket),
                "-oControlPersist=60",
                "-oClearAllForwardings=yes",
                *("--", self.destination),
            ],
            command=f"ssh {self.destination}",
        )

    def close(self):
        if not self._directory:
            return
        if os.path.exists(self._socket):
            subprocess.run(
                ["ssh", "-S", self._socket, "-O", "exit", "--", self.destination],
                check=False,
                capture_output=True,
            )
        self._directory.cleanup()
        self._directory = None

    def _args(self, command, *, pty=False):
        return [
            "ssh",
            *self._options,
            "-tt" if pty else "-T",
            *("-S", self._socket, "-oControlMaster=no"),
            *("--", self.destination, command),
        ]

    def run(self, command, *, pty=False, env=None, replace_env=True, **kw):
        """Run a command on the server

        The server decides about the environment, ``env`` is always added to it.
        """
        self.open()
        remote = in_directory(self.cwd, command)
        if env:
            # PATH isn't quoted because it contains a ~
            variables = " ".join(
                f"{key}={value if key == 'PATH' else shlex.quote(value)}"
                for key, value in sorted(env.items())
            )
            remote = f"export {variables} && {remote}"
        warn = kw.pop("warn", False)
        result = execute(
            self._args(remote, pty=pty), command=command, merge=pty, warn=True, **kw
        )
        # A lost connection says nothing about the command, so warn=True isn't
        # enough to carry on
        if result.exited == SSH_FAILED or (result.failed and not warn):
            raise CommandFailed(result)
        return result

    def get(self, remote, local):
        """Download a file into a path or a binary file-like object

        Relative paths start at the home directory, ``cd()`` doesn't matter.
        """
        self.open()
        path = _quote_path(remote)
        missing = 44
        result = subprocess.run(
            self._args(f"if [ ! -e {path} ]; then exit {missing}; fi; cat {path}"),
            check=False,
            capture_output=True,
            stdin=subprocess.DEVNULL,
        )
        if result.returncode == missing:
            raise FileNotFoundError(f"{remote} does not exist")
        self._check_transfer(result)
        if hasattr(local, "write"):
            local.write(result.stdout)
        else:
            with open(local, "wb") as f:
                f.write(result.stdout)

    def put(self, local, remote):
        """Upload a path or a file-like object to a path including the filename

        Relative paths start at the home directory, ``cd()`` doesn't matter.
        """
        self.open()
        path = _quote_path(remote)
        command = f"cat > {path}"
        if hasattr(local, "read"):
            local.seek(0)
            content = local.read()
            if isinstance(content, str):
                content = content.encode("utf-8")
        else:
            with open(local, "rb") as f:
                content = f.read()
                mode = os.fstat(f.fileno()).st_mode & 0o777
            command = f"{command} && chmod {mode:o} {path}"
        self._check_transfer(
            subprocess.run(
                self._args(command), check=False, capture_output=True, input=content
            )
        )

    def _check_transfer(self, result):
        if result.returncode:
            error = result.stderr.decode("utf-8", "replace").strip()
            raise OSError(error or f"ssh exited with status {result.returncode}")
