// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'

import { film, picture } from '../test-support/kept'
import { flush, loaded } from '../test-support/viewer-harness'
import { lucideSvg } from './icons'
import { loadPlaces } from './load-places'
import { createLayers } from './popover'
import type { RecordingList } from './protocol.generated'
import { createSaved, type SavedOptions } from './saved'
import { createToast } from './toast'

vi.mock('./load-places', { spy: true })

const LIST = { recordings: [film(), picture()], recording: null, finishing: [], offers: ['delete'] } as unknown as RecordingList

function made(more: Partial<SavedOptions> = {}) {
  const root = document.createElement('div')
  root.innerHTML = '<button type="button">Beside</button><div></div>'
  document.body.append(root)
  const [toggle, row] = [...root.children] as HTMLElement[]
  const calls = { list: vi.fn(async () => LIST), delete: vi.fn(async () => undefined), bringBack: vi.fn(), copy: vi.fn(), show: vi.fn(async () => undefined) }
  const tell = vi.fn()
  const onChange = vi.fn()
  const saved = createSaved({
    root, row, toggle, icon: lucideSvg, layers: createLayers(), toast: createToast(root, lucideSvg), calls,
    file: async () => new Blob(['film']), tell, onChange, ...more,
  })
  const settled = async () => {
    await loaded()
    await flush()
  }
  return {
    saved, toggle, calls, tell, onChange, settled,
    side: () => row.querySelector('.smv-side'), dialog: () => root.querySelector('[role="dialog"]:not([hidden]) h2')?.textContent,
    toast: () => root.querySelector('.smv-toasts')!.textContent,
  }
}

afterEach(() => {
  document.body.innerHTML = ''
  document.head.innerHTML = ''
  vi.mocked(loadPlaces).mockClear()
})

describe('the films and pictures of a view', () => {
  it('stand beside the device, loaded when they are first opened, and once', async () => {
    const { saved, side, settled, toggle, onChange, calls } = made()
    saved.changed()
    expect([saved.offered, vi.mocked(loadPlaces).mock.calls.length]).toEqual([true, 0])
    saved.toggle()
    saved.toggle()
    await settled()
    expect([side() !== null, toggle.getAttribute('aria-pressed'), onChange.mock.calls.length]).toEqual([true, 'true', 1])
    expect(document.head.textContent).toContain('.smv-side')
    const reads = calls.list.mock.calls.length
    saved.changed()
    expect(calls.list).toHaveBeenCalledTimes(reads + 1)
    saved.toggle()
    await settled()
    expect([side(), toggle.getAttribute('aria-pressed'), document.activeElement]).toEqual([null, 'false', toggle])
    expect(loadPlaces).toHaveBeenCalledOnce()
    saved.destroy()
  })

  it('are looked at one by one, as the server has them now', async () => {
    const { saved, dialog, settled, toggle, toast, calls } = made()
    saved.look('p1', toggle)
    await settled()
    expect(dialog()).toBe('Weekend')
    // A film just kept is at hand, whether or not the list can be read.
    calls.list.mockRejectedValueOnce(new Error('busy'))
    saved.look(film({ title: 'Just now' }), toggle)
    await settled()
    expect(dialog()).toBe('Just now')
    saved.look('f9', toggle)
    await settled()
    expect(toast()).toBe('It is gone already')
    saved.look('p1', toggle)
    await settled()
    calls.list.mockClear()
    saved.toggle()
    await settled()
    ;[...document.querySelectorAll<HTMLElement>('[role="dialog"] .smv-btn')].find((one) => one.textContent === 'Delete')!.click()
    await settled()
    // The list beside the device is read when it opens, and again once one is gone.
    expect([toast(), calls.list.mock.calls.length]).toEqual(['Deleted “Weekend”Undo', 2])
    saved.show('f1')
    await settled()
    expect(calls.show).toHaveBeenCalledExactlyOnceWith('f1')
  })

  it('are looked at without a list by a transport that has none', async () => {
    const { saved, dialog, settled, toggle, side } = made({ calls: undefined })
    expect(saved.offered).toBe(false)
    saved.look(film(), toggle)
    await settled()
    expect([dialog(), side()]).toEqual(['Share a list', null])
    saved.destroy()
  })

  it('come from the recordings of a transport that only lists those', async () => {
    const recordings = vi.fn(async () => LIST)
    const { saved, settled, side } = made({ calls: undefined, recordings })
    saved.toggle()
    await settled()
    expect([recordings.mock.calls.length, side()!.querySelectorAll('.smv-kept')]).toEqual([1, expect.objectContaining({ length: 2 })])
    saved.destroy()
  })

  it('say so when they could not be loaded, and are not opened by a view that is gone', async () => {
    const { saved, settled, side, tell, toggle, dialog } = made()
    vi.mocked(loadPlaces).mockRejectedValueOnce(new Error('no such script'))
    saved.toggle()
    await settled()
    expect(tell).toHaveBeenCalledExactlyOnceWith('The list could not be loaded. Load the page again.')
    let list: (value: RecordingList) => void = () => undefined
    const late = made({ calls: { list: () => new Promise<RecordingList>((done) => { list = done }) } as never })
    late.saved.look('f1', toggle)
    await settled()
    late.saved.destroy()
    list(LIST)
    await settled()
    expect(late.dialog()).toBeUndefined()
    saved.toggle()
    saved.destroy()
    await settled()
    expect([side(), dialog()]).toEqual([null, undefined])
  })
})
