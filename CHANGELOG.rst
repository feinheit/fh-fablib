==========
Change log
==========

Next version
~~~~~~~~~~~~

- **Backwards incompatible:** Replaced invoke's command line with one based on
  click, and dropped the dependency on fabric and invoke. Fabfiles have to
  import ``task`` from ``fh_fablib`` instead of ``fabric``. Existing tasks,
  collections, environments and running several tasks at once work as before,
  with a few differences:

  - There are no short options (``-f``) anymore, ``auto_shortflags`` is ignored.
  - Positional arguments can't be passed by name (``--app=...``) anymore.
  - Positional arguments may have a default if they are listed in
    ``positional``.
  - Options with an optional value only accept it after an equals sign
    (``--pr=title``).
  - The arguments of all tasks are checked before the first one runs.
- Commands are now run using ``subprocess`` and the system's ``ssh`` instead of
  invoke's and fabric's runners. This removes the monkey patch for invoke's
  "buffer overflow" crashes. ``~/.ssh/config`` and ``known_hosts`` now apply to
  all connections. The output of commands is only available with ``hide=True``;
  accessing ``.stdout`` raises an error otherwise. Losing the SSH connection
  terminates the task even if ``warn=True`` is set.
- Fixed ``fl dev``, ``fl update`` and other concurrent commands leaving
  processes running on systems without systemd (macOS) after Ctrl-C. Only
  the jobs' direct children were killed, so e.g. the Python process under
  ``uv run`` and runserver's reloader child kept running and held their
  ports. Each job now runs in its own process group; the whole groups get
  SIGTERM, and SIGKILL after five seconds.

1.0.20261210
~~~~~~~~~~~~

- Restored the automatic update of the version in ``fl.require()`` in
  ``fabfile.py`` when fh-fablib is newer, which 1.0.20261203 removed
  together with the dotfile updates. The dotfiles are still left alone.
- Added ``fl rebuild <branch>`` and ``fl prune-branchlists`` (in
  ``fl.REBUILD``) which replace the ``scripts/_rebuild.py`` and
  ``scripts/_prune.py`` copies in projects. The integration branches and
  their branch lists are configured with ``rebuild``, ``rebuild_base``
  and ``rebuild_detach``.
  Unlike the scripts, the rebuild doesn't merge branches twice when they are
  listed in several files, lists the skipped branches at the end, and
  always commits the merge migrations (marked as post-deployment if the
  project uses django-syzygy).

1.0.20261203
~~~~~~~~~~~~

- Removed the automatic dotfile updates. ``fl.require()`` used to rewrite
  the version in ``fabfile.py`` and copy ``rspack.library.js`` and
  ``.editorconfig`` into the project whenever fh-fablib was newer, without
  asking, even if the command then failed, and it overwrote project-specific
  changes such as an ``exclude`` for Foundation. Now it only checks the
  minimum version, and ``fl hook`` only installs the prek hook (``--force``
  is gone). The templates and the upgrade steps moved to
  ``docs/modernisierung.md`` in the argocd repository.
- Stopped forwarding the SSH agent by default. Previously every
  ``Connection`` forwarded it, so root on the server (or any code running
  there as our user, e.g. package install scripts during ``uv sync``)
  could use our keys to log in elsewhere or sign commits for the whole
  session. Now only the Git commands of ``deploy`` and ``nine-checkout``
  use a short-lived connection which forwards the agent
  (``_git_connection()``, ``_deploy_git()``). Custom tasks which run Git
  commands against the remote repository on the server have to use
  ``fl._git_connection()`` or pass ``forward_agent=True``.
- Stopped injecting core-js polyfills in the rspack library's swc rules. The
  ``browserslist:defaults`` target doesn't need them, projects don't install
  core-js, and rspack 2.3.4 started adding imports (even for
  ``Array.prototype.includes``) which then failed to resolve.
- Raised the minimum Python version to 3.11. Fabfiles may use ``tomllib``
  and other 3.11 features, and ``uv tool install`` would otherwise happily
  pick the macOS system Python 3.9.

1.0.20260817
~~~~~~~~~~~~

- Fixed the JavaScript gettext extractor used by ``fl mm``: it scanned
  commented-out code, so a ``gettext()`` call inside a JSDoc block ended up in
  ``conf/strings.js`` along with the comment's ``*`` markers, and it also
  extracted TypeScript declarations such as ``declare function
  gettext(message: string)``. Comments are now stripped before scanning, and
  calls whose first argument isn't a literal string are skipped -- xgettext
  couldn't extract those anyway.


1.0.20260603
~~~~~~~~~~~~

- Started using trusted publishing.
- Monkey patched the invoke library because of recurring buffer management
  problems.
- Added a check for old ``venv`` folders when using uv project management.


1.0.20260423
~~~~~~~~~~~~

- Added ``fl audit`` for auditing frontend and backend dependencies.
- Removed most files from the folder of automatically updated/installed
  project-specific dotfiles. We're not using Webpack, overwriting
  ``pyproject.toml`` in projects using uv projects is a bad idea, and
  pre-commit (prek) configuration is good enough in most current projects
  anyway.
- Dropped the uv version check, all uv versions in use support proper version
  requirements.


1.0.20260320
~~~~~~~~~~~~

- Started running ``yarn`` through `mise <https://mise.jdx.dev/>`__ if it is
  available.


1.0.20260311
~~~~~~~~~~~~

- Extended uv support to server deployments.


1.0.20260310.1
~~~~~~~~~~~~~~

- Switched from pre-commit to `prek <https://prek.j178.dev/>`__.
- Added a uv version check on startup.


1.0.20250710
~~~~~~~~~~~~

- Changed ``_concurrently`` to use systemd and cgroups so that no processes
  escape the reaping (if systemd's available).
- Updated pre-commit hooks.


1.0.20250623
~~~~~~~~~~~~

- Updated pre-commit hooks.
- Dropped the rspack version requirement, it didn't like beta versions.
- Autodetermined the core-js version.
- Fixed the ``_concurrently`` utility.


1.0.20250610
~~~~~~~~~~~~

- Updated pre-commit hooks.
- Allowed using ``pull-db`` and friends with ``DATABASE_URL`` configuration
  values containing things not understood by the PostgreSQL commandline tools.

1.0.20250430
~~~~~~~~~~~~

- Added a ``env/`` prefix to environment remotes to avoid ambiguous arguments
  to git when checking out etc..


1.0.20250408
~~~~~~~~~~~~

- Fixed the README.


1.0.20250407
~~~~~~~~~~~~

- Always set the upstream when pushing git branches.
- Started recommending uv instead of pipx.
- Started requiring a minimum rspack version.
- Smaller bugfixes, pre-commit updates.


1.0.20241122.2
~~~~~~~~~~~~~~

- Switched to using biome for CSS.
- Added ``EMAIL_URL`` to all ``.env`` files created by the fablib.
- Updated the bundled hooks.
- Stopped autodetecting the newest available Python interpreter and instead
  take advantage of the fact that ``uv`` will download missing interpreters for
  us.
- Disabled ``experiments.css``, it's broken: https://github.com/web-infra-dev/rspack/issues/8027


1.0.20241002
~~~~~~~~~~~~

- Updated hooks. Added the djade Django template formatter.
- Run development server and debugpy interface with the ``debug`` task.


1.0.20240904
~~~~~~~~~~~~

- Added support for ``rspack.config.js`` out of the box.
- Added ``rspack.library.js`` to the list of automatically installed files when
  running the ``hook`` task.


1.0.20240706
~~~~~~~~~~~~

- Added support for pointing users to the Traduire instance when running the
  ``mm`` task.
- Updated hooks.


1.0.20240527
~~~~~~~~~~~~

- Switched to ``uv``. Install it using ``pipx install uv`` if you haven't done
  so already.


1.0.20240517.1
~~~~~~~~~~~~~~

- Improved the ``*.pyc`` deletion stage by skipping potentially big folders
  which should never contain those files.
- Skipped freezing more Python packaging libraries.


1.0.20240516.1
~~~~~~~~~~~~~~

- Added the missing biome configuration.

1.0.20240516
~~~~~~~~~~~~

- Prepared the webpack library for configuration schema changes in
  webpack-dev-server 5.
- Avoid the very annoying creation of dotfiles over and over.


1.0.20240116
~~~~~~~~~~~~

- Added Python 3.12 detection when rebuilding the local virtualenv.
- Changed the webpack dev server configuration to disable the compilation
  warnings overlay by default. Re-enabled SASS warnings from dependencies now
  that warnings are less annoying.
- Moved ``pull-db``, ``pull-media``, ``fetch`` and ``deploy`` into the ``NINE``
  group because they are really dependent upon our common setup there and do
  not work with cloud native apps.


1.0.20231030
~~~~~~~~~~~~

- Improved the error message when unable to fetch a remote ``.env`` file.
- Added a ``resolvePreactAsReact`` utility to the Webpack library.
- Replaced black with ruff format.
- Changed the ``requirements-to-freeze.txt`` sorting to be case insensitive.


1.0.20230919
~~~~~~~~~~~~

- Removed the Pylint refactoring warnings from the default ruff ruleset.
- Activated more ruff rules, removed the PyLint refactoring warnings, updated
  pre-commit hooks.

1.0.20230712
~~~~~~~~~~~~

- Updated the bundled pre-commit hooks, removed flake8-logging-format from the
  default configuration.

1.0.20230705
~~~~~~~~~~~~

- Removed the unused ``config.app``.
- Exposed all configuration values as ``FL_*`` environment values, for example
  ``FL_DOMAIN``.

1.0.20230630
~~~~~~~~~~~~

- Fixed the ``find`` command which deletes old ``static`` files.
- Updated the example Webpack configuration to work with the newest version of
  ``postcss-custom-media``.

1.0.20230622
~~~~~~~~~~~~

- Changed the JavaScript string extractor to strip trailing commas from
  argument lists.
- Switched to not deleting everything under ``static/`` when deploying, only
  delete old files.


1.0.20230531
~~~~~~~~~~~~

- Updated the pre-commit hooks. Started ignoring the invalid module names
  generated by Django's database migration framework.
- Changed ``nine-reinit-from`` to create more hardlinks when syncing media files.
- Switched to hatchling.


`1.0.20230411`_
~~~~~~~~~~~~~~~

.. _1.0.20230411: https://github.com/feinheit/fh-fablib/compare/1.0.20230303...1.0.20230411

- Switched the default tooling from flake8, isort etc. to ruff. Added a
  standard ``pyproject.toml`` file.
- Fixed the differentiation between local and remote command execution with or
  without a replaced environment and with or without a PTY.


`1.0.20230303`_
~~~~~~~~~~~~~~~

.. _1.0.20230303: https://github.com/feinheit/fh-fablib/compare/1.0.20230130...1.0.20230303

- Updated the pre-commit hooks.
- Quieted deprecation warnings in SASS dependencies by default. We know that
  divison will be going away in Dart Sass 2.0.
- Converted the ``update`` task to run things concurrently.


`1.0.20230130`_
~~~~~~~~~~~~~~~

.. _1.0.20230130: https://github.com/feinheit/fh-fablib/compare/1.0.20230116...1.0.20230130

- Replaced the ``include_www=False`` default argument to ``nine-alias-add`` and
  ``nine-alias-remove`` with a mandatory boolean argument.
- Added messages about updating the hostings overview.


`1.0.20230116`_
~~~~~~~~~~~~~~~

.. _1.0.20230116: https://github.com/feinheit/fh-fablib/compare/1.0.20221129...1.0.20230116

- Guarded against including the environment name in the aliases list.
- Customized the syslog identifier when adding systemd services.
- Pinned fabric to <2.7 for now.
- Stopped recommending ``importFrom`` when using ``postcss-custom-media``.


`1.0.20221129`_
~~~~~~~~~~~~~~~

.. _1.0.20221129: https://github.com/feinheit/fh-fablib/compare/1.0.20221102...1.0.20221129

- Fixed ``fl github`` to actually set ``origin`` (again).
- Added a ``--keep`` flag to ``fl upgrade`` if the virtualenv shouldn't be
  recreated unconditionally.
- Changed the Nine systemd user service to not use a template anymore. This
  allows customizing the service per vhost.


`1.0.20221102`_
~~~~~~~~~~~~~~~

.. _1.0.20221102: https://github.com/feinheit/fh-fablib/compare/1.0.20221024...1.0.20221102

- Changed the code to automatically determine the base.
- Changed ``fl.require`` to not only update its own version but also all dotfiles.
- Added Python 3.11 to the list of known interpreters.
- Removed the ``fl bitbucket`` task.


`1.0.20221024`_
~~~~~~~~~~~~~~~

.. _1.0.20221024: https://github.com/feinheit/fh-fablib/compare/1.0.20220824...1.0.20221024

- Started using the ``style-loader`` again in development since it properly
  supports source maps.
- Changed the asset rule to also handle MP3 and WAV files; made the regex case
  insensitive.
- Added a ``--recreate`` option to the ``fl nine-db-dotenv`` task.
- Added a ``noSplitting`` export to the Webpack library to easily disable the
  chunk splitting optimization. It may not be an optimization for projects
  using very little JavaScript.
- Stopped using pyinvoke's ``echo`` setting and opted to echo commands
  ourselves instead.


`1.0.20220824`_
~~~~~~~~~~~~~~~

.. _1.0.20220824: https://github.com/feinheit/fh-fablib/compare/1.0.20220823...1.0.20220824

- Added extra arguments to ``fl pull-db`` which are passed to the remote
  ``pg_dump`` command.


`1.0.20220823`_
~~~~~~~~~~~~~~~

.. _1.0.20220823: https://github.com/feinheit/fh-fablib/compare/1.0.20220615...1.0.20220823

- Added `flake8-bugbear <https://pypi.org/project/flake8-bugbear/>`__.
- Changed the ``output.assetModuleFilename`` configuration to do the right
  thing when encountering files outside Django's staticfiles.
- Updated the pre-commit hooks.
- Updated the password set by ``fl reset-pw`` with more iterations so that
  repeated ``fl pull-db`` invocations do not cause sign-outs when using Django
  4.0.


`1.0.20220615`_
~~~~~~~~~~~~~~~

.. _1.0.20220615: https://github.com/feinheit/fh-fablib/compare/1.0.20220411...1.0.20220615

- Tweaked the ``bumpversion.sh`` script to allow overriding the version from
  the commandline.
- Updated the pre-commit hooks installed by ``fl hook`` to enforce absolute
  imports and target a minimum of Django 4.0.
- Added a ``htmlPlugin`` utility to the Webpack library for scenarios where
  more control is required over the html-webpack-plugin configuration.
- Made the forwarding proxy optional in the ``devServer`` Webpack library
  utility.


`1.0.20220422.1`_
~~~~~~~~~~~~~~~

.. _1.0.20220422.1: https://github.com/feinheit/fh-fablib/compare/1.0.20220411...1.0.20220422.1

- Augmented ``fl nine-reinit-from`` to also support hosts with ``nine-manage-databases``.


`1.0.20220411`_
~~~~~~~~~~~~~~~

.. _1.0.20220411: https://github.com/feinheit/fh-fablib/compare/1.0.20220405...1.0.20220411

- Added a ``babelRule`` utility to the Webpack library.
- Added a ``_old_dev`` utility so that going back to the old way of running the
  webpack development server is easier.
- Switched to a declarative setup.
- Avoided installing fabric 2.7.0 since some combinations of fabric and
  paramiko etc. seem to be buggy.


`1.0.20220405`_
~~~~~~~~~~~~~~~

.. _1.0.20220405: https://github.com/feinheit/fh-fablib/compare/1.0.20220324...1.0.20220405

- Made ``dev`` use the new method of using the Webpack dev server as a proxy
  for the Django backend instead of having to listen on two ports and
  comunicating IP addresses. The new method transparently works when connecting
  to the development server from a different IP.
- Updated the pre-commit configuration.
- Updated the ESLint configuration to assume an automatic JSX runtime.
- Removed outdated configuration file examples.
- Added a Webpack library to the files installed by ``fl hook``.
- Started syncing the repository URL on servers when deploying.
- Removed the hook to sort ``.gitignore``, it made trouble with empty files.


`1.0.20220324`_
~~~~~~~~~~~~~~~

.. _1.0.20220324: https://github.com/feinheit/fh-fablib/compare/1.0.20220317...1.0.20220324

- Added updating of submodules to the deployment task.
- Updated the pre-commit configuration.


`1.0.20220317`_
~~~~~~~~~~~~~~~

.. _1.0.20220317: https://github.com/feinheit/fh-fablib/compare/1.0.20220315...1.0.20220317

- Added yet another missing babel plugin.
- Reversed the default order of ESLint and prettier. ESLint doesn't complain
  about missing prettier formatting, and prettier can cleanup the results of
  ``eslint --fix``.
- Added a ``reset-sq`` task for resetting all PostgreSQL sequences in a
  database.
- Added ``python3.10`` and removed ``python3.7`` and ``python3.6`` from the
  list of Python 3 exexecutables used when initializing projects locally.
- Started initializing submodules in the ``update`` task. Using submodules for
  libraries is still discouraged. We use them so rarely that people forget how
  to do this.


`1.0.20220315`_
~~~~~~~~~~~~~~~

.. _1.0.20220315: https://github.com/feinheit/fh-fablib/compare/1.0.20220311...1.0.20220315

- Added ``verbose: true`` to the ESLint hook configuration so that ESLint
  warnings are shown even if ESLint doesn't find any errors.
- Added a missing babel dependency.
- Added a hook to sort ``.gitignore``.
- Made ESLint automatically apply some fixes.
- Dropped a few legacy check methods; reimplement them in your own fabfile if
  you still need them (or better yet, move to pre-commit).
- Dropped the ``fmt`` task and all utilities. Use pre-commit instead.
- Updated our own pre-commit hooks.


`1.0.20220311`_
~~~~~~~~~~~~~~~

.. _1.0.20220311: https://github.com/feinheit/fh-fablib/compare/1.0.20220211...1.0.20220311

- Changed ``pull-db`` to create a local ``.env`` if it does not exist already.
- Restored the automatic installation of the pre-commit hook.
- Extended ``hook`` with a ``--force`` argument to allow overwriting
  pre-existing files in the project.
- Added ``.editorconfig`` and ``.eslintrc.js`` defaults to ``hook``. Updated
  the ``pre-commit`` configuration.


`1.0.20220211`_
~~~~~~~~~~~~~~~

.. _1.0.20220211: https://github.com/feinheit/fh-fablib/compare/1.0.20220126...1.0.20220211

- Better defaults in the ``.env``: Add ``.localhost`` to the local
  ``ALLOWED_HOSTS`` setting.
- Generate the standard ``SECURE_SSL_*`` settings instead of
  ``CANONICAL_DOMAIN*``.
- Changed force pushes to use ``--force-with-lease``.


`1.0.20220126`_
~~~~~~~~~~~~~~~

.. _1.0.20220126: https://github.com/feinheit/fh-fablib/compare/1.0.20211201...1.0.20220126

- Changed ``systemctl`` invocations to use the ``--now`` switch to immediately
  enable or disable services.
- Added a ``--python3`` argument to ``nine-venv`` which allows overriding the
  Python executable.
- Stop wrapping long lines in pofiles.


`1.0.20211201`_
~~~~~~~~~~~~~~~

- Changed ``fl mm`` to disable ESLint on the generated ``strings.js`` file.
- Added ``*jsx`` files to the gettext extractor.
- Tweaked the pre-commit configuration.


`1.0.20211124`_
~~~~~~~~~~~~~~~

- Changed ``fl check`` to build on ``pre-commit`` instead.


`1.0.20211029`_
~~~~~~~~~~~~~~~

- Added a configuration flag to always use force pushes for select
  environments.


`1.0.20210928`_
~~~~~~~~~~~~~~~

- Added auto-updating of ``fl.require`` statements in projects.


`1.0.20210927`_
~~~~~~~~~~~~~~~

- Added ``pyupgrade`` invocations to ``fl fmt``.
- Changed all ``_fmt_*`` utilities to not stop on errors.


`1.0.20210923`_
~~~~~~~~~~~~~~~

- Fixed the ``djlint`` invocation to actually reformat files.


`1.0.20210922`_
~~~~~~~~~~~~~~~

- Added ``.feinheit.dev`` to the list of ``ALLOWED_HOSTS`` in
  ``nine-db-dotenv``.
- Added ``build`` to the list of ignores.
- Added ``djlint`` invocations to ``fl fmt``.
- Added a ``--clobber`` argument to ``fl local``.


`1.0.20210818`_
~~~~~~~~~~~~~~~

- Fixed the final newline behavior of ``fl mm``'s string extraction.


`1.0.20210816`_
~~~~~~~~~~~~~~~

- Changed the ``pkg-resources``-exclusion in ``fl freeze`` to also match
  ``pkg_resources``.
- Added a ``--language`` flag to ``fl mm`` which is especially useful when
  adding a new language.
- Integrated the gettext string extraction script into ``fl mm``.


`1.0.20210721`_
~~~~~~~~~~~~~~~

- Switch from ``npx`` to ``yarn run``.
- Changed the ``update`` task to not fail when running migrations fails. This
  allows ``fl update pull-db`` to continue.
- Added ``dist`` to the list of folders to skip when running ``makemessages``.


`1.0.20210705`_
~~~~~~~~~~~~~~~

- Added ``--force`` to ``fl deploy`` to make ``git push`` use a force-push.
  This is especially useful to deploy e.g. staging branches which are rewound
  often.
- Added a ``SENTRY_ENVIRONMENT=`` entry to generated ``.env`` files.


`1.0.20210506`_
~~~~~~~~~~~~~~~

- Added a ``pull_media`` task.
- Dropped ``--spec`` arguments from ``pipx run`` invocations. The temporary
  virtual environments will be cached for a maximum of 14 days anyway, so they
  should always be recent enough.


`1.0.20210424`_
~~~~~~~~~~~~~~~

- Added an info message when the fh-fablib version is newer than the required
  version (so that projects' fabfiles are updated more often).


`1.0.20210423`_
~~~~~~~~~~~~~~~

- Changed ``_deploy_django`` (and therefore the default deployment) to use hard
  resets to update the code on the server instead of ff-only merges, but add an
  additional check for uncommitted changes right before resetting as a safety
  measure.


`1.0.20210202`_
~~~~~~~~~~~~~~~

- Added ``config.environment`` holding the name of the active
  environment or ``"default"``.


`1.0.20210127`_
~~~~~~~~~~~~~~~

- Restructured ``fl deploy`` into more building blocks so that
  overriding aspects of the deployment is less work.


`1.0.20210125`_
~~~~~~~~~~~~~~~

- Added ``fl nine-reinit-from``.
- Changed the configuration method for multiple environments.


`1.0.20201226`_
~~~~~~~~~~~~~~~

- Fixed the large files check to skip removed files.
- Changed the large files check to report file sizes in kilobytes.


`1.0.20201223`_
~~~~~~~~~~~~~~~

- Added a check for large files to ``fl check``.


`1.0.20201221`_
~~~~~~~~~~~~~~~

- Added ``fl hook`` to replace the git pre-commit hook.
- Corrected and updated the examples in the README.
- Changed ``fl github`` to terminate  with a better error message when
  the ``origin`` remote is already setup.


`1.0.20201215`_
~~~~~~~~~~~~~~~

- Fixed ``nine-disable`` to backup and drop the database for real.
- Promoted ``_reset_passwords`` to ``reset-pw``.
- Removed the explicit activation of pip's 2020 resolver from pip
  invocations, it is the default now.
- Added ``nine-restart`` to restart the application server.
- Started executing nodejs binaries using ``npx``.
- Avoided pip 20.3.2 because it downloads too many packages.
- Added a ``--fast`` switch to ``deploy`` which skips Webpack.


`1.0.20201110`_
~~~~~~~~~~~~~~~

- Allowed setting the ``environments`` config key to produce nicer error
  messages when forgetting to set an environment with which to interact.


`1.0.20201029`_
~~~~~~~~~~~~~~~

- Started using pip's 2020 resolver when upgrading the virtualenv.
- Started terminating deploys when there are uncommitted changes on
  the server.


`1.0.20201005`_
~~~~~~~~~~~~~~~

- Started sourcing ``.profile`` again when running psql admin commands
  on the server.
- Fixed many problems with obviously untested ``nine-*`` tasks.


`1.0.20201004`_
~~~~~~~~~~~~~~~

- Added ``github`` to create a repo on GitHub using the `GitHub CLI
  <https://cli.github.com/>__` and immediately push the code there.
- Fixed uses of ``input()`` which somehow didn't work like they were
  supposed to at all.


`1.0.20200924`_
~~~~~~~~~~~~~~~

- Renamed the entrypoint from ``fab`` to ``fl``.
- Switched from running ``pip`` directly to the recommended ``python -m
  pip`` everywhere.
- Avoided starting too many processes by executing binaries in
  ``node_modules/.bin`` directly instead of going through ``yarn run``.


`1.0.20200916`_
~~~~~~~~~~~~~~~

- Made ``nine-venv`` recreate the virtualenv from scratch.
- Made ``local`` recreate ``node_modules`` and the virtualenv from
  scratch.


`1.0.20200915`_
~~~~~~~~~~~~~~~

- Fixed ``nine-alias-remove`` to actually remove the second subdomain.
- Added a ``--include-www`` option to ``nine-alias-add`` and
  ``nine-alias-remove``. The ``www.`` subdomain isn't added or removed
  by default anymore.


`1.0.20200907`_
~~~~~~~~~~~~~~~

- Removed the redundant ``--trailing-comma es5`` argument to prettier,
  it is the default.
- Splitted ``_fmt_pipx_cmds`` into ``_fmt_isort`` and ``_fmt_black``.
- Reordered ``fmt`` to run Python tasks first, as ``check`` does.
- Extracted the branch check into its own ``_check_branch`` function.
- Changed ``nine-venv`` to prefer pyenv shims instead of the potentially
  outdated system-provided python3 binary.


`1.0.20200901`_
~~~~~~~~~~~~~~~

- Added our own ``entry_points`` so that the ``--include-deps`` argument
  to ``pipx`` isn't necessary anymore.
- Removed an unnecessary ``# noqa``.
- Stopped running ``flake8`` when formatting code.


`1.0.20200827`_
~~~~~~~~~~~~~~~

- Added the ``--stable`` switch to ``upgrade`` to only install stable
  Python packages, no alpha, beta or rc versions.
- Disabled shortflags to ``dev``.
- Changed the default ``fmt`` implementation to run isort, black and
  flake8 via `pipx <https://pipxproject.github.io/pipx/>`__. It is
  recommended you remove ``isort`` configuration from your project.
- Added default options when running prettier so that prettier
  configuration may be dropped from package.json (ES5 commas, no
  semicolons where not necessary).
- Changed ``check`` to run flake8 using pipx too.
- Inlined the ``dev`` and ``prod`` npm scripts.


`1.0.20200825`_
~~~~~~~~~~~~~~~

- Added a multi-env example to the README.
- Switched to running all commands with ``echo`` and ``pty`` and without
  ``replace_env``.
- Activated rsync stats instead of succeeding silently or filling the
  screen several times with spam when deploying.


`1.0.20200824`_
~~~~~~~~~~~~~~~

- Changed ``nine-db-dotenv`` to terminate when ``.env`` already exists
  on the server.


`1.0.20200822`_
~~~~~~~~~~~~~~~

- Completely changed the structure of this library. Rebuilt the library
  on top of Fabric>2. Dropped old stuff and renamed everything.
- Switched to a date-based versioning scheme, which does NOT follow
  semver.

.. _1.0.20200822: https://github.com/feinheit/fh-fablib/commit/6fd0b89bcd8c0ce
.. _1.0.20200824: https://github.com/feinheit/fh-fablib/compare/1.0.20200822...1.0.20200824
.. _1.0.20200825: https://github.com/feinheit/fh-fablib/compare/1.0.20200824...1.0.20200825
.. _1.0.20200827: https://github.com/feinheit/fh-fablib/compare/1.0.20200825...1.0.20200827
.. _1.0.20200901: https://github.com/feinheit/fh-fablib/compare/1.0.20200827...1.0.20200901
.. _1.0.20200907: https://github.com/feinheit/fh-fablib/compare/1.0.20200901...1.0.20200907
.. _1.0.20200915: https://github.com/feinheit/fh-fablib/compare/1.0.20200907...1.0.20200915
.. _1.0.20200916: https://github.com/feinheit/fh-fablib/compare/1.0.20200915...1.0.20200916
.. _1.0.20200924: https://github.com/feinheit/fh-fablib/compare/1.0.20200915...1.0.20200924
.. _1.0.20201004: https://github.com/feinheit/fh-fablib/compare/1.0.20200924...1.0.20201004
.. _1.0.20201005: https://github.com/feinheit/fh-fablib/compare/1.0.20201004...1.0.20201005
.. _1.0.20201029: https://github.com/feinheit/fh-fablib/compare/1.0.20201005...1.0.20201029
.. _1.0.20201110: https://github.com/feinheit/fh-fablib/compare/1.0.20201029...1.0.20201110
.. _1.0.20201215: https://github.com/feinheit/fh-fablib/compare/1.0.20201110...1.0.20201215
.. _1.0.20201221: https://github.com/feinheit/fh-fablib/compare/1.0.20201215...1.0.20201221
.. _1.0.20201223: https://github.com/feinheit/fh-fablib/compare/1.0.20201221...1.0.20201223
.. _1.0.20201226: https://github.com/feinheit/fh-fablib/compare/1.0.20201223...1.0.20201226
.. _1.0.20210125: https://github.com/feinheit/fh-fablib/compare/1.0.20201226...1.0.20210125
.. _1.0.20210127: https://github.com/feinheit/fh-fablib/compare/1.0.20210125...1.0.20210127
.. _1.0.20210202: https://github.com/feinheit/fh-fablib/compare/1.0.20210127...1.0.20210202
.. _1.0.20210423: https://github.com/feinheit/fh-fablib/compare/1.0.20210202...1.0.20210423
.. _1.0.20210424: https://github.com/feinheit/fh-fablib/compare/1.0.20210423...1.0.20210424
.. _1.0.20210506: https://github.com/feinheit/fh-fablib/compare/1.0.20210424...1.0.20210506
.. _1.0.20210705: https://github.com/feinheit/fh-fablib/compare/1.0.20210506...1.0.20210705
.. _1.0.20210721: https://github.com/feinheit/fh-fablib/compare/1.0.20210705...1.0.20210721
.. _1.0.20210816: https://github.com/feinheit/fh-fablib/compare/1.0.20210721...1.0.20210816
.. _1.0.20210818: https://github.com/feinheit/fh-fablib/compare/1.0.20210816...1.0.20210818
.. _1.0.20210922: https://github.com/feinheit/fh-fablib/compare/1.0.20210818...1.0.20210922
.. _1.0.20210923: https://github.com/feinheit/fh-fablib/compare/1.0.20210822...1.0.20210923
.. _1.0.20210927: https://github.com/feinheit/fh-fablib/compare/1.0.20210923...1.0.20210927
.. _1.0.20210928: https://github.com/feinheit/fh-fablib/compare/1.0.20210927...1.0.20210928
.. _1.0.20211029: https://github.com/feinheit/fh-fablib/compare/1.0.20210928...1.0.20211029
.. _1.0.20211124: https://github.com/feinheit/fh-fablib/compare/1.0.20211029...1.0.20211124
.. _1.0.20211201: https://github.com/feinheit/fh-fablib/compare/1.0.20211124...1.0.20211201
