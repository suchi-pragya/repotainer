# Rust tool rule

- **Date:** 2026-12-31
- **Status:** Rust support was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects Rust projects and requests Rust from Mise, using the toolchain or version the project declares. The rule uses the shared [tool version contract](tool-version-rules.md). It keeps no list of Rust releases or editions. [Rule](../../src/repotainer/detection/rules/rust.py)

The `components`, `targets`, `profile`, and `path` keys of `rust-toolchain.toml`, the older `rust-toolchain` file without an extension, the `edition` field, `clippy.toml`, `.tool-versions`, and system libraries that a crate links to are out of scope.

## Evidence and precedence

A regular file named `Cargo.toml` or `rust-toolchain.toml` establishes Rust presence, even if it declares no version.

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `toolchain.channel` in `rust-toolchain.toml` | The toolchain rustup uses in that directory. [Overrides](https://rust-lang.github.io/rustup/overrides.html) |
| 2 | `package.rust-version` or `workspace.package.rust-version` in `Cargo.toml` | The oldest Rust version the package supports. [Rust version](https://doc.rust-lang.org/cargo/reference/rust-version.html) |

The resolver combines every supported declaration first and uses the tiers only if nothing satisfies all of them. Tier 2 declarations are all minimums, so they never conflict with each other, and the highest one wins.

`rust-toolchain.toml` ranks first because it is the project's explicit choice, and rustup already uses it wherever the project is built. Cargo refuses to build a package whose `rust-version` is newer than the toolchain. A project that builds today and has such a disagreement therefore has it in a package that its toolchain does not build, such as a separate example.

This is the reverse of the [Go rule](go-tool-rule.md#evidence-and-precedence), where the `go` command does not read the version file.

## Extraction

All values are read as TOML strings. A `rust-version` that is not a string is ignored. A member that sets `rust-version.workspace = true` declares nothing itself, because the value is read from the workspace manifest.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| `channel` | `1.90`, `1.90.0`, `stable`, `beta`, `nightly`, `nightly-2026-12-01` | Dated `stable` and `beta`, prereleases such as `1.90.0-beta.2`, and names with a host, such as `stable-x86_64-unknown-linux-gnu` |
| `rust-version` | `1`, `1.85`, `1.85.1` | None. Cargo accepts only bare version numbers |

Unsupported and invalid values each produce a warning, and the remaining declarations still count. The supported channels are the ones that the Mise documentation lists. [Mise Rust](https://mise.jdx.dev/lang/rust.html)

## Request selection

Selection is offline. A channel or toolchain version is requested as written. Otherwise the request is the highest minimum, as written.

| Evidence | Request |
| --- | --- |
| `Cargo.toml` without a version | `latest` |
| `rust-version = "1.85"` | `1.85` |
| `rust-version` `1.80` in one package, `1.85` in another | `1.85` |
| `channel = "1.90.0"`, `rust-version = "1.85"` | `1.90.0` |
| `channel = "stable"`, `rust-version = "1.85"` | `stable` |
| `channel = "nightly-2026-12-01"` | `nightly-2026-12-01` |
| `channel = "1.80.0"`, `rust-version = "1.85"` | `1.80.0`, with a warning that `rust-version` was set aside |

Mise resolves `1.85` to the newest patch release in that line. A partial toolchain version is assumed to reach a minimum inside its line, and a named channel is assumed to reach any minimum. An old dated nightly can break that assumption, and Cargo then reports it.

`validate_request` accepts `latest`, one to three numeric components, and the supported channel names.

### Why not request the newest Rust

A minimum also allows newer releases. As with [Go](go-tool-rule.md#why-not-request-the-newest-go), requesting the declared version keeps the environment from changing with every Rust release. It also tests the version the project promises to support.

## Trade-offs

- A library that supports old Rust versions gets an old Rust. A `rust-toolchain.toml` file avoids this.
- Mise sets `RUSTUP_TOOLCHAIN`, which rustup ranks above `rust-toolchain.toml`. Rustup then ignores the whole file, so its extra `components` and `targets` are not installed. The project needs `rustup component add` or `rustup target add`, or Mise's `components` and `targets` options. Clippy and rustfmt are installed by default.
- For the same reason, one toolchain applies to the whole container. Two `rust-toolchain.toml` files that disagree need a decision, and an unattended run exits with status `2`.
- A nested example with a high `rust-version` raises the version for the whole scan if no toolchain file is present.
- A project that has only the older `rust-toolchain` file is detected through `Cargo.toml`, but its toolchain is not read.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `9ca446f1`, using the local project environment on Linux.

- The full suite ran 166 tests, with the Windows junction test skipped on Linux. All others passed. [Rust tests](../../tests/tools/test_rust.py) cover extraction, formats, request selection, precedence, and the generated `mise.toml` through the normal CLI.
- Repotainer generated setups for four sample projects, and the Dev Containers CLI 0.93.0 built and started each one with Docker 29.10.1. A workspace with `rust-version = "1.85"` gave Rust 1.85.1. A `1.90.0` channel over `rust-version = "1.80"` gave 1.90.0. A project without a version gave 1.101.0, the newest release that day. The channel `nightly-2026-12-01` gave that nightly.
- In each container, `cargo build`, `cargo run`, `cargo test`, `cargo clippy`, and `cargo fmt --check` passed, with dependencies downloaded from crates.io. The workspace used the `serde` derive macro. The base image already contains the linker that Rust needs, so the shared Dockerfile did not change.
- Dry runs confirmed that a `1.80.0` channel sets aside `rust-version = "1.85"` with a warning, and that two different toolchain files stop an unattended run with exit status `2`.
- Mise 2026.12.22 resolved `1.80` to 1.80.1 and installed `nightly`. It could not install `beta-2026-12-01` or `stable-2026-12-10`, because rustup found no release for those dates. Installing `stable` and `beta` was not tested.
- With Rust 1.80.1, Cargo refused a package whose `rust-version` was `1.85`. Cargo 1.90.0 also rejected operators, a `v` prefix, wildcards, leading zeros, four components, and a `-nightly` suffix in `rust-version`.
- With a `rust-toolchain.toml` that listed the `rust-src` component and the `wasm32-unknown-unknown` target, neither was installed, and a build for that target failed.
- A sample that uses all seven supported tools built in two fresh Dev Containers. Each tool ran with the expected version. An earlier attempt failed during setup because a DNS lookup failed while Mise was downloading Rust.
- Dry runs before and after the Rust change gave the same output for 13 samples without Rust files and for the Repotainer repository. Three projects that contain Rust and other tools gained only the Rust lines.
- Dry runs on shallow clones of four public projects gave `1.97.0` for hyperfine, `1.96` for ripgrep, `1.89.0` for just, and `latest` for rtoml. These match their manifests. Their Dev Containers were not built.
- The website built, and the Supported tools page lists Rust.

The containers were not opened in VS Code.
