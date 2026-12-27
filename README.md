# @andrewkochulab/sim-mirror

The [SimMirror](https://github.com/AndrewKochulab/sim-mirror) viewer: a live iOS Simulator screen, a person's touches
and keys, and an AI agent's cursor, as a web component or a function.

```html
<sim-mirror server="http://127.0.0.1:7466" scope="demo" token="…"></sim-mirror>

<script type="module">
  import { defineSimMirrorElement } from '@andrewkochulab/sim-mirror'
  defineSimMirrorElement()
</script>
```

```ts
import { createHttpTransport, createViewer } from '@andrewkochulab/sim-mirror'

const view = createViewer(document.querySelector('#simulator')!, {
  transport: createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', token: () => viewerToken }),
})
view.setActive(true)
```

- H.264 through WebCodecs where the page can decode it, JPEG otherwise.
- Touch, drag, typing, hardware buttons and appearance; a view-only mirror when the connector cannot touch.
- A trackpad's two-finger scroll as a finger on the screen, with its momentum, and a swipe right from the left edge as
  iOS's swipe back.
- The agent's gestures drawn by the viewer's own cursor just before they land.
- The text read from the screen's pixels outlined over it, and what a box reads when pointed at.
- Dark and light, as the system is or as you choose; themed with `--sim-mirror-*` custom properties and `::part()`; an ES module with types and no runtime dependencies.

It needs a SimMirror server: the `sim-mirror` daemon (`sim-mirror serve`), or a host application that mounts
SimMirror's routers.

Documentation:
[the web component and the viewer library](https://github.com/AndrewKochulab/sim-mirror/blob/main/docs/embedding/web-component.md),
[getting started](https://github.com/AndrewKochulab/sim-mirror/blob/main/docs/getting-started.md),
[security](https://github.com/AndrewKochulab/sim-mirror/blob/main/docs/security.md).

Apache-2.0. Icons are from [Lucide](https://lucide.dev) (ISC). The letters in `fonts/`, Geist and Geist Mono, are under
the SIL Open Font License 1.1.
