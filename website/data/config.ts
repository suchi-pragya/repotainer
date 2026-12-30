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

/** Shown on the supported-tools page. List version sources from highest priority to lowest. */
export const SUPPORTED_TOOLS = [
  {
    name: "Python",
    evidence: ["pyproject.toml", ".python-version", "uv.lock", "poetry.lock"],
    versions: ["requires-python or Poetry’s python constraint", ".python-version"],
  },
  { name: "uv", evidence: ["uv.lock"], versions: [] },
  { name: "Poetry", evidence: ["poetry.lock", "[tool.poetry] in pyproject.toml"], versions: [] },
  {
    name: "Node.js",
    evidence: ["package.json", ".nvmrc", ".node-version"],
    versions: [".nvmrc, .node-version, or devEngines.runtime", "engines.node"],
  },
  {
    name: "pnpm",
    evidence: ["pnpm-lock.yaml", "pnpm-workspace.yaml", "pnpm settings in package.json"],
    versions: ["devEngines.packageManager", "packageManager", "engines.pnpm"],
  },
]
