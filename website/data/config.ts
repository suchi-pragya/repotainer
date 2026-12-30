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

export const SUPPORTED_TOOLS = [
  { name: "Python", evidence: "Version requirements and pins" },
  { name: "uv", evidence: "uv.lock files" },
  { name: "Poetry", evidence: "poetry.lock files and pyproject.toml configuration" },
  { name: "Node.js", evidence: "package.json, .nvmrc, and .node-version" },
  { name: "pnpm", evidence: "pnpm-lock.yaml, pnpm-workspace.yaml, and package.json" },
]
