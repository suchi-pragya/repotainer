import { CheckIcon, CopyIcon } from "lucide-react"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

const COMMANDS = [
  {
    id: "preview",
    label: "Preview first",
    command: "uvx repotainer --dry-run",
    note: "Shows every file. Saves nothing.",
  },
  { id: "write", label: "Write the files", command: "uvx repotainer", note: "Asks before replacing a file you have." },
]

export function InstallCard({ uvUrl }: { uvUrl: string }) {
  const [copied, setCopied] = useState("")

  async function copy(command: string) {
    await navigator.clipboard.writeText(command)
    setCopied(command)
    setTimeout(() => setCopied(""), 1800)
  }

  return (
    <Tabs defaultValue="preview" className="w-full max-w-xl gap-0 overflow-hidden rounded-2xl border bg-card text-left">
      <div className="border-b p-2">
        <TabsList>
          {COMMANDS.map(({ id, label }) => (
            <TabsTrigger key={id} value={id} className="px-3">
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
      </div>
      {COMMANDS.map(({ id, command, note }) => (
        <TabsContent key={id} value={id}>
          <div className="flex items-center justify-between gap-3 py-4 pr-3 pl-5">
            <code className="min-w-0 overflow-x-auto font-mono text-[0.9375rem] whitespace-nowrap">
              <span className="text-brand-text">uvx</span>
              {command.slice(3)}
            </code>
            <Button variant="outline" size="sm" className="pointer-coarse:h-11" onClick={() => copy(command)}>
              {copied === command ? <CheckIcon /> : <CopyIcon />}
              {copied === command ? "Copied" : "Copy"}
            </Button>
          </div>
          <p className="border-t px-5 py-3 text-muted-foreground">
            {note} Needs{" "}
            <a href={uvUrl} className="text-foreground">
              uv
            </a>
            .
          </p>
        </TabsContent>
      ))}
    </Tabs>
  )
}
