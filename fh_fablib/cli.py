"""The ``fl`` command: tasks, collections of tasks and the command line

Several tasks can be run at once, e.g. ``fl production pull-db`` or ``fl update
reset-pw``. Click's own chaining doesn't allow options after positional
arguments, so the command line is split into tasks here, and click only parses
the arguments of each one.
"""

import difflib
import functools
import importlib.util
import inspect
import sys
from pathlib import Path

import click

from fh_fablib.runner import CommandFailed, Context


def _dashed(name):
    return name.strip("_").replace("_", "-")


class _Argument(click.Argument):
    """An argument with a help text"""

    def __init__(self, *args, help=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.help_text = help or ""


class _Command(click.Command):
    def format_options(self, ctx, formatter):
        arguments = [
            (param.make_metavar(ctx), param.help_text)
            for param in self.params
            if isinstance(param, _Argument)
        ]
        if any(text for _name, text in arguments):
            with formatter.section("Arguments"):
                formatter.write_dl(arguments)
        super().format_options(ctx, formatter)


class Task:
    """A function which can be run from the command line

    Calling the task calls the function, so tasks can use each other.
    """

    def __init__(  # noqa: PLR0913
        self,
        fn,
        *,
        name=None,
        aliases=(),
        help=None,
        positional=None,
        iterable=(),
        optional=(),
        auto_shortflags=False,  # Accepted for old fabfiles, there are none
    ):
        functools.update_wrapper(self, fn)
        self.fn = fn
        self.name = _dashed(name or fn.__name__)
        self.aliases = tuple(aliases)
        self._help = {_dashed(key): text for key, text in (help or {}).items()}
        self._positional = positional
        self._iterable = set(iterable)
        self._optional = set(optional)
        self.params = self._params()

    def __call__(self, *args, **kwargs):
        return self.fn(*args, **kwargs)

    def __repr__(self):
        return f"<Task {self.name}>"

    @property
    def summary(self):
        return (inspect.getdoc(self) or "").partition("\n")[0].strip()

    def _params(self):
        parameters = dict(list(inspect.signature(self.fn).parameters.items())[1:])
        required = [
            name
            for name, p in parameters.items()
            if p.default is inspect.Parameter.empty
        ]
        positional = required if self._positional is None else self._positional
        named = {*positional, *self._iterable, *self._optional}
        if unknown := named - set(parameters):
            raise TypeError(f"{self.name}: Unknown parameters {sorted(unknown)}")
        if unknown := set(self._help) - {_dashed(name) for name in parameters}:
            raise TypeError(f"{self.name}: Help for unknown {sorted(unknown)}")
        return [
            *(self._argument(name, parameters[name].default) for name in positional),
            *(
                self._option(name, p.default)
                for name, p in parameters.items()
                if name not in positional
            ),
        ]

    def _argument(self, name, default):
        help = self._help.get(_dashed(name))
        if default is inspect.Parameter.empty:
            return _Argument([name], help=help)
        return _Argument(
            [name], help=help, required=False, default=default, type=_type(default)
        )

    def _option(self, name, default):
        flag = f"--{_dashed(name)}"
        kw = {"help": self._help.get(_dashed(name))}
        if name in self._optional:
            # --pr is True, --pr=title is "title"
            kw |= {"is_flag": False, "flag_value": _FLAG, "type": str}
            kw |= {"default": None, "metavar": "[TEXT]"}
            kw["callback"] = lambda ctx, param, value: (
                default if value is None else True if value == _FLAG else value
            )
        elif name in self._iterable or isinstance(default, (list, tuple)):
            kw |= {"multiple": True, "type": str}
            kw["callback"] = lambda ctx, param, value: list(value or default or ())
        elif isinstance(default, bool):
            kw |= {"is_flag": True, "default": default}
            if default:
                flag = f"{flag}/--no-{_dashed(name)}"
        elif default is inspect.Parameter.empty:
            kw |= {"required": True}
        else:
            kw |= {"default": default, "type": _type(default)}
            kw["show_default"] = default not in {None, ""}
        return click.Option([flag, name], **kw)

    def command(self, name):
        return _Command(
            name,
            params=self.params,
            help=inspect.getdoc(self),
            context_settings={"help_option_names": ["-h", "--help"]},
        )


#: Can't be typed on the command line
_FLAG = "\0"


def _type(default):
    return type(default) if isinstance(default, (int, float)) else str


def task(fn=None, **kwargs):
    """Turn a function into a task: ``@task`` or ``@task(help={...})``

    The function's first argument is a ``Context``. Arguments without a default
    are positional, all others are options.

    - ``name``: The name, defaults to the function's name
    - ``aliases``: Additional names
    - ``help``: A dictionary of help texts for the arguments
    - ``positional``: The names of the positional arguments, if some of them have
      a default
    - ``iterable``: The names of options which can be used several times
    - ``optional``: The names of options which can be used with or without a value
      (``--pr``, ``--pr=title``)
    """
    if fn is None:
        return functools.partial(Task, **kwargs)
    return Task(fn, **kwargs)


class Collection:
    """The tasks available on the command line

    The arguments are tasks and other collections. If the first argument is a
    string it's the name of the collection, which is required for collections
    inside others: their tasks are available as ``collection.task``.

    Later tasks replace earlier tasks with the same name. Set ``default`` to the
    name of the task which runs when only the name of the collection is given.
    """

    default = None

    def __init__(self, *args):
        self.name = None
        if args and isinstance(args[0], str):
            self.name, *args = args
        self.tasks = {}
        self.aliases = {}
        for arg in args:
            if isinstance(arg, Collection):
                self.add_collection(arg)
            else:
                self.add_task(arg)

    def add_task(self, task, name=None):
        name = _dashed(name or task.name)
        self.tasks[name] = task
        for alias in task.aliases:
            self.aliases[alias] = name

    def add_collection(self, collection, name=None):
        name = name or collection.name
        if not name:
            raise TypeError("Collections inside other collections need a name")
        for task_name, task in collection.tasks.items():
            self.tasks[f"{name}.{task_name}"] = task
        for alias, task_name in collection.aliases.items():
            self.aliases[f"{name}.{alias}"] = f"{name}.{task_name}"
        if collection.default:
            self.aliases[name] = f"{name}.{_dashed(collection.default)}"

    def find(self, name):
        """Return the name of the task and the task itself"""
        if name not in self.tasks:
            name = self.aliases.get(name, name)
        if name in self.tasks:
            return name, self.tasks[name]
        message = f"No such task '{name}'."
        if similar := difflib.get_close_matches(name, [*self.tasks, *self.aliases]):
            message = f"{message} Did you mean {' or '.join(similar)}?"
        raise click.UsageError(f"{message} See fl --list.")

    def list(self):
        aliases = {}
        for alias, name in self.aliases.items():
            if alias not in self.tasks:
                aliases.setdefault(name, []).append(alias)
        rows = [
            (" ".join([name, *(f"({a})" for a in aliases.get(name, ()))]), task.summary)
            for name, task in sorted(self.tasks.items())
        ]
        width = max((len(name) for name, _summary in rows), default=0)
        return "\n".join(f"  {n:<{width}}  {s}".rstrip() for n, s in rows)


def _take_arguments(task, args):
    """Remove the arguments of the task from the start of args and return them

    A task takes its options and as many positional arguments as it has, also
    those which aren't required.
    """
    options = {
        flag: param
        for param in task.params
        if isinstance(param, click.Option)
        for flag in (*param.opts, *param.secondary_opts)
    }
    slots = sum(isinstance(param, _Argument) for param in task.params)
    flags, values = [], []
    only_values = False
    while args:
        arg = args[0]
        if arg == "--" and not only_values:
            only_values = True
        elif arg.startswith("-") and arg != "-" and not only_values:
            flags.append(arg)
            param = options.get(arg)  # Not --option=value
            takes_value = param and not (param.is_flag or param.name in task._optional)
            if takes_value:
                if len(args) == 1:
                    raise click.UsageError(f"Option {arg} requires an argument.")
                flags.append(args.pop(1))
        elif len(values) < slots:
            values.append(arg)
        else:
            break
        args.pop(0)
    return [*flags, "--", *values]


def parse(collection, args):
    """Return a list of tasks and their arguments"""
    args = list(args)
    calls = []
    while args:
        name, task = collection.find(args.pop(0))
        command = task.command(name)
        ctx = command.make_context(f"fl {name}", _take_arguments(task, args))
        calls.append((task, ctx.params))
    return calls


def find_fabfile():
    cwd = Path.cwd()
    for path in (cwd, *cwd.parents):
        if (path / "fabfile.py").is_file():
            return path / "fabfile.py"
    return None


def load_collection(path):
    """Import the fabfile and return its ``ns``, or else a collection of its tasks"""
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("fabfile", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["fabfile"] = module
    spec.loader.exec_module(module)
    if isinstance(ns := getattr(module, "ns", None), Collection):
        return ns
    return Collection(*(v for v in vars(module).values() if isinstance(v, Task)))


USAGE = """\
Usage: fl TASK [ARGUMENTS] [TASK [ARGUMENTS]]...

  fl --list         List all tasks
  fl TASK --help    Show the arguments of a task
  fl --version      Show the version
"""


def _run(args):
    from fh_fablib import __version__  # noqa: PLC0415

    if args and args[0] in {"--version", "-V"}:
        click.echo(f"fh-fablib {__version__}")
        return
    path = find_fabfile()
    if args and args[0] in {"--help", "-h"} or (not args and not path):
        click.echo(USAGE)
        return
    if not path:
        raise click.UsageError("Couldn't find a fabfile.py here or further up.")
    collection = load_collection(path)
    if not args or args[0] in {"--list", "-l"}:
        click.echo(f"{USAGE}\nTasks:\n\n{collection.list()}")
        return
    if args[0].startswith("-"):
        raise click.UsageError(f"No such option: {args[0]}")
    # Everything is parsed before anything runs, so that a typo in the second
    # task doesn't leave the first one done.
    for task, kwargs in parse(collection, args):
        task(Context(), **kwargs)


def main(args=None):
    try:
        _run(sys.argv[1:] if args is None else args)
    except click.exceptions.Exit as exc:  # --help
        sys.exit(exc.exit_code)
    except click.ClickException as exc:
        exc.show()
        sys.exit(exc.exit_code)
    except CommandFailed as exc:
        click.secho(str(exc), fg="red", err=True)
        exited = exc.result.exited
        sys.exit(exited if exited > 0 else 128 - exited)
    except KeyboardInterrupt:
        click.echo(err=True)
        sys.exit(130)
