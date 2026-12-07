import type { ImageMetadata } from "astro"

export type SEOImage = string | ImageMetadata

export interface HeadSEOProps {
  title?: string
  description?: string
  image?: SEOImage
  imageAlt?: string
  contentType?: "website" | "article"
  noIndex?: boolean
}

export type BaseLayoutProps = HeadSEOProps

export interface SiteConfig {
  repo: string
  title: string
  description: string
  image: SEOImage
  imageAlt: string
  contentType: "website" | "article"
  author: string
  authorUrl: string
  lang: string
}
