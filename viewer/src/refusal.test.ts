// SPDX-License-Identifier: Apache-2.0
/** Why a start did not happen, told apart by what the transport rejected with; and what stands over a device that is there. */
import { describe, expect, it } from 'vitest'

import { DEVICE, FULL, HELLO as JPEG, VIEW_ONLY } from '../test-support/viewer-harness'
import { TransportError } from './http-transport'
import type { Device, ServerHello, TouchSetup } from './protocol.generated'
import { NOTHING_OFFERED } from './reasons'
import { LINK_USED, refusalWords } from './refusal'
import { couldBeTouched, sectionOf, standingOf, type Facts } from './standing'

const HELLO: ServerHello = { ...JPEG, encodings: ['h264', 'jpeg'] }
const TERMINAL = { ...NOTHING_OFFERED, terminal: true }

describe('a refused start', () => {
  const title = (error: unknown, can = NOTHING_OFFERED) => refusalWords(error, null, can)?.title ?? null

  it('says the server’s reason, nothing answering, a spent link and another program apart', () => {
    const coded = new TransportError('Off.', 409, { detail: 'Off.', code: 'switched_off', about: null })
    expect(title(coded)).toBe('Devices are switched off here')
    expect(title(new TypeError('Failed to fetch'))).toBe('SimMirror does not answer')
    expect(title(new TransportError('HTTP 502', 502))).toBe('SimMirror does not answer')
    expect(title(new SyntaxError('Unexpected token <'))).toBe('Something else answers here')
    expect(title(new TransportError('HTTP 404', 404))).toBe('Something else answers here')
    expect(title(new TransportError('HTTP 200', 200))).toBe('Something else answers here')
    expect(title(new TransportError('expired', 401, { detail: 'expired' }), TERMINAL)).toBe('This link was used already')
    expect(title(new TransportError('expired', 401, { code: LINK_USED }))).toBe('This link was used already')
  })

  it('leaves what it does not know in its own words', () => {
    expect(title(new Error('The start failed.'))).toBeNull()
    expect(title(new TransportError('Sign in again.', 401, { detail: 'Sign in again.' }))).toBeNull()
    expect(title(new TransportError('HTTP 400', 400))).toBeNull()
    expect(title(new TransportError('No.', 409, { detail: 'No.' }))).toBeNull()
  })
})

describe('what stands over a device that is there', () => {
  const PHONE: Device = { ...DEVICE, udid: 'B1', name: 'Robin’s iPhone', kind: 'physical', connection: 'usb' }
  const setup: TouchSetup = { state: 'offer', message: '', team: null, team_from: null, last_error: null }
  const looks: ServerHello = { ...HELLO, capabilities: VIEW_ONLY }
  const stands = (more: Partial<Facts>) => {
    const standing = standingOf({
      device: DEVICE, hello: HELLO, encoding: 'h264', decodes: true, touch: null, can: NOTHING_OFFERED, ...more,
    })
    return standing && [standing.key, standing.words.title]
  }

  it('is nothing for one that does all it can, and nothing before the server said', () => {
    expect(stands({})).toBeNull()
    expect(stands({ hello: null })).toBeNull()
    expect(stands({ device: null })).toBeNull()
    expect(stands({ device: { ...DEVICE, state: 'booting' }, hello: looks })).toBeNull()
  })

  it('is the reason the server gave first, then how touching stands, then that one can only look', () => {
    expect(stands({ device: PHONE, hello: { ...looks, fallback_reason: 'No cable', fallback_code: 'wireless' }, touch: setup }))
      .toEqual(['B1:wireless', 'It is connected without a cable'])
    expect(stands({ device: PHONE, hello: { ...looks, fallback_reason: 'Something new' }, touch: setup }))
      .toEqual(['B1:offer', 'Set it up once, and you can touch it'])
    expect(stands({ device: PHONE, hello: looks, touch: 'asked' })).toBeNull()
    expect(stands({ hello: looks })).toEqual(['U1:looks', 'You can only look at this one'])
  })

  it('is, once for a browser, that it shows single pictures of a film', () => {
    expect(stands({ encoding: 'jpeg', decodes: false })).toEqual(['browser:h264', 'Single pictures, not a film'])
    expect(stands({ encoding: 'jpeg', decodes: false, hello: { ...HELLO, encodings: ['jpeg'] } })).toBeNull()
    expect(stands({ encoding: 'jpeg', decodes: true })).toBeNull()
  })

  it('asks how touching stands only for a phone nobody can touch, and an Android device that is slow', () => {
    const slow: ServerHello = { ...HELLO, capabilities: FULL.filter((one) => one !== 'stream_h264') }
    const android: Device = { ...DEVICE, kind: 'android' }
    expect(couldBeTouched({ device: PHONE, hello: looks })).toBe(true)
    expect(couldBeTouched({ device: PHONE, hello: HELLO })).toBe(false)
    expect(couldBeTouched({ device: android, hello: slow })).toBe(true)
    expect(couldBeTouched({ device: DEVICE, hello: slow })).toBe(false)
    expect(couldBeTouched({ device: { ...PHONE, state: 'stalled' }, hello: looks })).toBe(false)
    expect([DEVICE, PHONE, android, null].map(sectionOf)).toEqual(['connectors', 'real_devices', 'android', 'connectors'])
  })
})
