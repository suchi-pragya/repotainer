# Repotainer

[![Website](https://img.shields.io/badge/repotainer-website-2563eb?style=for-the-badge)](https://repotainer.suchipragya.dev/)
[![PyPI version](https://img.shields.io/pypi/v/repotainer?style=for-the-badge)](https://pypi.org/project/repotainer/)
[![MIT license](https://img.shields.io/badge/license-MIT-green?style=for-the-badge)](https://github.com/suchi-pragya/repotainer/blob/main/LICENSE)

**From cloned to ready to code.** Repotainer reads the files already in your project and writes the development environment they describe.

[Website](https://repotainer.suchipragya.dev/) · [Documentation](https://repotainer.suchipragya.dev/docs)

## What it does

Most projects already say which tools they need, in lockfiles, version files, and project settings. Take a project with these three files:

| File | What it says |
| --- | --- |
| `pyproject.toml` | `requires-python = ">=3.12"` |
| `.python-version` | `3.13` |
| `uv.lock` | The project uses uv |

Repotainer picks a Python version that both files accept and writes this `mise.toml`:

```toml
[tools]
python = "3.13"
uv = "latest"
```

It also writes a `.devcontainer/` directory that installs those tools in a container. Commit the files, and the next person can open the project without running Repotainer.

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) to run Repotainer. To open the result, you need [Docker](https://docs.docker.com/get-docker/) and [VS Code](https://code.visualstudio.com/download) with the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers).

1. In your project directory, preview the files. Nothing is saved.

    ```bash
    uvx repotainer --dry-run
    ```

2. Write them.

    ```bash
    uvx repotainer
    ```

3. Start Docker, open the project in VS Code, and choose **Dev Containers: Reopen in Container** from the Command Palette.

To use another directory, pass its path, such as `uvx repotainer ./my-project`.

## What to expect

- **It asks before replacing files.** If you already have a `mise.toml` or one of the `.devcontainer/` files it writes, the default answer keeps yours.
- **It asks when your files disagree.** If two equally important files need different versions, you choose.
- **It can add AI agents.** If your project has files such as `AGENTS.md` or `.claude/`, you can choose which command-line agents to install.
- **It only reads your project.** Scanning happens on your computer, and nothing in the project is run.
- **It sets up tools, not your application.** Installing dependencies and starting services stay with you.

## Supported tools

Repotainer detects Python, uv, Poetry, Node.js, pnpm, Yarn, Bun, Go, Rust, Java, Maven, Gradle, and .NET. The [supported tools](https://repotainer.suchipragya.dev/docs/reference/supported-tools) page lists the files it looks for.

## Contributing

Report bugs and suggest tools in [GitHub issues](https://github.com/suchi-pragya/repotainer/issues). To work on the code, start with the [development guide](https://github.com/suchi-pragya/repotainer/blob/main/docs/development.md).

Repotainer is available under the [MIT license](https://github.com/suchi-pragya/repotainer/blob/main/LICENSE).

Built with ❤️ by [@suchi-pragya](https://github.com/suchi-pragya).
