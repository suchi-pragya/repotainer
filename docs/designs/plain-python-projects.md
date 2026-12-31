# Plain Python projects

- **Date:** 2026-12-31
- **Status:** Support for `requirements.txt` and `setup.py` was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects Python from `requirements.txt` and `setup.py`. Before this change it needed uv, Poetry, or a stated Python version, so many projects that use only pip got nothing. The rule extends the Python part of the [tool version rules](tool-version-rules.md). [Python rule](../../src/repotainer/detection/rules/python.py) · [Script reader](../../src/repotainer/detection/rules/setup_script.py)

Other names such as `requirements-dev.txt`, `requirements.in`, `setup.cfg`, `Pipfile`, and `environment.yml`, a `pyproject.toml` without a Python version, `.py` files, and dependency installation are out of scope.

## Evidence and precedence

A regular file named `requirements.txt` or `setup.py` anywhere in the scan establishes Python. `requirements.txt` is never opened, because it lists packages and not the Python version.

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `project.requires-python` and Poetry's `python` constraint in `pyproject.toml`, and `python_requires` in `setup.py` | The Python versions that the project supports. |
| 2 | `.python-version` | The Python that a version manager selects. |

`python_requires` shares tier 1 because it has the same meaning as `requires-python`. When one project states both and they differ, setuptools used the `setup.py` value in the container test below, so ranking `pyproject.toml` higher would install a Python that pip then refuses. A difference that no version satisfies needs a decision.

## Read `setup.py` without running it

`setup.py` is a program. Repotainer parses it with Python's `ast` module, which does not execute it.

- The value is the `python_requires` argument of a call to `setup()` or to an attribute named `setup`, such as `setuptools.setup()`.
- A string counts, including adjacent strings that Python joins. A name counts when the script sets it once, at the top level, to a string.
- Any other expression stays as written and produces a warning. Python is then taken from another declaration or is `latest`.
- Several calls with different values declare nothing, because a condition chooses between them.
- A script that does not parse, such as one for Python 2, still establishes Python but declares no version and gives no warning.

The formats are those of `requires-python`.

| Evidence | Request |
| --- | --- |
| `requirements.txt` alone | `python = "latest"` |
| `python_requires=">=3.10"` | `python = "3.10"` |
| `python_requires=">=3.10,<3.14"`, `.python-version` `3.12` | `python = "3.12"` |
| `requires-python` `>=3.13`, `python_requires="<3.12"` | A decision. An unattended run exits with status `2` |

## Trade-offs

- A `requirements.txt` for documentation or a helper script adds Python to a project written in another language. That matches how nested files work for other tools.
- `latest` can be too new for old pinned packages. A `.python-version` file fixes it.
- Repotainer installs Python and leaves `pip install` to the developer.

## Alternatives considered

- **Run `setup.py` to ask for the version.** This executes the project's code.
- **Search the script with a text pattern.** This also finds comments and other calls.
- **Use the Python version in a pip-compile header.** It records where the file was generated and not what the project supports. One of 41 repositories with a `requirements.txt` had such a header.
- **Count `.py` files.** In a random sample of 150 public repositories, 19 had `.py` files but no Python project file that this change reads. Six of those were mainly Python. The others had helper scripts, tests, or samples.

## Implementation verification

Verified on 2026-12-31 in an uncommitted working tree based on `47f4770b`, using the local project environment on Linux.

- The full suite ran 222 tests, with the Windows junction test skipped on Linux. All others passed. [Python tests](../../tests/tools/test_python.py) cover presence, script reading, precedence, conflicts, and that the script is never run.
- Repotainer generated setups for four sample projects, and the Dev Containers CLI 0.93.0 built and started each one.

| Sample | Python | Check |
| --- | --- | --- |
| `requirements.txt` only | 3.15.3, the newest that day | pip installed the packages and the program imported them |
| `setup.py` range from a variable, `.python-version` `3.12` | 3.12.16 | pip installed the project and its command ran |
| `setup.py` and `pyproject.toml` with overlapping ranges | 3.12.16 | pip installed the project |
| Node.js project with a nested `requirements.txt` | 3.15.3 | Node.js and Python ran, and pip installed the packages |

- The third sample first had ranges that do not overlap, and `pyproject.toml` ranked higher. pip refused to install the project because the package carried the `setup.py` range. That result led to the shared tier.
- Dry runs on 310 public repositories, without running their code, found Python in 35 more. Five of those got a version from `setup.py`. No other request changed.
- The website built, and the Supported tools page lists both files.
- After the change moved onto `ed87a64d`, which added AI agent selection, the full suite ran 239 tests with the same one skipped, and the website built again. The containers and the public repository runs were not repeated.

The containers were not opened in VS Code.
