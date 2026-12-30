import os
import stat

import pytest


@pytest.fixture
def ssh(tmp_path, monkeypatch):
    """Replace ssh with a script which runs the commands locally in a home directory"""
    home = tmp_path / "home"
    home.mkdir()
    bin = tmp_path / "bin"
    bin.mkdir()
    script = bin / "ssh"
    script.write_text(
        f"""\
#!/bin/bash
echo "$@" >> {tmp_path}/ssh.log
master=
while [ "$1" != "--" ]; do
    case "$1" in
        -M) master=1 ;;
        -S) socket="$2"; shift ;;
        -O) exit 0 ;;
    esac
    shift
done
if [ -n "$master" ]; then touch "$socket"; exit 0; fi
cd {home} && HOME={home} exec bash -c "$3"
"""
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin}:{os.environ['PATH']}")
    ssh.home = home
    ssh.log = tmp_path / "ssh.log"
    return ssh
