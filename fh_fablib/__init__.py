import inspect
import io
import os
import random
import re
import shlex
import shutil
import sys

# https://github.com/BradleyKirton/invoke/commit/dedac9a9807b973e4fa615c413f8bb59a869ebdf
# bytes_to_read() uses struct format "h" (2 bytes) but FIONREAD can return 4-byte
# values on some platforms; gate on the presence of "h" in bytecode constants so
# the patch silently becomes a no-op once upstream ships the fix.
import sys as _sys
import tempfile
import uuid
import warnings
from pathlib import Path

import speckenv
from fabric import Connection, task
from invoke import Collection  # noqa: F401
from speckenv_django import django_database_url


if _sys.platform != "win32":
    import fcntl as _fcntl
    import struct as _struct
    import termios as _termios

    import invoke.terminals as _invoke_terminals

    if "h" in _invoke_terminals.bytes_to_read.__code__.co_consts:
        from invoke.util import has_fileno as _has_fileno, isatty as _isatty

        _fionread_buf = b" " * _struct.calcsize("i")

        def _bytes_to_read_fixed(input_):
            if (
                not _invoke_terminals.WINDOWS
                and _isatty(input_)
                and _has_fileno(input_)
            ):
                return int(
                    _struct.unpack(
                        "i",
                        _fcntl.ioctl(input_, _termios.FIONREAD, _fionread_buf),
                    )[0]
                )
            return 1

        _invoke_terminals.bytes_to_read = _bytes_to_read_fixed

        import invoke.runners as _invoke_runners

        _invoke_runners.bytes_to_read = _bytes_to_read_fixed
    else:
        warnings.warn(
            "invoke.terminals.bytes_to_read monkey patch in fh_fablib is no longer"
            " needed — please remove it.",
            stacklevel=2,
        )

from fh_fablib.extract_js_gettext_strings import generate_strings


__version__ = "1.0.20261210"


# I don't care, in this context.
warnings.simplefilter("ignore", category=ResourceWarning)


def ansi(code):
    return lambda s: f"\033[{code}m{s}\033[0m"


# underline = ansi("4")
red = ansi("31")
green = ansi("32")
yellow = ansi("33")
magenta = ansi("35")


def progress(msg):
    print(green(msg))


def info(msg):
    print(magenta(msg))


def warning(msg):
    print(yellow(msg))


def terminate(msg):
    print(red(msg), file=sys.stderr)
    sys.exit(1)


def _bool(s):
    true = {"yes", "true"}
    false = {"no", "false"}
    if s in true:
        return True
    elif s in false:
        return False
    terminate(
        f"Boolean argument value {s!r} not recognized. Use yes, true, no or false."
    )


def _find_base():
    frame = inspect.currentframe().f_back.f_back
    try:
        while frame:
            if (name := frame.f_locals.get("__file__")) and name.endswith(
                "/fabfile.py"
            ):
                return Path(name).parent
            frame = frame.f_back
    finally:
        del frame


def require(version):
    if __version__ < version:
        terminate(f"fh_fablib version {version} required (you have {__version__})")
    if __version__ > version:
        path = Path.cwd() / "fabfile.py"
        if path.is_file() and (old := path.read_text()):
            new = "".join(
                (
                    f'fl.require("{__version__}")\n'
                    if line.startswith("fl.require")
                    else line
                )
                for line in old.splitlines(keepends=True)
            )
            if new != old:
                path.write_text(new)
                warning(f"fabfile.py now requires fh_fablib {__version__}.")


def run(c, *a, **kw):
    """A Context.run or Connection.run with better defaults"""
    kw.setdefault("pty", False)
    kw.setdefault("replace_env", True)
    kw.setdefault(
        "env",
        {
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/games:/usr/local/games:/snap/bin:~/.local/bin",
        },
    )
    if not kw.get("hide"):
        progress(" ".join(str(part) for part in a))
    return c.run(*a, **kw)


def run_local(c, *a, **kw):
    """A Context.run for local execution with better defaults"""
    kw.setdefault("pty", True)
    kw.setdefault("replace_env", False)
    if not kw.get("hide"):
        progress(" ".join(str(part) for part in a))
    return c.run(*a, **kw)


class Config:
    def update(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)
            os.environ[f"FL_{key.upper()}"] = str(value)

    def __getattr__(self, key):
        environments = getattr(self, "environments", None)
        if environments:
            environments = f" [{', '.join(environments)}]"
        terminate(
            f"Configuration key '{key}' not set. "
            f"Maybe you forgot to set an environment with which to interact?"
            f"{environments}"
        )

    def _manage(self):
        """Run manage.py locally"""
        return "uv run manage.py" if self._uv_project else ".venv/bin/python manage.py"

    def run_mise(self, name):
        return f"{self._mise} x -- {name}" if self._mise else name


#: Defaults
config = Config()
_base = _find_base()
config.update(
    base=_base,
    environment="default",
    environments={},
    force=False,
    traduire="",
    python="3.12",
    _uv_project=(_base / "uv.lock").exists(),
    _mise=shutil.which("mise"),
)
os.chdir(config.base)


def environment(name, cfg, **kwargs):
    config.environments[name] = cfg

    if name in kwargs.get("aliases", ()):
        terminate(f"Remove {name} from the aliases list of the {name} environment.")

    @task(name=name, **kwargs)
    def fn(ctx):
        cfg["environment"] = name
        config.update(**cfg)

    fn.__doc__ = f'Set the environment to "{name}"'
    return fn


class Connection(Connection):
    """Connection subclass which doesn't forward the agent by default

    Anyone with root access on the server (or any code running there as our
    user, e.g. package install scripts) can use a forwarded agent to log in
    elsewhere or to sign commits. Use ``_git_connection()`` for the Git
    commands which need it instead.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("forward_agent", False)
        super().__init__(*args, **kwargs)


def _git_connection():
    """Short-lived connection which forwards the agent, for Git commands
    which access the remote repository from the server"""
    return Connection(config.host, forward_agent=True)


def _random_string(length, *, chars=None):
    """Returns a random string; mostly used to generate passwords and
    the contents of SECRET_KEY"""
    rand = random.SystemRandom()
    if chars is None:
        chars = "abcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*(-_=+)"
    return "".join(rand.choice(chars) for i in range(length))


def _dbname_from_dsn(dsn):
    return dsn.rsplit("/", 1)[-1]


def _dbname_from_domain(domain):
    return re.sub(r"[^a-z0-9]+", "_", domain)


def _dsn_from_database_url(url):
    return url.split("?")[0]


def _concurrently(ctx, jobs):
    # Check if systemd is available
    try:
        run_local(ctx, "systemctl --user --version", hide=True)
    except Exception:
        # Fall back to bash implementation if systemd is not available
        _concurrently_bash(ctx, jobs)
        return

    scope_name = f"fl-concurrent-{uuid.uuid4().hex[:8]}"
    slice_name = "fl-concurrent"

    with tempfile.NamedTemporaryFile("w+", prefix="fl.", suffix=".sh") as f:
        jobs_script = "\n".join(f"    {job} &" for job in jobs)

        script_content = f"""\
#!/bin/bash

cleanup() {{
    systemctl --user kill "{scope_name}.scope" 2>/dev/null || true
    systemctl --user stop "{scope_name}.scope" 2>/dev/null || true
}}

trap cleanup EXIT INT TERM

# Create a scope and run the work in it
systemd-run --user --scope --unit="{scope_name}" --slice="{slice_name}" bash -c '
export PYTHONWARNINGS=always
export PYTHONUNBUFFERED=yes
{jobs_script}
wait
'
"""
        f.write(script_content)
        f.flush()

        run_local(ctx, f"bash {f.name}", replace_env=False)


def _concurrently_bash(ctx, jobs):
    """Fallback bash implementation for systems without systemd"""
    # Every job runs in its own process group (set -m), and the trap
    # signals whole groups: killing only the direct children (pkill -P $$)
    # left their children (`uv run` -> python -> runserver's reloader
    # child, `mise x` -> yarn -> node) running and holding their ports.
    # Background jobs of a non-interactive shell without job control also
    # ignore SIGINT, so they never saw Ctrl-C themselves.
    with tempfile.NamedTemporaryFile("w+", prefix="fl.", suffix=".sh") as f:
        jobs = "\n".join(f"{job} &" for job in jobs)
        f.write(
            f"""\
pids=()

cleanup() {{
    {{ set +ex; }} 2>/dev/null
    trap - EXIT
    trap '' INT TERM HUP
    for pid in "${{pids[@]}}"; do kill -TERM -- "-$pid" 2>/dev/null; done
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        alive=
        for pid in "${{pids[@]}}"; do
            kill -0 -- "-$pid" 2>/dev/null && alive=1
        done
        [ -z "$alive" ] && break
        sleep 0.5
    done
    for pid in "${{pids[@]}}"; do kill -KILL -- "-$pid" 2>/dev/null; done
}}

trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM HUP
trap cleanup EXIT

export PYTHONWARNINGS=always
export PYTHONUNBUFFERED=yes

set -m
set -ex
{jobs}
{{ set +x; }} 2>/dev/null
pids=($(jobs -p))

status=0
for pid in "${{pids[@]}}"; do wait "$pid" || status=$?; done
exit $status
"""
        )
        f.flush()
        run_local(ctx, f"bash {f.name}", replace_env=False)


@task
def hook(ctx):
    """Install the prek hook running coding style checks"""
    run_local(ctx, "prek install -f")


@task(auto_shortflags=False)
def debug(ctx, host="127.0.0.1", port=8000, debug_port=5678):
    """Run the development server with local debugpy interface"""
    run_with = f"-m debugpy --listen {debug_port} --wait-for-client"
    progress(f"Exposing debugpy interface at port {debug_port}")
    dev(ctx, host=host, port=port, run_with=run_with)


@task(auto_shortflags=False)
def dev(ctx, host="127.0.0.1", port=8000, run_with=None):
    """Run the development server for the frontend and backend"""
    progress(f"Starting server at http://{host}:{port}/")
    backend = random.randint(50000, 60000)
    jobs = []
    if run_with:
        jobs.append(
            f"{'uv run' if config._uv_project else '.venv/bin/python'} {run_with} manage.py runserver {backend}"
        )
    else:
        jobs.append(f"{config._manage()} runserver {backend}")

    if (config.base / "webpack.config.js").exists():
        jobs.append(
            f"{config.run_mise('yarn')} run webpack serve --hot --host {host} --port {port} --env backend={backend}",
        )
    elif (config.base / "rspack.config.js").exists():
        jobs.append(
            f"HOST={host} PORT={port} {config.run_mise('yarn')} run rspack serve --mode=development --env backend={backend}"
        )
    _concurrently(ctx, jobs)


def _old_dev(ctx, host="127.0.0.1", port=8000):
    _concurrently(
        ctx,
        [
            f"{config._manage()} runserver 0.0.0.0:{port}",
            f'HOST="{host}" {config.run_mise("yarn")} run webpack-dev-server --host 0.0.0.0 --port 4000 --hot',
        ],
    )


@task(auto_shortflags=False)
def pull_db(ctx, extra_dump_args=""):
    """Pull a local copy of the remote DB and reset all passwords"""
    _local_dotenv_if_not_exists()

    with Connection(config.host) as conn:
        e = _srv_env(conn, f"{config.domain}/.env")

    srv_dsn = _dsn_from_database_url(e("DATABASE_URL"))
    local_dsn = _dsn_from_database_url(_local_env()("DATABASE_URL"))
    dbname = _dbname_from_dsn(local_dsn)

    run_local(ctx, f"dropdb --if-exists {dbname}", warn=True)
    run_local(ctx, f"createdb {dbname}")
    run_local(
        ctx,
        f"ssh {config.host} -C 'pg_dump -Ox {srv_dsn} {extra_dump_args}' | psql {local_dsn}",
    )

    reset_pw(ctx)


@task(auto_shortflags=False)
def pull_media(ctx, folder="media"):
    """Rsync a folder from the remote to the local environment"""
    flags = "-pthrz --stats"
    folder = folder.strip("/")
    run_local(ctx, f"rsync {flags} {config.host}:{config.domain}/{folder}/ {folder}/")


@task
def reset_pw(ctx):
    """Set all user passwords to "password" """
    # 'password' encoded with a constant salt. Does not force a login after pull_db
    pw = r"pbkdf2_sha256\$320000\$2Hz1pcncCTWtqEnr3uoBdD\$nVc9Fka1oYQHFgGRGLUC4Nw3w6+ZmdO0IDdZOow+kJ0="
    run_local(
        ctx,
        f"{config._manage()} shell -c \"pw='{pw}';"
        f"from django.contrib.auth import get_user_model as g;"
        f'g()._base_manager.update(password=pw)"',
    )


@task
def reset_sq(ctx):
    """Reset all PostgreSQL sequences"""

    sql = """
SELECT 'SELECT SETVAL(' ||
       quote_literal(quote_ident(PGT.schemaname) || '.' || quote_ident(S.relname)) ||
       ', COALESCE(MAX(' ||quote_ident(C.attname)|| '), 1) ) FROM ' ||
       quote_ident(PGT.schemaname)|| '.'||quote_ident(T.relname)|| ';'
FROM pg_class AS S,
     pg_depend AS D,
     pg_class AS T,
     pg_attribute AS C,
     pg_tables AS PGT
WHERE S.relkind = 'S'
    AND S.oid = D.objid
    AND D.refobjid = T.oid
    AND D.refobjid = C.attrelid
    AND D.refobjsubid = C.attnum
    AND T.relname = PGT.tablename
ORDER BY S.relname;
    """

    dsn = _dsn_from_database_url(_local_env()("DATABASE_URL"))

    with tempfile.NamedTemporaryFile("w") as f:
        f.write(sql)
        f.seek(0)
        run_local(ctx, f"psql -Atq -f {f.name} {dsn} | psql -a {dsn}")


def _local_env(path=".env"):
    mapping = {}
    speckenv.read_speckenv(config.base / path, mapping=mapping)

    return lambda *a, **kw: speckenv.env(*a, **kw, mapping=mapping)


def _srv_env(conn, path):
    mapping = {}

    with tempfile.NamedTemporaryFile() as f:
        try:
            conn.get(path, f.name)
        except OSError as exc:
            terminate(f"Unable to read {conn.host}:{path}: {exc}")

        speckenv.read_speckenv(f.name, mapping=mapping)

    return lambda *a, **kw: speckenv.env(*a, **kw, mapping=mapping)


@task(
    auto_shortflags=False,
    help={"language": "Generate catalogs for a specific language"},
)
def mm(ctx, language=None):
    """Update the translation catalogs"""

    with open("conf/strings.js", "w", encoding="utf-8") as f:
        f.write("".join(f"{string}\n" for string in generate_strings()))

    language = f"-l {language}" if language else "-a"
    run_local(
        ctx,
        f"{config._manage()} makemessages {language} --add-location file"
        " -i .venv -i htmlcov -i node_modules -i lib -i build -i dist -i tmp --no-wrap",
        replace_env=False,
    )
    run_local(
        ctx,
        f"{config._manage()} makemessages {language} --add-location file"
        " -i .venv -i htmlcov -i node_modules -i lib -i build -i dist -i tmp --no-wrap"
        " -d djangojs",
        replace_env=False,
    )

    if config.traduire:
        warning(f"Attention, this project uses {config.traduire}.")


@task
def cm(ctx):
    """Compile the translation catalogs"""
    run_local(
        ctx,
        f"{config._manage()} compilemessages"
        " -i .venv -i htmlcov -i node_modules -i lib -i build -i dist",
        replace_env=False,
    )


@task(
    auto_shortflags=False,
    help={
        "keep": "Keep the existing virtualenv",
        "stable": "Avoid pre-release versions of packages",
    },
)
def upgrade(ctx, keep=False, stable=False):
    """Re-create the virtualenv with newest versions of all libraries"""
    if config._uv_project:
        run_local(ctx, "uv sync --upgrade")
    else:
        venv = config.base / ".venv"
        if not venv.exists() or not keep:
            run_local(ctx, f"rm -rf .venv && uv venv --python {config.python}")
        extra = "" if stable else "--pre"
        run_local(ctx, f"uv pip install -U -r requirements-to-freeze.txt {extra}")
        freeze(ctx)
    run_local(ctx, "prek install -f")


@task
def freeze(ctx):
    """Freeze the virtualenv's state"""
    if config._uv_project:
        terminate("Using uv project management, freezing makes no sense.")

    run_local(
        ctx,
        '(printf "# AUTOGENERATED, DO NOT EDIT\n\n";'
        "uv pip freeze"
        ' | grep -vE "(^packaging==|^pip==|^pkg.resources==|^setuptools==|^wheel==)"'
        ") > requirements.txt",
    )


@task
def update(ctx):
    """Update virtualenv and node_modules to match the lockfiles"""
    if not config._uv_project and not (config.base / ".venv").exists():
        run_local(ctx, f"uv venv --python {config.python}")

    _concurrently(
        ctx,
        filter(
            None,
            [
                "uv sync"
                if config._uv_project
                else "uv pip install -r requirements.txt",
                "git submodule update --init",
                'find . -name "*.pyc" -delete',
                config.run_mise("yarn") if (_base / "yarn.lock").exists() else None,
            ],
        ),
    )
    run_local(ctx, f"{config._manage()} migrate", warn=True)
    run_local(ctx, "prek install -f")


def _local_dotenv_if_not_exists():
    dotenv = config.base / ".env"
    if dotenv.exists():
        return

    secret_key = _random_string(70)
    dbname = _dbname_from_domain(config.domain)

    with dotenv.open("w") as f:
        f.write(
            f"""\
DEBUG=True
DATABASE_URL=postgres://localhost:5432/{dbname}
CACHE_URL=hiredis://localhost:6379/1/?key_prefix={dbname}
EMAIL_URL=console://
SECRET_KEY={secret_key}
ALLOWED_HOSTS=["*", ".localhost"]

SENTRY_DSN=
SENTRY_ENVIRONMENT=
"""
        )


def _local_dbname():
    _local_dotenv_if_not_exists()
    return _dbname_from_dsn(_dsn_from_database_url(_local_env()("DATABASE_URL")))


@task(
    auto_shortflags=False,
    help={"clobber": "Clobber pre-existing node_modules and venv folders"},
)
def local(ctx, clobber=False):
    """Local environment setup"""
    if clobber:
        run_local(ctx, "rm -rf node_modules .venv")
    dbname = _local_dbname()
    run_local(ctx, f"createdb {dbname}", warn=True)
    update(ctx)


@task
def nine_vhost(ctx):
    """Create a virtual host using nine-manage-vhosts"""
    with Connection(config.host) as conn, conn.cd(config.domain):
        run(
            conn,
            f"sudo nine-manage-vhosts virtual-host create {config.domain}"
            " --template=feinheit_cache"
            f" --webroot=/home/www-data/{config.domain}/htdocs",
        )
        run(conn, "mkdir -p media tmp")


@task(auto_shortflags=False, help={"include-www": "Include the www. subdomain"})
def nine_alias_add(ctx, alias, include_www):
    """Add aliasses to a nine-manage-vhost virtual host"""
    include_www = _bool(include_www)
    with Connection(config.host) as conn:
        run(
            conn,
            f"sudo nine-manage-vhosts alias create --virtual-host={config.domain}"
            f" {alias}",
        )
        if include_www:
            run(
                conn,
                f"sudo nine-manage-vhosts alias create --virtual-host={config.domain}"
                f" www.{alias}",
                warn=True,
            )


@task(auto_shortflags=False, help={"include-www": "Include the www. subdomain"})
def nine_alias_remove(ctx, alias, include_www):
    """Remove aliasses from a nine-manage-vhost virtual host"""
    include_www = _bool(include_www)
    with Connection(config.host) as conn:
        run(
            conn,
            f"sudo nine-manage-vhosts alias remove --virtual-host={config.domain}"
            f" {alias}",
        )
        if include_www:
            run(
                conn,
                f"sudo nine-manage-vhosts alias remove --virtual-host={config.domain}"
                f" www.{alias}",
                warn=True,
            )


def _unit(config, *, args=""):
    # args = " -w 2 --preload"
    return f"""\
[Unit]
Description=gunicorn for {config.domain}

[Service]
Environment=LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 LC_CTYPE=en_US.UTF-8
ExecStart=/home/www-data/{config.domain}/{".venv/bin/gunicorn" if config._uv_project else "venv/bin/gunicorn"} wsgi:application -b unix:///home/www-data/{config.domain}/tmp/gunicorn.sock --max-requests 1000 --max-requests-jitter 100 {args}
SyslogIdentifier=gunicorn:{config.domain}
WorkingDirectory=/home/www-data/{config.domain}/
Restart=always

[Install]
WantedBy=default.target
"""


@task
def nine_unit(ctx):
    """Start and enable a gunicorn unit"""
    with Connection(config.host) as conn:
        conn.put(
            io.StringIO(_unit(config)), f".config/systemd/user/{config.domain}.service"
        )
        run(conn, "systemctl --user daemon-reload")
        run(conn, f"systemctl --user enable --now {config.domain}.service")

    info("Successfully created the virtual host.\n")
    warning("Please update the hostings overview as well!")


def _nine_has_manage_databases(conn):
    return bool(run(conn, "which nine-manage-databases", warn=True).stdout.strip())


@task(
    auto_shortflags=False,
    help={"recreate": "Only recreate the database"},
)
def nine_db_dotenv(ctx, recreate=False):
    """Create a database and initialize the .env"""
    with Connection(config.host) as conn:
        if recreate:
            e = _srv_env(conn, f"{config.domain}/.env")
            db = django_database_url(e("DATABASE_URL", required=True))

            password = db["PASSWORD"]
            dbname = db["NAME"]
        else:
            try:
                conn.get(f"{config.domain}/.env", io.BytesIO())
            except FileNotFoundError:
                pass
            else:
                terminate(f"'{config.domain}/.env' already exists on the server")

            password = _random_string(20, chars="abcdefghijklmnopqrstuvwxyz0123456789")
            secret_key = _random_string(70)
            dbname = _dbname_from_domain(config.domain)

        if _nine_has_manage_databases(conn):
            dbname = f"nmd_{dbname}"
            run(
                conn,
                f"sudo nine-manage-databases database create -t postgresql"
                f' --user={dbname} --password="{password}" {dbname}',
            )

        else:
            run(
                conn,
                f'source ~/.profile && psql -c "CREATE ROLE {dbname} WITH'
                f" ENCRYPTED PASSWORD '{password}'"
                f' LOGIN NOCREATEDB NOCREATEROLE NOSUPERUSER"',
            )
            run(
                conn,
                f'source ~/.profile && psql -c "GRANT {dbname} TO admin"',
            )
            run(
                conn,
                f'source ~/.profile && psql -c "CREATE DATABASE {dbname} WITH'
                f" OWNER {dbname} TEMPLATE template0 ENCODING 'UTF8'"
                f'"',
            )

        if not recreate:
            conn.put(
                io.StringIO(
                    f"""\
DEBUG=False
DATABASE_URL=postgres://{dbname}:{password}@localhost:5432/{dbname}
CACHE_URL=hiredis://localhost:6379/1/?key_prefix={dbname}
EMAIL_URL=smtp://
SECRET_KEY={secret_key}
ALLOWED_HOSTS=[".{config.domain}", ".{conn.host}", ".feinheit.dev"]

GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

SENTRY_DSN=
SENTRY_ENVIRONMENT=

# LIVE=True
# SECURE_SSL_HOST={config.domain}
# SECURE_SSL_REDIRECT=True
"""
                ),
                f"{config.domain}/.env",
            )


@task
def nine_ssl(ctx):
    """Activate SSL"""
    with Connection(config.host) as conn:
        run(
            conn,
            f"sudo nine-manage-vhosts certificate create"
            f" --virtual-host={config.domain}",
        )
        run(
            conn,
            f"sudo nine-manage-vhosts virtual-host update"
            f" {config.domain} --template=feinheit_cache_letsencrypt",
        )


def _nine_restart(conn):
    run(conn, f"systemctl --user restart {config.domain}.service")


@task
def nine_restart(ctx):
    """Restart the application server"""
    with Connection(config.host) as conn, conn.cd(config.domain):
        if config._uv_project:
            run(conn, "uv run --no-dev manage.py check --deploy")
        else:
            run(conn, "venv/bin/python manage.py check --deploy")
        _nine_restart(conn)


@task
def nine_disable(ctx):
    """Disable a virtual host, dump and remove the DB and stop the gunicorn unit"""
    with Connection(config.host) as conn:
        run(conn, f"sudo nine-manage-vhosts virtual-host remove {config.domain}")

        run(conn, f"systemctl --user disable --now {config.domain}.service")
        run(conn, f"rm -f .config/systemd/user/{config.domain}.service")
        run(conn, "systemctl --user daemon-reload")

        e = _srv_env(conn, f"{config.domain}/.env")
        srv_dsn = _dsn_from_database_url(e("DATABASE_URL"))
        srv_dbname = _dbname_from_dsn(_dsn_from_database_url(e("DATABASE_URL")))

        run(conn, f"pg_dump -Ox {srv_dsn} > {config.domain}/{srv_dbname}.sql")

        if _nine_has_manage_databases(conn):
            run(conn, f"sudo nine-manage-databases database drop --force {srv_dbname}")
        else:
            run(conn, f"source ~/.profile && dropdb {srv_dbname}")
            run(conn, f"source ~/.profile && dropuser {srv_dbname}")

    info("Successfully removed the virtual host.\n")
    warning("Please update the hostings overview as well!")


@task
def nine_checkout(ctx):
    """Checkout the repository on the server"""
    repo = run(ctx, "git config remote.origin.url", hide=True).stdout.strip()
    with _git_connection() as conn:
        run(conn, f"git clone {repo} {config.domain} -b {config.branch}")


@task(
    auto_shortflags=False,
    help={"python3": "Python executable"},
)
def nine_venv(ctx, python3="python3"):
    """Create a venv and install packages from requirements.txt"""
    with Connection(config.host) as conn, conn.cd(config.domain):
        if config._uv_project:
            run(conn, "rm -rf venv .venv")
            run(conn, "uv sync --no-dev")
        else:
            run(conn, "rm -rf venv")
            run(conn, f"PATH=~/.pyenv/shims:$PATH {python3} -m venv venv")
            run(conn, "venv/bin/python -m pip install -U pip")
            run(conn, "venv/bin/python -m pip install -r requirements.txt")


@task
def nine_reinit_from(ctx, environment):
    """Reinitialize an environment from a different environment"""
    try:
        source = config.environments[environment]
    except KeyError:
        terminate(f'Unknown source environment "{environment}"')

    with Connection(config.host) as conn:
        source_e = _srv_env(conn, f"{config.environments[environment]['domain']}/.env")
        target_e = _srv_env(conn, f"{config.domain}/.env")

        source_dsn = _dsn_from_database_url(source_e("DATABASE_URL"))
        target_dsn = _dsn_from_database_url(target_e("DATABASE_URL"))

        dbname = _dbname_from_dsn(target_dsn)

        run(conn, f"pg_dump -Ox {target_dsn} > {config.domain}/tmp/{dbname}.sql")

        if _nine_has_manage_databases(conn):
            password = django_database_url(target_dsn)["PASSWORD"]
            run(
                conn,
                f"sudo nine-manage-databases database drop -t postgresql {dbname} --force",
            )
            run(
                conn,
                f'sudo nine-manage-databases database create -t postgresql --user={dbname} --password="{password}" {dbname}',
            )

        else:
            run(
                conn, f'source ~/.profile && psql -c "DROP DATABASE IF EXISTS {dbname}"'
            )
            run(
                conn,
                f'source ~/.profile && psql -c "CREATE DATABASE {dbname} WITH'
                f" OWNER {dbname} TEMPLATE template0 ENCODING 'UTF8'"
                f'"',
            )

        run(conn, f"pg_dump -Ox {source_dsn} | psql {target_dsn}")
        media_source = f"{source['domain']}/media/"
        media_target = f"{config.domain}/media/"
        run(
            conn,
            f"rsync -aH --stats --link-dest=`pwd`/{media_source} {media_source} {media_target}",
        )
    progress(f"Success! (A database backup is at {config.domain}/tmp/)")
    progress("You may have to run nine-restart or even deploy once.")


@task
def nine(ctx):
    """Run all nine🌟 setup tasks in order"""
    nine_checkout(ctx)
    nine_venv(ctx)
    nine_db_dotenv(ctx)
    nine_vhost(ctx)
    nine_unit(ctx)


@task
def github(ctx):
    """Create a repository on GitHub and push the code"""
    url = run_local(
        ctx, "git config remote.origin.url", hide=True, warn=True
    ).stdout.strip()
    if url:
        terminate(f"The 'origin' remote already points to '{url}'")

    e = _local_env(Path.home() / ".box.env")
    organization = e("GITHUB_ORGANIZATION")
    repository = config.domain

    print(f"Organization [{organization}]: ", end="")
    organization = input() or organization
    print(f"Repository [{repository}]: ", end="")
    repository = input() or repository

    run_local(
        ctx,
        f"gh repo create {organization}/{repository} --private --source=. --remote=origin --push",
    )
    run_local(ctx, f"git push -u origin {config.branch}")


@task
def fetch(ctx):
    """Ensure a remote exists for the server and fetch"""
    run_local(
        ctx,
        f"git remote add env/{config.remote} {config.host}:{config.domain}",
        warn=True,
        hide=True,
    )
    run_local(ctx, f"git fetch env/{config.remote}")


def _check_branch(ctx):
    progress("Checking current branch...")
    branch = run_local(ctx, "git symbolic-ref --short HEAD", hide=True).stdout.strip()
    if branch != config.branch:
        terminate(f"Current branch is '{branch}', should be '{config.branch}'")


def _check_no_uncommitted_changes(ctx):
    progress("Checking for uncommitted changes...")
    with Connection(config.host) as conn, conn.cd(config.domain):
        result = run(conn, "git status --porcelain", hide=True).stdout.strip()
        if result:
            terminate("Terminating because of uncommitted changes on server")


def _check_only_uv_venv_if_uv_project(ctx):
    if config._uv_project:
        progress("Checking whether an old non-uv managed venv folder exists...")
        with Connection(config.host) as conn:
            result = run(conn, f"test -e {config.domain}/venv", hide=True, warn=True)
            if result.ok:
                terminate(
                    "The project uses uv project management but old 'venv' path still exists"
                )


@task
def check(ctx):
    """Check the coding style of staged files"""
    run_local(ctx, "prek run")


def _deploy_sync_origin_url(ctx, conn):
    url = run_local(ctx, "git remote get-url origin").stdout.strip()
    run(conn, f"git remote set-url origin {url}")


def _deploy_git():
    """Update the Git checkout; the only part of the deployment which
    forwards the agent"""
    with _git_connection() as conn, conn.cd(config.domain):
        run(conn, "git fetch origin")
        run(conn, f"git checkout {config.branch}")

        result = run(conn, "git status --porcelain", hide=True).stdout.strip()
        if result:
            terminate("Terminating because of uncommitted changes on server")

        run(conn, f"git reset --hard origin/{config.branch}")
        run(conn, "git submodule update --init")


def _deploy_django(conn):
    _deploy_git()
    skip = "".join(
        f"-path {path} -prune -o "
        for path in ["./venv", "./static", "./media", "./.git", "./node_modules"]
    )
    run(conn, f'find . {skip} -name "*.pyc" -print | xargs rm -f')
    if config._uv_project:
        run(conn, "uv sync --no-dev")
        run(conn, "uv run --no-dev manage.py migrate")
        run(conn, "uv run --no-dev manage.py check --deploy", warn=True)
    else:
        run(conn, "venv/bin/python -m pip install -U pip")
        run(conn, "venv/bin/python -m pip install -r requirements.txt")
        run(conn, "venv/bin/python manage.py migrate")
        run(conn, "venv/bin/python manage.py check --deploy", warn=True)


def _deploy_staticfiles(conn):
    if config._uv_project:
        run(conn, "uv run --no-dev manage.py collectstatic --noinput")
    else:
        run(conn, "venv/bin/python manage.py collectstatic --noinput")


def _rsync_static(ctx, *, delete=False):
    flags = "-pthrz --stats"
    delete = " --delete" if delete else ""
    run_local(
        ctx, f"rsync {flags}{delete} static/ {config.host}:{config.domain}/static/"
    )


@task(
    auto_shortflags=False,
    help={"fast": "Skip the Webpack build", "force": "Force the git push"},
)
def deploy(ctx, fast=False, force=False):
    """Deploy once 🔥"""
    _check_branch(ctx)
    _check_no_uncommitted_changes(ctx)
    _check_only_uv_venv_if_uv_project(ctx)
    check(ctx)
    force = "--force-with-lease " if (force or config.force) else ""
    run_local(ctx, f"git push -u origin {force}{config.branch}")
    if not fast and (config.base / "webpack.config.js").exists():
        run_local(ctx, config.run_mise("yarn"))
        run_local(
            ctx,
            f"NODE_ENV=production {config.run_mise('yarn')} run webpack --mode production --bail",
        )
    if not fast and (config.base / "rspack.config.js").exists():
        run_local(ctx, config.run_mise("yarn"))
        run_local(
            ctx,
            f"NODE_ENV=production {config.run_mise('yarn')} rspack build --mode production",
        )

    with Connection(config.host) as conn, conn.cd(config.domain):
        _deploy_sync_origin_url(ctx, conn)
        _deploy_django(conn)
        if not fast:
            run(
                conn,
                "if [ -e static ]; then find static/ -type f -mtime +60 -delete;fi",
            )
            _rsync_static(ctx, delete=False)
        _deploy_staticfiles(conn)
        _nine_restart(conn)

    fetch(ctx)
    progress(f"Successfully deployed the {config.environment} environment.")


@task
def audit(ctx):
    """Run various package auditing tools"""
    if config._uv_project:
        progress("Auditing backend lockfile")
        run_local(ctx, "uv audit", warn=True)
    else:
        progress("Auditing installed backend packages")
        run_local(ctx, "uvx pip-audit", warn=True)

    yarn_lock = config.base / "yarn.lock"
    if yarn_lock.exists():
        if "yarn lockfile v1" in yarn_lock.read_text():
            progress("Auditing yarn 1 lockfile")
            # Yarn 1
            run_local(ctx, config.run_mise("yarn audit"), warn=True)
        else:
            progress("Auditing yarn>1 lockfile")
            # Newer yarn
            run_local(ctx, config.run_mise("yarn npm audit"), warn=True)
    else:
        progress(f"yarn lockfile {yarn_lock} doesn't exist")


def _git(ctx, cmd, **kw):
    """Run a Git command locally and capture its output"""
    kw.setdefault("hide", True)
    kw.setdefault("pty", False)
    return run_local(ctx, f"git {cmd}", **kw)


def _rebuild_config():
    rebuild = config.__dict__.get("rebuild")
    if not rebuild:
        terminate(
            "Configure the integration branches first, e.g."
            ' fl.config.update(rebuild_base="main",'
            ' rebuild={"stage": ["scripts/stage.txt"]})'
        )
    base = config.__dict__.get("rebuild_base") or config.__dict__.get("branch")
    if not base:
        terminate("Set rebuild_base to the branch the integration branches start from")
    return base, rebuild


def _read_branchlist(name):
    """Return the patterns of a branch list file, one per line"""
    path = config.base / name
    if not path.is_file():
        terminate(f"Branch list {path} does not exist")
    return [line for line in path.read_text().splitlines() if line.strip()]


def _unmerged_refs(ctx, patterns, into, *, short=False):
    """Return the refs matching patterns which aren't merged into the ref into"""
    if not patterns:  # for-each-ref would list every ref
        return []
    fmt = "%(refname:short)" if short else "%(refname)"
    return _git(
        ctx,
        f"for-each-ref {' '.join(shlex.quote(p) for p in patterns)}"
        f" --no-merged={shlex.quote(into)} --format={fmt!r}",
    ).stdout.splitlines()


def _uses_syzygy():
    pyproject = config.base / "pyproject.toml"
    return pyproject.is_file() and "django-syzygy" in pyproject.read_text()


def _mark_post_deploy(path):
    """Mark a merge migration as post-deployment

    A merge migration has no operations, so syzygy infers it to be
    pre-deployment, and ``migrate --pre-deploy`` refuses it as soon as one of
    the merged branches has a post-deployment migration. Applying an empty
    migration after the deployment is always safe, and nothing depends on
    these merges since they are regenerated by every rebuild.
    """
    source = (
        path.read_text()
        .replace(
            "from django.db import migrations\n",
            "from django.db import migrations\nfrom syzygy import Stage\n",
            1,
        )
        .replace(
            "class Migration(migrations.Migration):\n",
            "class Migration(migrations.Migration):\n    stage = Stage.POST_DEPLOY\n",
            1,
        )
    )
    if "stage = Stage.POST_DEPLOY" not in source:
        terminate(f"Could not mark {path} as post-deployment")
    path.write_text(source)
    info(f"Marked {path} as post-deployment")


def _commit_merge_migrations(ctx, *, post_deploy):
    run_local(
        ctx,
        f"{config._manage()} makemigrations --merge --noinput",
        hide=True,
        warn=True,
        pty=False,
    )
    paths = [
        path
        for path in _git(ctx, "ls-files --others --exclude-standard").stdout.split()
        if "/migrations/" in path and "_merge_" in path
    ]
    if not paths:
        return
    if post_deploy:
        for path in paths:
            _mark_post_deploy(config.base / path)
    files = " ".join(shlex.quote(path) for path in paths)
    # Let the hooks format the generated code so that the commit passes them
    run_local(ctx, f"prek run --files {files}", hide=True, warn=True, pty=False)
    _git(ctx, f"add {files}")
    _git(ctx, "commit -m 'Merge migrations'", hide=False)


@task(
    auto_shortflags=False,
    help={
        "branch": "The integration branch, a key of the rebuild configuration",
        "detach": "Check out a detached HEAD instead of resetting the branch"
        " (defaults to the rebuild_detach configuration value)",
        "post-deploy": "Mark merge migrations as post-deployment, yes or no"
        " (defaults to yes if the project depends on django-syzygy)",
    },
)
def rebuild(ctx, branch, detach=False, post_deploy=None):
    """Rebuild an integration branch from the base branch and the feature branches in its branch lists"""
    base, rebuild = _rebuild_config()
    if branch not in rebuild:
        terminate(f"Unknown integration branch {branch!r}, use one of {list(rebuild)}")
    post_deploy = _uses_syzygy() if post_deploy is None else _bool(post_deploy)

    _git(ctx, "fetch --prune origin", hide=False)
    if detach or config.__dict__.get("rebuild_detach"):
        _git(ctx, f"checkout -f --detach origin/{base}", hide=False)
    else:
        _git(ctx, f"checkout -f --no-track -B {branch} origin/{base}~0", hide=False)

    skipped = []
    for branchlist in rebuild[branch]:
        # Branches from an earlier list are merged into HEAD already
        refs = _unmerged_refs(ctx, _read_branchlist(branchlist), "HEAD", short=True)
        if not refs:
            info(f"Nothing to merge from {branchlist}")
            continue
        info(f"Merging branches from {branchlist}")
        for ref in refs:
            if _git(ctx, f"merge --no-ff {ref}", warn=True).failed:
                warning(f"Skipping {ref} because of a merge conflict")
                _git(ctx, "merge --abort", warn=True)
                _git(ctx, "reset --hard")
                skipped.append(ref)
            else:
                progress(f"Merged {ref}")

    _commit_merge_migrations(ctx, post_deploy=post_deploy)
    _git(ctx, "status --short", hide=False)
    if skipped:
        warning(
            "Skipped because of merge conflicts:\n"
            + "\n".join(f"- {ref}" for ref in skipped)
        )


def _keep_in_branchlist(line):
    # Patterns match branches which will be created in the future, and the
    # 0- branches are long-lived and regularly reset to the base branch.
    return any(c in line for c in "*?[") or "/0-" in line


@task
def prune_branchlists(ctx):
    """Remove branches which have been merged into the base branch from the branch lists"""
    base, rebuild = _rebuild_config()
    _git(ctx, "fetch --prune origin", hide=False)
    for branchlist in dict.fromkeys(
        name for lists in rebuild.values() for name in lists
    ):
        lines = _read_branchlist(branchlist)
        unmerged = set(_unmerged_refs(ctx, lines, f"origin/{base}"))
        keep = sorted(
            {line for line in lines if _keep_in_branchlist(line) or line in unmerged},
            key=str.casefold,
        )
        (config.base / branchlist).write_text("".join(f"{line}\n" for line in keep))
        for line in sorted(set(lines) - set(keep), key=str.casefold):
            progress(f"Removed {line} from {branchlist}")


REBUILD = {
    rebuild,
    prune_branchlists,
}
GENERAL = {
    hook,
    cm,
    dev,
    mm,
    upgrade,
    freeze,
    update,
    reset_pw,
    reset_sq,
    local,
    github,
    check,
    debug,
    audit,
}
NINE = {
    nine_vhost,
    nine_alias_add,
    nine_alias_remove,
    nine_unit,
    nine_db_dotenv,
    nine_ssl,
    nine_restart,
    nine_disable,
    nine_checkout,
    nine_venv,
    nine_reinit_from,
    nine,
    pull_db,
    pull_media,
    fetch,
    deploy,
}
