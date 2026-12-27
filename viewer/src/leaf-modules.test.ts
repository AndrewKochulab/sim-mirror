// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'
import { escapeHTML } from './escape'
import { createHttpTransport, TransportError } from './http-transport'
import { ICON_NAMES, lucideSvg } from './icons'

describe('escapeHTML', () => {
  it('turns what markup is made of into entities, and nothing into nothing', () => {
    expect(escapeHTML(`<a href="x" title='y'>&</a>`)).toBe('&lt;a href=&quot;x&quot; title=&#39;y&#39;&gt;&amp;&lt;/a&gt;')
    expect(escapeHTML(null)).toBe('')
    expect(escapeHTML(undefined)).toBe('')
    expect(escapeHTML('')).toBe('')
  })
})

describe('icons', () => {
  it('draws every icon as Lucide does, inline, named for what it is', () => {
    for (const name of ICON_NAMES) {
      const holder = document.createElement('div')
      holder.innerHTML = lucideSvg(name)
      const svg = holder.querySelector('svg')!
      expect(svg.getAttribute('data-icon')).toBe(name)
      expect(svg.getAttribute('viewBox')).toBe('0 0 24 24')
      expect(svg.getAttribute('stroke')).toBe('currentColor')
      expect(svg.children.length).toBeGreaterThan(0)
    }
    expect(lucideSvg('lock')).toContain('<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>')
    expect(ICON_NAMES).toContain('pointer')
  })
})

function answering(...answers: Array<{ status?: number; body?: unknown; broken?: boolean }>) {
  const calls: Array<{ url: string; init: RequestInit }> = []
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, init })
    const answer = answers.shift() ?? { body: { ok: true, data: null } }
    return {
      ok: (answer.status ?? 200) < 400,
      status: answer.status ?? 200,
      json: async () => {
        if (answer.broken) throw new SyntaxError('not JSON')
        return answer.body
      },
    } as Response
  })
  return { calls, fetcher: fetcher as unknown as typeof fetch }
}

describe('createHttpTransport', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads a frozen image and its selectable bounds from the scoped capture route', async () => {
    const scene = {
      image: 'data:image/jpeg;base64,/9j/',
      views: [{ label: 'Card', parent: null, x: 0.1, y: 0.2, w: 0.8, h: 0.4 }],
    }
    const { calls, fetcher } = answering({ body: { ok: true, data: scene } })
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'device A', fetch: fetcher })
    expect(await transport.captureScene!()).toEqual(scene)
    expect(calls).toHaveLength(1)
    expect(calls[0].url).toBe('http://127.0.0.1:7466/api/v1/scopes/device%20A/capture')
    expect(calls[0].init.method).toBe('GET')
  })

  it('reaches a scope’s routes on the server, with the token asked for on every request', async () => {
    let token: string | null = 'first'
    const { calls, fetcher } = answering(
      { body: { ok: true, data: { enabled: true } } },
      { body: { ok: true, data: { ticket: 'tk' } } },
      { body: { ok: true, data: { stopped: true } } },
      { body: { ok: true, data: { devices: [{ udid: 'U1' }] } } },
      { body: { ok: true, data: { udid: 'U1' } } },
      { body: { ok: true, data: { stopped: false } } },
    )
    const transport = createHttpTransport({
      baseUrl: 'http://127.0.0.1:7466', scope: 'project notes', fetch: fetcher, token: async () => token,
    })
    expect(await transport.status()).toEqual({ enabled: true })
    token = null
    expect(await transport.start()).toEqual({ ticket: 'tk' })
    expect(await transport.stop(true)).toBe(true)
    expect(await transport.devices()).toEqual([{ udid: 'U1' }])
    await transport.choose('U1')
    expect(await transport.stop(false)).toBe(false)
    expect(calls.map((call) => `${call.init.method} ${call.url}`)).toEqual([
      'GET http://127.0.0.1:7466/api/v1/scopes/project%20notes',
      'POST http://127.0.0.1:7466/api/v1/scopes/project%20notes',
      'DELETE http://127.0.0.1:7466/api/v1/scopes/project%20notes?shutdown=true',
      'GET http://127.0.0.1:7466/api/v1/scopes/project%20notes/devices',
      'PUT http://127.0.0.1:7466/api/v1/scopes/project%20notes/device',
      'DELETE http://127.0.0.1:7466/api/v1/scopes/project%20notes',
    ])
    expect(calls[0].init.headers).toEqual({ Accept: 'application/json', Authorization: 'Bearer first' })
    expect(calls[1].init.headers).toEqual({ Accept: 'application/json', 'Content-Type': 'application/json' })
    expect(calls[4].init.body).toBe('{"udid":"U1"}')
    expect(calls[0].init.credentials).toBe('same-origin')
  })

  it('names the device it shows on every call about a device, until told to show the scope’s own again', async () => {
    const calls: string[] = []
    const fetcher = vi.fn(async (url: string, init: RequestInit) => {
      calls.push(`${init.method} ${url.replace('http://127.0.0.1:7466/api/v1/scopes/demo', '')}`)
      return { ok: true, status: 200, json: async () => ({ ok: true, data: { stopped: true, devices: [] } }),
               blob: async () => new Blob(['movie']) } as Response
    }) as unknown as typeof fetch
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher, device: 'U 2' })
    await transport.status()
    await transport.start()
    await transport.stop(true)
    await transport.stop(false)
    await transport.captureScene!()
    await transport.devices()
    await transport.choose('U3')
    await transport.startRecording!()
    await transport.stopRecording!()
    await transport.recordings!()
    await transport.recordingFile!('a.mp4')
    await transport.changeDevice!({ action: 'contrast', on: true })
    await transport.touch!()
    await transport.setUpTouch!()
    expect(calls).toEqual([
      'GET ?udid=U%202', 'POST ?udid=U%202', 'DELETE ?shutdown=true&udid=U%202', 'DELETE ?udid=U%202',
      'GET /capture?udid=U%202', 'GET /devices', 'PUT /device', 'POST /recording?udid=U%202',
      'DELETE /recording?udid=U%202', 'GET /recordings?udid=U%202', 'GET /recordings/a.mp4',
      'POST /device/settings?udid=U%202', 'GET /device/touch?udid=U%202', 'POST /device/touch?udid=U%202',
    ])
    calls.length = 0
    await transport.use!(null)
    await transport.start()
    await transport.use!('U4')
    await transport.start()
    await transport.use!('')
    await transport.status()
    expect(calls).toEqual(['POST ', 'POST ?udid=U4', 'GET '])
  })

  it('rejects with what the server said, or its status when it said nothing readable', async () => {
    const { fetcher } = answering(
      { status: 409, body: { detail: 'The iOS Simulator is off for this project.' } },
      { status: 403, body: { ok: false, error: 'cross-origin request refused' } },
      { status: 502, broken: true },
      { status: 500, body: { detail: '' } },
    )
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher })
    const off = { detail: 'The iOS Simulator is off for this project.' }
    await expect(transport.start()).rejects.toEqual(new TransportError(off.detail, 409, off))
    await expect(transport.status()).rejects.toThrow('cross-origin request refused')
    const broken = await transport.devices().catch((error: TransportError) => error)
    expect(broken).toBeInstanceOf(TransportError)
    expect([(broken as TransportError).message, (broken as TransportError).status]).toEqual(['HTTP 502', 502])
    await expect(transport.status()).rejects.toThrow('HTTP 500')
  })

  it('records, saves a recording\'s file, and changes the device through the scope\'s routes', async () => {
    const calls: Array<{ url: string; init: RequestInit }> = []
    const answers: Array<{ status: number; body: unknown }> = [
      { status: 200, body: { ok: true, data: { recording: { id: 'r1' } } } },
      { status: 200, body: { ok: true, data: { recording: { id: 'r1', files: [] } } } },
      { status: 200, body: 'movie' },
      { status: 200, body: { ok: true, data: { said: 'text size large' } } },
      { status: 404, body: { detail: 'there is no recording' } },
      { status: 200, body: { ok: true, data: { recording: { id: 'r2' } } } },
      { status: 200, body: { ok: true, data: { recording: { id: 'r3' } } } },
      { status: 200, body: { ok: true, data: { recording: { id: 'r3', files: [] }, rendering: true } } },
      { status: 200, body: { ok: true, data: { recording: { id: 'r4', files: [] }, rendering: false } } },
      { status: 200, body: { ok: true, data: { recordings: [], recording: null, finishing: [] } } },
    ]
    const fetcher = vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, init })
      const answer = answers.shift()!
      return {
        ok: answer.status < 400, status: answer.status, json: async () => answer.body,
        blob: async () => new Blob([String(answer.body)]),
      } as Response
    }) as unknown as typeof fetch
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher })
    expect(await transport.startRecording!('gif')).toEqual({ id: 'r1' })
    expect(await transport.stopRecording!()).toEqual({ id: 'r1', files: [] })
    expect((await transport.recordingFile!('a b.mp4')).size).toBe('movie'.length)
    expect(await transport.changeDevice!({ action: 'text_size', size: 'large' })).toBe('text size large')
    await expect(transport.recordingFile!('gone.mp4')).rejects.toThrow('there is no recording')
    expect(calls.map(({ url, init }) => `${init.method} ${url.replace('http://127.0.0.1:7466/api/v1/scopes/demo', '')}`))
      .toEqual(['POST /recording', 'DELETE /recording', 'GET /recordings/a%20b.mp4', 'POST /device/settings',
        'GET /recordings/gone.mp4'])
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ format: 'gif' })
    await transport.startRecording!()
    expect(JSON.parse(String(calls[5].init.body))).toEqual({ format: null })
    await transport.startRecording!(undefined, { also: 'pr' })
    expect(JSON.parse(String(calls[6].init.body))).toEqual({ format: null, also: 'pr' })
    // Still being rendered is said on what was kept so far; kept, it is only the recording, as an older server's is.
    expect(await transport.stopRecording!()).toEqual({ id: 'r3', files: [], rendering: true })
    expect(await transport.stopRecording!()).toEqual({ id: 'r4', files: [] })
    expect(await transport.recordings!()).toEqual({ recordings: [], recording: null, finishing: [] })
    expect(`${calls[9].init.method} ${calls[9].url}`).toBe('GET http://127.0.0.1:7466/api/v1/scopes/demo/recordings')
  })

  it('lists, deletes and brings back what is kept, has a small copy made, and shows it in the Finder', async () => {
    const calls: Array<[string, unknown]> = []
    const fetcher = vi.fn(async (url: string, init: RequestInit) => {
      calls.push([`${init.method} ${url.replace('http://127.0.0.1:7466/api/v1/scopes/demo', '')}`, init.body && JSON.parse(String(init.body))])
      return { ok: true, status: 200, json: async () => ({ ok: true, data: { recording: { id: 'a b' }, recordings: [] } }) } as Response
    }) as unknown as typeof fetch
    const { kept, stopRecording } = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher })
    expect((await kept!.list()).recordings).toEqual([])
    await kept!.delete('a b')
    await kept!.bringBack('a b')
    expect(await kept!.copy('a b')).toEqual({ id: 'a b' })
    await kept!.show('a b')
    expect(calls).toEqual([
      ['GET /recordings?pictures=true', undefined], ['DELETE /recordings/a%20b', undefined], ['POST /recordings/a%20b/back', {}],
      ['POST /recordings/a%20b/copy', { preset: 'pr' }], ['POST /recordings/a%20b/show', {}],
    ])
    vi.mocked(fetcher).mockResolvedValueOnce({
      ok: true, status: 200, json: async () => ({ ok: true, data: { recording: { id: 'r1' }, stopped_by_itself: true, rendering: false } }),
    } as Response)
    expect(await stopRecording!()).toEqual({ id: 'r1', stopped_by_itself: true })
  })

  it('turns each device a quarter to the left at a time, and keeps a picture, known by its file', async () => {
    const calls: Array<[string, unknown]> = []
    const fetcher = vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace('http://127.0.0.1:7466/api/v1/scopes/demo', '')
      calls.push([path, JSON.parse(String(init.body)).to])
      const data = { said: '', passed: true, pictures: [{ saved: '/Users/me/Movies/SimMirror/20260930-135000-iphone-17.png' }] }
      return calls.length === 2
        ? { ok: false, status: 409, json: async () => ({ detail: 'the device is busy' }) } as Response
        : { ok: true, status: 200, json: async () => ({ ok: true, data }) } as Response
    }) as unknown as typeof fetch
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher })
    await transport.turn!()
    await expect(transport.turn!()).rejects.toThrow('the device is busy')
    await transport.turn!()
    void transport.use!('U2')
    await transport.turn!()
    void transport.use!(null)
    for (let press = 0; press < 3; press++) await transport.turn!()
    expect(calls).toEqual([
      ['/device/rotate', 'landscape_right'], ['/device/rotate', 'upside_down'], ['/device/rotate', 'upside_down'],
      ['/device/rotate?udid=U2', 'landscape_right'],
      ['/device/rotate', 'landscape_left'], ['/device/rotate', 'portrait'], ['/device/rotate', 'landscape_right'],
    ])
    expect(await transport.keepPicture!()).toBe('20260930-135000-iphone-17.png')
    expect(calls.at(-1)![0]).toBe('/pictures')
  })

  it('asks how touch stands on a real device and sets it up through the scope\'s routes', async () => {
    const calls: string[] = []
    const fetcher = vi.fn(async (url: string, init: RequestInit) => {
      calls.push(`${init.method} ${url.replace('http://127.0.0.1:7466/api/v1/scopes/demo', '')}`)
      const state = init.method === 'GET' ? 'offer' : 'building'
      return {
        ok: true, status: 200, json: async () => ({ ok: true, data: { state, message: '', team: null, team_from: null, last_error: null } }),
      } as Response
    }) as unknown as typeof fetch
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher })
    expect((await transport.touch!()).state).toBe('offer')
    expect((await transport.setUpTouch!()).state).toBe('building')
    expect(calls).toEqual(['GET /device/touch', 'POST /device/touch'])
  })

  it('reads and changes settings only when told the server serves them, and keeps a refusal\'s body', async () => {
    const without = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: vi.fn() })
    expect(without.settings).toBeUndefined()
    expect(without.changeSettings).toBeUndefined()
    const refusal = { detail: 'Changing build.tools needs a person at the terminal', errors: [], confirmation: { id: 'c1' } }
    const { fetcher, calls } = answering(
      { body: { ok: true, data: { scope: 'demo', settings: [] } } },
      { status: 428, body: refusal },
    )
    const transport = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: fetcher, settings: true })
    expect(await transport.settings!()).toEqual({ scope: 'demo', settings: [] })
    const change = { target: 'scope' as const, set: [{ path: 'build.tools', value: true }], unset: [], confirmation: null }
    const refused = await transport.changeSettings!(change).catch((error: TransportError) => error)
    expect([(refused as TransportError).status, (refused as TransportError).body]).toEqual([428, refusal])
    expect(calls.map((call) => `${call.init.method} ${call.url}`)).toEqual([
      'GET http://127.0.0.1:7466/api/v1/scopes/demo/settings',
      'PATCH http://127.0.0.1:7466/api/v1/scopes/demo/settings',
    ])
    expect(calls[1].init.body).toBe(JSON.stringify(change))
  })

  it('opens the screen socket on the same server, secure when the page is', () => {
    const plain = createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', fetch: vi.fn() })
    expect(plain.socketUrl('t k')).toBe('ws://127.0.0.1:7466/api/v1/scopes/demo/screen?ticket=t+k')
    const secure = createHttpTransport({ scope: 'demo', origin: 'https://host.example', prefix: '/sim', fetch: vi.fn() })
    expect(secure.socketUrl('tk')).toBe('wss://host.example/sim/demo/screen?ticket=tk')
  })

  it('uses the page’s own origin and fetch when given neither', async () => {
    const fetcher = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ok: true, data: { enabled: false } }) }))
    vi.stubGlobal('fetch', fetcher)
    const transport = createHttpTransport({ scope: 'demo' })
    expect(await transport.status()).toEqual({ enabled: false })
    expect(fetcher).toHaveBeenCalledWith(`${window.location.origin}/api/v1/scopes/demo`, expect.anything())
    expect(transport.socketUrl('tk').startsWith('ws://')).toBe(true)
  })
})
