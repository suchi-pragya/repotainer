# Repotainer

**From cloned to ready to code.** Repotainer turns an existing project into a reproducible development environment you can review and share.

[Visit the Repotainer website](https://repotainer.suchipragya.dev/)

## Quick start

1. **Run the CLI.** Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run this from your project directory:

   ```bash
   uvx repotainer
   ```

2. **Review the setup.** Choose a version if prompted and approve any files you want to replace. To preview the proposed files without writing them, run:

   ```bash
   uvx repotainer --dry-run
   ```

3. **Open the project.** Start Docker, open the project in VS Code with the Dev Containers extension installed, and choose **Dev Containers: Reopen in Container** from the Command Palette.

The initial PyPI release (`0.0.1`) only prints a greeting. To try scaffolding from the current source, run `uvx --from git+https://github.com/suchi-pragya/repotainer.git repotainer`.

Pass a path to work on another directory, for example `uvx repotainer ./my-project`.

## Supported tools

| Tool | What Repotainer detects |
| --- | --- |
| Python | Version requirements and pins |
| uv | `uv.lock` files |
| Poetry | Poetry configuration in `pyproject.toml` |

Repotainer uses this evidence to recommend Python and uv versions. It creates a `.devcontainer/` directory with a configuration file, Dockerfile, and setup script, plus a root `mise.toml` for the project's tools.

## Development

From a development checkout, run `uv sync --locked` and `uv run repotainer --help`. See the [development guide](https://github.com/suchi-pragya/repotainer/blob/main/docs/development.md) and [design index](https://github.com/suchi-pragya/repotainer/blob/main/docs/designs/SITEMAP.md).
