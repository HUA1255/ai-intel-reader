import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import { queryClient } from "~/lib/query-client"
import { EntryInfoContext } from "~/modules/renderer/context"

import { PresentModalContextInternal } from "../modal/stacked/context"
import { usePreviewMedia } from "./hooks"
import { Media } from "./Media"

const image = "data:image/png;base64,iVBORw0KGgo="
const url = "https://example.org/photo.png"
const container = document.createElement("div")
let root: ReturnType<typeof createRoot>
const request = vi.fn<typeof fetch>()

beforeEach(() => {
  document.body.append(container)
  root = createRoot(container)
  request.mockReset().mockImplementation(async () => new Response(JSON.stringify(image)))
  vi.stubGlobal("fetch", request)
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      readonly thresholds = [0]
      private readonly notify: IntersectionObserverCallback
      constructor(notify: IntersectionObserverCallback) {
        this.notify = notify
      }
      disconnect() {}
      unobserve() {}
      observe(target: Element) {
        this.notify(
          [{ target, isIntersecting: true, intersectionRatio: 1 } as IntersectionObserverEntry],
          this as unknown as IntersectionObserver,
        )
      }
    },
  )
})

afterEach(() => {
  root.unmount()
  container.remove()
  queryClient.clear()
  vi.unstubAllGlobals()
})

it("retries a failed photo on remount and reuses the successful result", async () => {
  request.mockResolvedValueOnce(new Response(null, { status: 503 }))
  const show = (key: number) => root.render(<Media key={key} entryId="7" type="photo" src={url} />)
  show(1)
  await vi.waitFor(() => {
    expect(request).toHaveBeenCalledTimes(1)
    expect(container.querySelector("img")).toBeNull()
  })
  show(2)
  await vi.waitFor(() => expect(container.querySelector("img")?.src).toBe(image))
  const loaded = container.querySelector("img")
  show(3)
  await vi.waitFor(() => {
    expect(container.querySelector("img")).not.toBe(loaded)
    expect(container.querySelector("img")?.src).toBe(image)
  })
  expect(request).toHaveBeenCalledTimes(2)
})

it("opens an uncached sixth slide without fetching the other photos or using remote src", async () => {
  const media = Array.from({ length: 6 }, (_, i) => ({
    type: "photo" as const,
    url: `https://example.org/${i}.png`,
  }))
  function Gallery() {
    const preview = usePreviewMedia()
    return <button onClick={() => preview(media, 5)}>Preview</button>
  }
  root.render(
    <EntryInfoContext value={{ entryId: "7", feedId: "1" }}>
      <PresentModalContextInternal
        value={({ content: Content }) => {
          root.render(
            <Content
              dismiss={vi.fn()}
              setClickOutSideToDismiss={vi.fn()}
              setHasUnsavedChanges={vi.fn()}
              getIndex={() => 0}
            />,
          )
          return () => {}
        }}
      >
        <Gallery />
      </PresentModalContextInternal>
    </EntryInfoContext>,
  )
  await vi.waitFor(() => expect(container.querySelector("button")).toBeTruthy())
  container.querySelector("button")!.click()
  await vi.waitFor(() => expect(container.querySelector("img")?.src).toBe(image))
  expect(container.querySelector("img[src^='http']")).toBeNull()
  expect(request).toHaveBeenCalledTimes(1)
  const [endpoint, init] = request.mock.calls[0]!
  expect(String(endpoint)).toMatch(/\/api\/v1\/items\/7\/image$/)
  expect(init?.body).toBe(JSON.stringify(media[5]!.url))
})
