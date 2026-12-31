import placeholder from "@/assets/placeholder.jpg"
import type { SiteConfig } from "@/lib/types"

export const SITE: SiteConfig = {
  repo: "https://github.com/suchi-pragya/repotainer",
  title: "Repotainer",
  description: "Set up a reproducible development environment from the files already in your project.",
  image: placeholder,
  imageAlt: "Repotainer preview image",
  contentType: "website",
  author: "Suchi Pragya",
  authorUrl: "https://suchipragya.dev",
  lang: "en",
}

/** Shown on the supported-tools page. Backticks mark code. */
export const SUPPORTED_TOOLS = [
  {
    name: "Python",
    evidence: [
      "`pyproject.toml`",
      "`requirements.txt`",
      "`setup.py`",
      "`.python-version`",
      "`uv.lock`",
      "`poetry.lock`",
    ],
  },
  { name: "uv", evidence: ["`uv.lock`"] },
  { name: "Poetry", evidence: ["`poetry.lock`", "`[tool.poetry]` in `pyproject.toml`"] },
  { name: "Node.js", evidence: ["`package.json`", "`.nvmrc`", "`.node-version`"] },
  { name: "pnpm", evidence: ["`pnpm-lock.yaml`", "`pnpm-workspace.yaml`", "pnpm settings in `package.json`"] },
  { name: "Yarn", evidence: ["`yarn.lock`", "`.yarnrc.yml`", "Yarn settings in `package.json`"] },
  {
    name: "Bun",
    evidence: ["`bun.lock`", "`bun.lockb`", "`bunfig.toml`", "`.bun-version`", "Bun settings in `package.json`"],
  },
  { name: "Go", evidence: ["`go.mod`", "`go.work`", "`.go-version`"] },
  { name: "Rust", evidence: ["`Cargo.toml`", "`rust-toolchain.toml`"] },
  { name: "Java", evidence: ["`pom.xml`", "Gradle files", "`.java-version`", "`.sdkmanrc`"] },
  { name: "Maven", evidence: ["`pom.xml`", "`maven-wrapper.properties`", "`.sdkmanrc`"] },
  {
    name: "Gradle",
    evidence: ["`build.gradle`", "`settings.gradle`", "`gradle-wrapper.properties`", "`.sdkmanrc`"],
  },
  { name: ".NET", evidence: ["`.csproj`", "`.fsproj`", "`.vbproj`", "`global.json`", "`Directory.Build.props`"] },
]
