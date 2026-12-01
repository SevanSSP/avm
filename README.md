# AVM

[![Tests](https://github.com/SevanSSP/avm/actions/workflows/test.yml/badge.svg?branch=master)](https://github.com/SevanSSP/avm/actions/workflows/test.yml)
[![Publish](https://github.com/SevanSSP/avm/actions/workflows/publish.yml/badge.svg)](https://github.com/SevanSSP/avm/actions/workflows/publish.yml)

## Description
Python package for reading DNV's Application Version Manager.

* List installed applications
* See which application version is marked as default
* Get the path to an application's executable or installation folder
* Find the latest installed version, optionally below a given version

It parses the Application Version Manager's `ApplicationVersions.xml`, by default the one under `%APPDATA%\DNV` (or
`%APPDATA%\DNVGL`). Python 3.11 or newer; no dependencies.

## Installation
The package is published to Sevan DWT's package index on RepoForge (not PyPI: the `avm` on PyPI is a different
package). In a uv project:

```toml
[project]
dependencies = ["avm>=1.3,<2"]

[[tool.uv.index]]
name = "repoforge"
url = "https://api.repoforge.io/EYvhW6SyL/"
explicit = true
authenticate = "always"

[tool.uv.sources]
avm = { index = "repoforge" }
```

## Usage
### Import package

```python
import avm
```

Get the executable path of the 'wadam' application. Default version.

```python
from avm import exe_path

path = exe_path("wadam")
```

Get the executable path of version 9.4.3 of the 'wadam' application.

```python
from avm import exe_path

path = exe_path("wadam", version="9.4.3")
```

The path is returned in double quotes, ready for a command line. `None` means the application, the version or the
executable isn't there.

Get the latest installed version, or the latest below a version.

```python
from avm import latest_version

latest_version("wadam")  # e.g. "9.5.3"
latest_version("wadam", below="9.5")  # e.g. "9.4.9"
```

### Command Line Interface (CLI)
List details about the applications and versions registered in Application Version Manager.

Only default application versions.

```bash
avm-list
```

All versions

```bash
avm-list --all-versions
```

Toggle logger level so that debug-level info is piped to console.

```bash
avm-list --all-versions --logging-level debug
```

## Development

```bash
uv sync
uv run pytest --cov=avm
uv tool install pre-commit   # once per machine
pre-commit install           # ruff, ruff format, gitleaks and file checks on every commit
```

Releases are made by hand: a PR bumps `version` in `pyproject.toml`, then a GitHub release `vX.Y.Z` is published
(marked as a pre-release for aN/bN/rcN versions). The publish workflow runs the tests on every supported Python
and publishes to RepoForge.
