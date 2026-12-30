/**
 * The made-up projects in the homepage demo, and the part of Repotainer's version rules they exercise.
 * The rules live in `src/repotainer/version_resolution.py` and `src/repotainer/detection/rules/`.
 */

export type Tool = "node" | "pnpm" | "poetry" | "python" | "uv"

interface Declaration {
  tool: Tool
  /** Lower counts for more. */
  tier: number
  /** Accepted releases as [from, to). Python uses the minor version, Node.js the major one. */
  range: [number, number]
}

interface Option {
  label: string
  declares: Declaration
}

export interface ProjectFile {
  path: string
  /** Tools the file reveals without giving a version. */
  reveals?: Tool[]
  /** What the version setting is called in the file. */
  setting?: string
  options?: Option[]
}

export interface Project {
  id: string
  name: string
  files: ProjectFile[]
  /** Files present at the start, with the selected option. */
  start: Selection
}

/** The index of the chosen option for each file in the project. Files without options use 0. */
export type Selection = Record<string, number>

export interface Source {
  path: string
  label?: string
}

export interface Result {
  tool: Tool
  /** Null when the visitor has to choose. */
  request: string | null
  sources: Source[]
  setAside: Source[]
  choices: { request: string; source: Source }[]
}

const ANY = Number.POSITIVE_INFINITY
const python = (label: string, tier: number, from: number, to: number): Option => ({
  label,
  declares: { tool: "python", tier, range: [from, to] },
})
const node = (label: string, tier: number, from: number, to: number): Option => ({
  label,
  declares: { tool: "node", tier, range: [from, to] },
})

export const PROJECTS: Project[] = [
  {
    id: "python",
    name: "Python API",
    files: [
      {
        path: "pyproject.toml",
        setting: "requires-python",
        options: [python(">=3.12", 0, 12, ANY), python(">=3.13", 0, 13, ANY), python("<3.12", 0, 0, 12)],
      },
      { path: ".python-version", setting: "version", options: [python("3.13", 1, 13, 14), python("3.12", 1, 12, 13)] },
      { path: "uv.lock", reveals: ["uv", "python"] },
    ],
    start: { "pyproject.toml": 0, "uv.lock": 0 },
  },
  {
    id: "web",
    name: "Web app",
    files: [
      {
        path: "package.json",
        reveals: ["node"],
        setting: "engines.node",
        options: [node(">=22", 1, 22, ANY), node("^24.0.0", 1, 24, 25)],
      },
      { path: ".nvmrc", setting: "version", options: [node("22", 0, 22, 23), node("24", 0, 24, 25)] },
      { path: "pnpm-lock.yaml", reveals: ["pnpm"] },
    ],
    start: { "package.json": 1, "pnpm-lock.yaml": 0 },
  },
  {
    id: "disagree",
    name: "Two services that disagree",
    files: [
      {
        path: "api/pyproject.toml",
        setting: "requires-python",
        options: [python(">=3.13", 0, 13, ANY), python(">=3.11", 0, 11, ANY)],
      },
      {
        path: "jobs/pyproject.toml",
        setting: "requires-python",
        options: [python("<3.12", 0, 0, 12), python(">=3.12", 0, 12, ANY)],
      },
      { path: "uv.lock", reveals: ["uv", "python"] },
    ],
    start: { "api/pyproject.toml": 0, "jobs/pyproject.toml": 0, "uv.lock": 0 },
  },
]

type Range = Declaration["range"]
type Declared = Declaration & { source: Source }

function intersect(ranges: Range[]): Range | null {
  const from = Math.max(...ranges.map(([start]) => start))
  const to = Math.min(...ranges.map(([, end]) => end))
  return from < to ? [from, to] : null
}

function requestFor(tool: Tool, [from, to]: Range): string {
  if (tool === "python") return `3.${from || to - 1}`
  return to === ANY ? "lts" : String(to - 1)
}

export function resolve(project: Project, selection: Selection): Result[] {
  const present = project.files.filter(({ path }) => path in selection)
  const declared: Declared[] = present.flatMap(({ path, options }) => {
    const option = options?.[selection[path]]
    return option ? [{ ...option.declares, source: { path, label: option.label } }] : []
  })
  const tools = new Set<Tool>([...present.flatMap(({ reveals = [] }) => reveals), ...declared.map(({ tool }) => tool)])

  return [...tools].sort().map((tool) => {
    const all = declared.filter((item) => item.tool === tool)
    const result: Result = { tool, request: "latest", sources: [], setAside: [], choices: [] }
    if (all.length === 0) {
      result.sources = present.filter(({ reveals }) => reveals?.includes(tool)).map(({ path }) => ({ path }))
      return result
    }

    let kept = all
    let shared = intersect(kept.map(({ range }) => range))
    if (!shared) {
      const highest = Math.min(...all.map(({ tier }) => tier))
      kept = all.filter(({ tier }) => tier === highest)
      result.setAside = all.filter(({ tier }) => tier > highest).map(({ source }) => source)
      shared = intersect(kept.map(({ range }) => range))
    }
    result.sources = kept.map(({ source }) => source)
    result.request = shared && requestFor(tool, shared)
    if (!shared) result.choices = kept.map(({ range, source }) => ({ request: requestFor(tool, range), source }))
    return result
  })
}
