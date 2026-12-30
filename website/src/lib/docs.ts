import { getCollection } from "astro:content"
import { withBase } from "@/lib/utils"

/** Folder names in `src/content/docs`, in menu order. The empty name holds the files at the top. */
const SECTIONS = {
  "": "Start here",
  guides: "Guides",
  concepts: "How it works",
  reference: "Reference",
}

export const docUrl = (id: string) => withBase(id === "index" ? "/docs" : `/docs/${id}`)

/** The documentation menu, built from the pages that exist. */
export async function getDocSections() {
  const entries = await getCollection("docs")
  const sectionOf = (id: string) => (id.includes("/") ? id.slice(0, id.indexOf("/")) : "")
  const unknown = entries.find(({ id }) => !(sectionOf(id) in SECTIONS))
  if (unknown) throw new Error(`Add the folder of "${unknown.id}" to SECTIONS in src/lib/docs.ts`)

  return Object.entries(SECTIONS)
    .map(([folder, title]) => ({
      title,
      pages: entries.filter(({ id }) => sectionOf(id) === folder).sort((a, b) => a.data.order - b.data.order),
    }))
    .filter(({ pages }) => pages.length > 0)
}
