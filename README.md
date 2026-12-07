# Repotainer

[![Website](https://img.shields.io/badge/repotainer-website-2563eb?style=for-the-badge)](https://repotainer.suchipragya.dev/)
[![PyPI version](https://img.shields.io/pypi/v/repotainer?style=for-the-badge)](https://pypi.org/project/repotainer/)
[![MIT license](https://img.shields.io/badge/license-MIT-green?style=for-the-badge)](https://github.com/suchi-pragya/repotainer/blob/main/LICENSE)

**From cloned to ready to code.** Turn an existing project into a reproducible development environment.

[Visit the Repotainer website →](https://repotainer.suchipragya.dev/)

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/) to run Repotainer
- [Docker](https://docs.docker.com/get-docker/) to run the container
- [VS Code](https://code.visualstudio.com/download) with the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers) to open it

## Quick start

Preview the proposed files from your project directory:

```bash
uvx repotainer --dry-run
```

Generate the setup when you’re ready:

```bash
uvx repotainer
```

To target another directory, pass its path, for example `uvx repotainer ./my-project`. Then start Docker and choose **Dev Containers: Reopen in Container** in VS Code.

Built with ❤️ by [@suchi-pragya](https://github.com/suchi-pragya).
