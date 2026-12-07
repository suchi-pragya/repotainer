import { type ClassValue, clsx } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function withBase(href: string) {
  if (!href.startsWith("/") || href.startsWith("//")) {
    return href
  }
  return `${import.meta.env.BASE_URL.replace(/\/$/, "")}${href}`
}
