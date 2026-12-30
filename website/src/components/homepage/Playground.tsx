import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"
import { PROJECTS, type Result, resolve, type Selection, type Source, type Tool } from "./playground-model"

const LABELS: Record<Tool, string> = { node: "Node.js", pnpm: "pnpm", poetry: "Poetry", python: "Python", uv: "uv" }

const list = new Intl.ListFormat("en", { type: "conjunction" })
const describe = ({ path, label }: Source) => (label ? `${path} asks for ${label}` : path)

function reason({ request, sources, setAside }: Result, picked: boolean) {
  if (picked) return "You chose this one."
  const asked = `${list.format(sources.map(describe))}.`
  if (request === "latest") return `${asked.slice(0, -1)} shows you use it, without naming a version.`
  if (setAside.length > 0)
    return `${asked} It counts for more, so ${list.format(setAside.map(({ path, label }) => `${label} from ${path}`))} is set aside.`
  return asked
}

export function Playground() {
  const [project, setProject] = useState(PROJECTS[0])
  const [selection, setSelection] = useState<Selection>(PROJECTS[0].start)
  const [picked, setPicked] = useState<string | null>(null)

  const results = resolve(project, selection).map((result) => ({
    ...result,
    request: result.request ?? picked,
    picked: result.request === null && picked !== null,
  }))
  const waiting = results.some(({ request }) => request === null)

  function open(id: string) {
    const next = PROJECTS.find((item) => item.id === id) ?? PROJECTS[0]
    setProject(next)
    setSelection(next.start)
    setPicked(null)
  }

  function change(next: Selection) {
    setSelection(next)
    setPicked(null)
  }

  function toggle(path: string) {
    const { [path]: current, ...others } = selection
    change(current === undefined ? { ...selection, [path]: 0 } : others)
  }

  return (
    <Tabs value={project.id} onValueChange={open} className="gap-4">
      <TabsList aria-label="Made-up projects" className="max-w-full max-sm:h-auto! max-sm:w-full max-sm:flex-col">
        {PROJECTS.map(({ id, name }) => (
          <TabsTrigger key={id} value={id} className="px-4 max-sm:min-h-11 max-sm:w-full">
            {name}
          </TabsTrigger>
        ))}
      </TabsList>

      <TabsContent value={project.id}>
        <Card className="gap-0 py-0">
          <div className="grid lg:grid-cols-2">
            <fieldset className="m-0 min-w-0 border-0 p-6 max-sm:p-4">
              <legend className="float-left mb-3 text-base font-medium">Files in the project</legend>
              <div className="clear-both grid gap-2">
                {project.files.map(({ path, setting, options }) => {
                  const present = path in selection
                  return (
                    <div
                      key={path}
                      className={cn(
                        "flex min-h-16 flex-wrap items-center gap-x-4 gap-y-1 rounded-xl border px-4 py-2 transition-colors",
                        present ? "bg-muted" : "border-dashed",
                      )}
                    >
                      {/* biome-ignore lint/a11y/noLabelWithoutControl: Checkbox renders the labelled button */}
                      <label className="flex min-h-11 flex-1 cursor-pointer items-center gap-3">
                        <Checkbox checked={present} onCheckedChange={() => toggle(path)} />
                        <span className={cn("font-mono whitespace-nowrap", !present && "text-muted-foreground")}>
                          {path}
                        </span>
                      </label>
                      {options && (
                        <div className="flex items-center gap-3">
                          <span className="text-muted-foreground">{setting}</span>
                          <Select
                            disabled={!present}
                            value={String(selection[path] ?? 0)}
                            onValueChange={(value) => change({ ...selection, [path]: Number(value) })}
                          >
                            <SelectTrigger
                              aria-label={`${setting} in ${path}`}
                              className="w-28 bg-background font-mono pointer-coarse:h-11!"
                            >
                              <SelectValue>{options[selection[path] ?? 0].label}</SelectValue>
                            </SelectTrigger>
                            <SelectContent position="popper" align="end">
                              {options.map(({ label }, index) => (
                                <SelectItem
                                  key={label}
                                  value={String(index)}
                                  className="font-mono pointer-coarse:min-h-11"
                                >
                                  {label}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </fieldset>

            <div
              className="min-h-80 border-t p-6 max-sm:p-4 lg:border-t-0 lg:border-l"
              aria-live="polite"
              data-demo="result"
            >
              <p className="mb-3 text-base font-medium">Tools in the container</p>
              {results.length === 0 && (
                <p className="text-muted-foreground" data-demo="empty">
                  Nothing yet. Add a file and Repotainer has something to go on.
                </p>
              )}
              <ul className="m-0 grid list-none gap-5 p-0">
                {results.map((result) => (
                  <li key={`${result.tool}-${result.request}`} className="duration-300 animate-in fade-in">
                    <p className="flex items-baseline justify-between gap-4 text-2xl font-medium tracking-tight">
                      <span>{LABELS[result.tool]}</span>
                      {result.request && <span className="font-mono text-brand-text">{result.request}</span>}
                    </p>
                    {result.request ? (
                      <p className="mt-1 text-muted-foreground">{reason(result, result.picked)}</p>
                    ) : (
                      <>
                        <p className="mt-1 text-muted-foreground">
                          These two cannot agree, so Repotainer asks you. Which should it use?
                        </p>
                        <div className="mt-3 flex flex-wrap gap-2">
                          {result.choices.map(({ request, source }) => (
                            <Button key={request} variant="outline" size="lg" onClick={() => setPicked(request)}>
                              <span className="font-mono">{request}</span>
                              <span className="text-muted-foreground">for {source.path.split("/")[0]}</span>
                            </Button>
                          ))}
                        </div>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="grid gap-3 border-t bg-background p-6 max-sm:p-4 lg:grid-cols-2 lg:gap-0">
            <div>
              <p className="font-medium">
                {waiting ? "Waiting for your answer before writing mise.toml" : "Written to mise.toml"}
              </p>
            </div>
            <pre className="min-h-21 font-mono leading-7 text-muted-foreground lg:pl-6" data-demo="output">
              {"[tools]"}
              {results.map(({ tool, request }) => (
                <span key={tool}>
                  {`\n${tool} = `}
                  <span className="text-brand-text">{request ? `"${request}"` : "?"}</span>
                </span>
              ))}
            </pre>
          </div>
        </Card>
      </TabsContent>
    </Tabs>
  )
}
