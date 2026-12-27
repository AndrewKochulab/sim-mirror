// SPDX-License-Identifier: Apache-2.0
/** What is so of a device while its picture is there: what it cannot do yet, and what would let it (`note.ts`). */
import { isReal } from './device-kind'
import { OF_THIS_BROWSER } from './put-away'
import { said, touchWords, wordsOf, type Offers, type Words } from './reasons'
import type { Device, Encoding, ServerHello, TouchSetup } from './protocol.generated'

export interface Facts {
  device: Device | null
  hello: ServerHello | null
  encoding: Encoding | null
  /** This page can show the server's film. */
  decodes: boolean
  /** How touching it stands: `asked` until the server said, null where it is not asked. */
  touch: TouchSetup | 'asked' | null
  can: Offers
}

export interface Standing {
  key: string
  words: Words
}

const lacks = (hello: ServerHello, capability: ServerHello['capabilities'][number]) => !hello.capabilities.includes(capability)

/** Whether how touching it stands is worth asking: a real iPhone nobody can touch, or an Android device without scrcpy. */
export function couldBeTouched({ device, hello }: Pick<Facts, 'device' | 'hello'>): boolean {
  if (device?.state !== 'ready' || !hello) return false
  return device.kind === 'physical' ? lacks(hello, 'input_touch') : device.kind === 'android' && lacks(hello, 'stream_h264')
}

/** The first of what is so, the most in the way first; null when nothing is. */
export function standingOf({ device, hello, encoding, decodes, touch, can }: Facts): Standing | null {
  if (device?.state !== 'ready' || !hello) return null
  const stands = (what: string, words: Words | null) => words && { key: `${device.udid}:${what}`, words }
  const why = hello.fallback_reason
  return stands(hello.fallback_code ?? '', why === null ? null : wordsOf({ text: why, code: hello.fallback_code }, device, can))
    ?? (touch && touch !== 'asked' ? stands(touch.state, touchWords(touch, device, can)) : null)
    ?? (lacks(hello, 'input_touch') && touch !== 'asked' ? stands('looks', lookOnly(hello, device, can)) : null)
    ?? (!decodes && encoding === 'jpeg' && hello.encodings.includes('h264')
      ? { key: `${OF_THIS_BROWSER}h264`, words: said.singlePictures() } : null)
}

function lookOnly(hello: ServerHello, device: Device, can: Offers): Words {
  const why = hello.fallback_reason
  const words = said.viewOnly(why ?? `The ${hello.connector} connector shows the screen but cannot touch it.`, sectionOf(device), can)
  // Nothing went wrong: this is all it does, and once read it may go.
  return why === null ? { ...words, closes: true } : words
}

/** Where what would let it be touched is set. */
export function sectionOf(device: Pick<Device, 'kind' | 'connection'> | null): string {
  return device?.kind === 'android' ? 'android' : isReal(device) ? 'real_devices' : 'connectors'
}
