// @ts-check

import { unified } from "@astrojs/markdown-remark"
import mdx from "@astrojs/mdx"
import react from "@astrojs/react"
import tailwindcss from "@tailwindcss/vite"
import { defineConfig } from "astro/config"
import icon from "astro-icon"
import rehypeCodeBlocks from "@/lib/rehype-code-blocks.mjs"

/** Code uses the site's own tokens, so it follows light and dark mode with the page. */
const codeTheme = {
  name: "repotainer",
  type: "light",
  fg: "var(--color-ink-2)",
  bg: "transparent",
  tokenColors: [
    { settings: { foreground: "var(--color-ink-2)" } },
    { scope: ["comment"], settings: { foreground: "var(--color-ink-3)" } },
    { scope: ["entity.name", "support.function", "variable"], settings: { foreground: "var(--color-ink)" } },
    { scope: ["string.quoted", "constant.other.option"], settings: { foreground: "var(--color-cool)" } },
  ],
}

/** @type {import("@astrojs/markdown-remark").RehypePlugins} */
const rehypePlugins = [
  [
    rehypeCodeBlocks,
    {
      theme: codeTheme,
      keepBackground: false,
    },
  ],
]

export default defineConfig({
  site: process.env.PAGES_ORIGIN || "https://repotainer.suchipragya.dev",
  base: process.env.PAGES_BASE_PATH || "/",
  prefetch: true,
  compressHTML: true,

  markdown: {
    processor: unified({ rehypePlugins }),
    syntaxHighlight: false,
  },

  integrations: [
    icon({
      iconDir: "src/assets/icons",
      svgoOptions: {
        plugins: [
          {
            name: "convertColors",
            params: {
              currentColor: true,
            },
          },
        ],
      },
    }),
    mdx(),
    react(),
  ],

  vite: {
    plugins: [tailwindcss()],
  },
})
