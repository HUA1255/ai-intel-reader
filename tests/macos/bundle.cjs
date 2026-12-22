// Launch the actual bundle with a new profile. This test never contacts a backend.
const { createRequire } = require("node:module")
const { join, resolve } = require("node:path")
const { mkdtemp, rm } = require("node:fs/promises")
const { tmpdir } = require("node:os")
const { _electron } = createRequire(resolve(__dirname, "../../client/package.json"))("playwright")

async function verify() {
  const profile = await mkdtemp(join(tmpdir(), "reader-bundle-"))
  let packaged
  try {
    packaged = await _electron.launch({
      executablePath: resolve(
        __dirname,
        "../../dist/AI Intel Reader.app/Contents/MacOS/AI Intel Reader",
      ),
      args: ["--user-data-dir=" + profile],
      timeout: 30000,
    })
    const window = await packaged.firstWindow({ timeout: 12000 })
    window.setDefaultTimeout(12000)
    await window.locator("#origin").fill("http://demo.invalid")
    await window.locator("#token").fill("sample")
    await window.locator("#connect").click()
    await window.getByText(/请填写 HTTPS 根地址/).waitFor()
    console.log("Packaged app opens, preload and HTTPS validation PASS")
  } finally {
    await packaged?.close()
    await rm(profile, { recursive: true, force: true, maxRetries: 3 })
  }
}
verify().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
