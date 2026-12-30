import { CheckIcon, ContainerIcon, FileIcon, FolderIcon, LaptopIcon } from "lucide-react"
import { type ReactNode, useEffect, useRef, useState } from "react"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"
import "./story.css"

/** The sample project's output is what `repotainer --dry-run` reports for these files. */
const TREE = [
  { name: "api", folder: true, depth: 0 },
  { name: ".git", folder: true, depth: 1, note: "skipped" },
  { name: ".venv", folder: true, depth: 1, note: "skipped" },
  { name: "node_modules", folder: true, depth: 1, note: "skipped" },
  { name: "src/api/main.py", depth: 1 },
  { name: ".gitignore", depth: 1 },
  { name: ".python-version", depth: 1, note: "useful" },
  { name: "README.md", depth: 1 },
  { name: "pyproject.toml", depth: 1, note: "useful" },
  { name: "uv.lock", depth: 1, note: "useful" },
]

const RELEASES = ["3.11", "3.12", "3.13", "3.14"]
const RANGES = [
  { file: "pyproject.toml", says: ">=3.12", from: 2, to: 5 },
  { file: ".python-version", says: "3.13", from: 3, to: 4 },
]

function Row({ index, className, children }: { index: number; className?: string; children: ReactNode }) {
  return (
    <li className={cn("story-item", className)} style={{ animationDelay: `${index * 60}ms` }}>
      {children}
    </li>
  )
}

function Scan() {
  return (
    <ul className="grid font-mono text-sm">
      {TREE.map(({ name, folder, depth, note }, index) => (
        <Row
          key={name}
          index={index}
          className={cn(
            "flex items-center gap-2.5 rounded-lg px-3 py-1.5 text-muted-foreground",
            note === "useful" && "bg-brand-soft text-foreground",
            note === "skipped" && "line-through",
          )}
        >
          {folder ? <FolderIcon className="size-4 shrink-0" /> : <FileIcon className="size-4 shrink-0" />}
          <span className={cn(depth === 0 && "text-foreground")}>{name}</span>
          {note === "useful" && <CheckIcon className="ml-auto size-4 text-brand-text" aria-label="useful" />}
        </Row>
      ))}
    </ul>
  )
}

function Detect() {
  const files = [
    { name: "pyproject.toml", line: 'requires-python = ">=3.12"' },
    { name: ".python-version", line: "3.13" },
    { name: "uv.lock", line: "It exists, so you use uv" },
  ]
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_3rem_auto] items-stretch sm:grid-cols-[minmax(0,1fr)_6rem_8rem]">
      <ul className="grid grid-rows-3 gap-3">
        {files.map(({ name, line }, index) => (
          <Row key={name} index={index} className="grid content-center gap-1 rounded-xl border bg-background px-4 py-3">
            <span className="text-sm font-medium">{name}</span>
            <code className="font-mono text-xs [overflow-wrap:anywhere] text-muted-foreground">{line}</code>
          </Row>
        ))}
      </ul>
      <svg viewBox="0 0 100 300" preserveAspectRatio="none" className="story-links size-full" aria-hidden="true">
        <path d="M0 48 C60 48 40 95 100 95" />
        <path d="M0 150 C60 150 40 100 100 100" />
        <path d="M0 252 C70 252 30 105 100 105" />
        <path d="M0 252 C60 252 40 205 100 205" />
      </svg>
      <ul className="grid grid-rows-[1fr_auto_auto_1fr] gap-10">
        <li aria-hidden="true" />
        {["Python", "uv"].map((tool, index) => (
          <Row
            key={tool}
            index={index + 4}
            className="grid min-h-16 place-items-center rounded-xl border border-brand bg-brand-soft px-3 font-medium"
          >
            {tool}
          </Row>
        ))}
        <li aria-hidden="true" />
      </ul>
    </div>
  )
}

function Resolve() {
  return (
    <div className="grid content-center gap-6">
      <div className="relative grid gap-4">
        <div className="story-pick" aria-hidden="true" />
        <ol className="relative grid grid-cols-4 text-center font-mono text-sm text-muted-foreground">
          {RELEASES.map((release) => (
            <li key={release} className={cn("py-2", release === "3.13" && "font-medium text-foreground")}>
              {release}
            </li>
          ))}
        </ol>
        {RANGES.map(({ file, says, from, to }, index) => (
          <div key={file} className="relative grid grid-cols-4 gap-y-2">
            <p className="col-span-4 px-1 text-sm">
              {file} <span className="text-muted-foreground">accepts</span> <code>{says}</code>
            </p>
            <div
              className="story-range h-9 rounded-lg border border-brand bg-brand-soft"
              style={{ gridColumn: `${from} / ${to}`, animationDelay: `${index * 180}ms` }}
            />
          </div>
        ))}
      </div>
      <p className="story-item text-center text-lg" style={{ animationDelay: "480ms" }}>
        Both accept <strong className="font-mono font-medium text-brand-text">3.13</strong>
      </p>
    </div>
  )
}

function WriteFiles() {
  return (
    <div className="grid content-center gap-3">
      <div className="overflow-hidden rounded-xl border bg-background">
        <p className="flex items-center gap-2.5 border-b px-4 py-3 text-sm font-medium">
          <FileIcon className="size-4 text-brand-text" /> mise.toml
        </p>
        <pre className="p-4 font-mono text-sm leading-7 text-muted-foreground">
          {"[tools]\npython = "}
          <span className="text-brand-text">"3.13"</span>
          {"\nuv = "}
          <span className="text-brand-text">"latest"</span>
        </pre>
      </div>
      <ul className="grid gap-3">
        {[
          ["Dockerfile", "the base image"],
          ["setup.sh", "installs your tools"],
          ["devcontainer.json", "tells your editor what to open"],
        ].map(([name, use], index) => (
          <Row
            key={name}
            index={index + 2}
            className="flex flex-wrap items-center gap-x-2.5 rounded-xl border bg-background px-4 py-3 text-sm"
          >
            <FileIcon className="size-4 text-muted-foreground" />
            <span className="font-medium">{name}</span>
            <span className="text-muted-foreground">{use}</span>
          </Row>
        ))}
      </ul>
    </div>
  )
}

function Open() {
  return (
    <div className="grid content-center">
      <div className="grid gap-5 rounded-2xl border border-dashed border-input p-5">
        <p className="flex items-center gap-2.5 text-sm text-muted-foreground">
          <LaptopIcon className="size-4" /> Your computer, with Docker and VS Code
        </p>
        <div className="story-item grid gap-4 rounded-xl border border-brand bg-brand-soft p-5">
          <p className="flex items-center gap-2.5 font-medium">
            <ContainerIcon className="size-4 text-brand-text" /> The api container
          </p>
          <ul className="grid gap-2">
            {["Python 3.13", "uv, latest release", "Your code"].map((item, index) => (
              <Row key={item} index={index + 3} className="flex items-center gap-2.5 rounded-lg bg-card px-4 py-3">
                <CheckIcon className="size-4 text-brand-text" /> {item}
              </Row>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}

const STEPS = [
  {
    id: "scan",
    tab: "Scan",
    title: "It looks through your project.",
    text: "Run it in any project directory. It lists the files, skips what Git ignores, and keeps the few that say something about your tools.",
    caption: "6 files listed, 3 folders skipped",
    Panel: Scan,
  },
  {
    id: "detect",
    tab: "Detect",
    title: "It finds what you already wrote down.",
    text: "Lockfiles, version files and project settings already name your tools. Repotainer reads them as data and never runs your code.",
    caption: "3 useful files, 2 tools",
    Panel: Detect,
  },
  {
    id: "resolve",
    tab: "Resolve",
    title: "It settles on one version.",
    text: "Different files can say different things. It picks a version they all accept, and asks you when there isn’t one.",
    caption: "Python 3.13",
    Panel: Resolve,
  },
  {
    id: "write",
    tab: "Write",
    title: "It writes four plain files.",
    text: "No new format to learn and nothing hidden. Read them, edit them, and commit them with the rest of your project.",
    caption: "Ready to commit",
    Panel: WriteFiles,
  },
  {
    id: "open",
    tab: "Open",
    title: "You open it and start.",
    text: "Your editor builds the container and installs the tools inside it. The next person skips straight to this step.",
    caption: "Nothing from the project installed on your computer",
    Panel: Open,
  },
]

export function Story() {
  const [active, setActive] = useState(STEPS[0].id)
  const steps = useRef<HTMLOListElement>(null)

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries.find(({ isIntersecting }) => isIntersecting)
        if (entry) setActive((entry.target as HTMLElement).dataset.step ?? STEPS[0].id)
      },
      { rootMargin: "-50% 0px -50% 0px" },
    )
    for (const step of steps.current?.children ?? []) observer.observe(step)
    return () => observer.disconnect()
  }, [])

  function show(id: string) {
    steps.current?.querySelector(`[data-step="${id}"]`)?.scrollIntoView({ block: "center" })
  }

  return (
    <div className="story">
      <ol ref={steps} className="story-steps">
        {STEPS.map(({ id, title, text, caption, Panel }) => (
          <li key={id} data-step={id} data-current={id === active}>
            <h3>{title}</h3>
            <p>{text}</p>
            <figure className="story-inline" data-active="true">
              <Panel />
              <figcaption>{caption}</figcaption>
            </figure>
          </li>
        ))}
      </ol>
      <Tabs value={active} onValueChange={show} activationMode="manual" className="story-stage gap-0">
        <TabsList variant="line" aria-label="Steps" className="story-tabs">
          {STEPS.map(({ id, tab }) => (
            <TabsTrigger key={id} value={id} className="after:bg-brand">
              {tab}
            </TabsTrigger>
          ))}
        </TabsList>
        <div className="story-panels">
          {STEPS.map(({ id, caption, Panel }) => (
            <TabsContent key={id} value={id} forceMount data-active={id === active} inert={id !== active}>
              <Panel />
              <p className="story-caption">{caption}</p>
            </TabsContent>
          ))}
        </div>
      </Tabs>
    </div>
  )
}
