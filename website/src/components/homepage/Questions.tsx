import type { ReactNode } from "react"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { withBase } from "@/lib/utils"

const Doc = ({ to, children }: { to: string; children: ReactNode }) => (
  <a href={withBase(`/docs/${to}`)} className="text-foreground">
    {children}
  </a>
)

const QUESTIONS: { question: string; answer: ReactNode }[] = [
  {
    question: "Which tools does it support?",
    answer: (
      <>
        The list keeps growing, so it has its own page. <Doc to="reference/supported-tools">Supported tools</Doc> shows
        each one and the files it is found through.
      </>
    ),
  },
  {
    question: "Does my whole team need Repotainer?",
    answer:
      "No. One person runs it and commits the files. Everyone else needs Docker and VS Code with the Dev Containers extension.",
  },
  {
    question: "I already have a dev container. Will it be replaced?",
    answer: (
      <>
        Only if you say yes. You can also keep your container and take just the tool list.{" "}
        <Doc to="guides/existing-setup">Use it with an existing setup</Doc> shows how.
      </>
    ),
  },
  {
    question: "What happens when my files disagree?",
    answer: (
      <>
        Some files count for more than others, and those win. If two equal ones disagree, you choose.{" "}
        <Doc to="concepts/versions">How versions are chosen</Doc> has the details.
      </>
    ),
  },
  {
    question: "Does it install my project’s dependencies?",
    answer: "No. It installs the tools, such as Python and uv. You can add your own install command to setup.sh.",
  },
  {
    question: "Does it send my code anywhere?",
    answer:
      "No. Scanning and choosing versions happen on your computer. The tools are downloaded later, when the container is created.",
  },
]

export function Questions() {
  return (
    <Accordion type="single" collapsible className="border-y">
      {QUESTIONS.map(({ question, answer }) => (
        <AccordionItem key={question} value={question}>
          <AccordionTrigger className="py-5 text-base hover:no-underline">{question}</AccordionTrigger>
          <AccordionContent className="max-w-prose pb-5 text-base text-muted-foreground">{answer}</AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  )
}
