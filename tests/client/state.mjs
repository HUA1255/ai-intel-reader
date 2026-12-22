import { createRequire } from "node:module"

const require = createRequire(new URL("../../client/apps/desktop/package.json", import.meta.url))
const { expect } = require("@playwright/test")

// Folo updates the UI before its transaction queue writes to the server.
export function expectSaved(api, path, expected, timeout = 5000) {
  return expect.poll(() => api(path), { timeout }).toMatchObject(expected)
}
