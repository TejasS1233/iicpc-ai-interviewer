import { readdirSync, readFileSync, statSync } from "node:fs"
import { join, resolve } from "node:path"
import { describe, expect, it } from "vitest"

const SRC_ROOT = resolve(import.meta.dirname, "..")

function collectFiles(dir: string): string[] {
  const results: string[] = []
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) {
      results.push(...collectFiles(full))
    } else if (/\.(ts|tsx)$/.test(entry)) {
      results.push(full)
    }
  }
  return results
}

describe("architecture boundaries", () => {
  it("api/ contains pure transport with no React, routing, or query imports", () => {
    for (const file of collectFiles(join(SRC_ROOT, "api"))) {
      const content = readFileSync(file, "utf8")
      expect(content, file).not.toMatch(/from\s+["']react["']/)
      expect(content, file).not.toMatch(/from\s+["']react-router-dom["']/)
      expect(content, file).not.toMatch(/from\s+["']@tanstack\/react-query["']/)
      expect(content, file).not.toMatch(/(?:\.\.|@)\/(components|pages|controllers|query)\//)
    }
  })

  it("machines/ contains pure reducers with no React, DOM, or query imports", () => {
    for (const file of collectFiles(join(SRC_ROOT, "machines"))) {
      const content = readFileSync(file, "utf8")
      expect(content, file).not.toMatch(/from\s+["']react["']/)
      expect(content, file).not.toMatch(/from\s+["']@tanstack\/react-query["']/)
      expect(content, file).not.toMatch(/\bfetch\s*\(/)
    }
  })

  it("components/ and pages/ contain no raw fetch, query, api imports, or inline type defs", () => {
    const uiFiles = [
      ...collectFiles(join(SRC_ROOT, "components")),
      ...collectFiles(join(SRC_ROOT, "pages")),
    ]
    for (const file of uiFiles) {
      const content = readFileSync(file, "utf8")
      expect(content, file).not.toMatch(/from\s+["']@tanstack\/react-query["']/)
      expect(content, file).not.toMatch(/(?:\.\.|@)\/query\//)
      expect(content, file).not.toMatch(/(?:\.\.|@)\/api\//)
      expect(content, file).not.toMatch(/\buseQuery\s*\(/)
      expect(content, file).not.toMatch(/\buseMutation\s*\(/)
      expect(content, file).not.toMatch(/\bfetch\s*\(/)
      expect(content, file).not.toMatch(/^\s*(?:export\s+)?interface\s+[A-Z]/m)
      expect(content, file).not.toMatch(/^\s*(?:export\s+)?type\s+[A-Z]/m)
      expect(content, file).not.toMatch(/weight="(?!fill")[^"]+"/)
    }
  })
})
