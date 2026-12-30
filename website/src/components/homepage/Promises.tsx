import { FileIcon } from "lucide-react"
import type { ReactNode } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

const PROMISES: { title: string; text: string; sample: ReactNode }[] = [
  {
    title: "Look before you write",
    text: "A dry run shows every file in full and saves nothing.",
    sample: (
      <pre className="font-mono text-sm leading-7 whitespace-pre-wrap">
        {"Would create mise.toml\n"}
        <span className="text-brand-text">Dry run complete. No files written.</span>
      </pre>
    ),
  },
  {
    title: "Your files stay yours",
    text: "It asks before replacing anything. Pressing Enter keeps what you have.",
    sample: (
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm leading-6">
        <dt className="font-medium text-brand-text">No</dt>
        <dd>keeps your files, the default</dd>
        <dt className="font-medium text-foreground">Yes</dt>
        <dd>replaces them</dd>
        <dt className="font-medium text-foreground">Preview</dt>
        <dd>shows them, then asks again</dd>
      </dl>
    ),
  },
  {
    title: "Leave whenever you like",
    text: "Stop using Repotainer and the files keep working. They are ordinary mise and dev container files.",
    sample: (
      <ul className="grid grid-cols-2 gap-x-3 gap-y-3 text-sm">
        {["mise.toml", "Dockerfile", "setup.sh", "devcontainer.json"].map((name) => (
          <li key={name} className="flex min-w-0 items-center gap-2">
            <FileIcon className="size-4 shrink-0" />
            <span className="truncate">{name}</span>
          </li>
        ))}
      </ul>
    ),
  },
]

export function Promises() {
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      {PROMISES.map(({ title, text, sample }) => (
        <Card key={title} className="gap-0 pt-0">
          <CardContent className="mb-6 min-h-36 justify-center border-b bg-background py-6 text-muted-foreground">
            {sample}
          </CardContent>
          <CardHeader>
            <CardTitle className="text-lg">
              <h3 className="text-lg">{title}</h3>
            </CardTitle>
            <CardDescription className="text-base">{text}</CardDescription>
          </CardHeader>
        </Card>
      ))}
    </div>
  )
}
