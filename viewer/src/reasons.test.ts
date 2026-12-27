// SPDX-License-Identifier: Apache-2.0
/** What the viewer says of each reason, and that each leaves a person with a way on. */
import { describe, expect, it } from 'vitest'

import { REASON_CODES, TOUCH_SETUP_STATES, type ReasonAbout, type ReasonCode, type TouchSetup } from './protocol.generated'
import { NOTHING_OFFERED, said, touchWords, wordsOf, type About, type Offers, type Words } from './reasons'

const EVERYTHING: Offers = { settings: true, pick: true, beside: true, terminal: true, mac: true }
const PHONE: About = { name: 'Robin’s iPhone', kind: 'physical', connection: 'usb' }
const IPAD: About = { ...PHONE, name: 'Kim’s iPad' }
const SIMULATOR: About = { name: 'iPhone Air', kind: 'simulator', connection: null }
const about = (more: Partial<ReasonAbout> = {}): ReasonAbout =>
  ({ app: null, agent: null, other: null, device: null, udid: null, count: null, ...more })
const of = (code: ReasonCode, can = EVERYTHING, more: Partial<ReasonAbout> | null = null, device: About | null = PHONE) =>
  wordsOf({ text: 'as the server says it', code, about: more && about(more) }, device, can)!
const labels = (words: Words) => words.ways.map((way) => way.label)

/** One sentence, what it means, and one or two ways on -- the last of two the one that helps, or a cross. */
function complete(words: Words): void {
  expect(words.title).toMatch(/^[^.!]+\.?$/)
  expect(words.title.length).toBeLessThanOrEqual(60)
  expect(words.ways.length).toBeLessThanOrEqual(2)
  expect(words.ways.length > 0 || words.closes || words.going).toBeTruthy()
  expect(words.ways.filter((way) => way.main).length).toBeLessThanOrEqual(1)
  if (words.ways.length === 2) expect(words.ways[1].main).toBe(true)
  for (const way of words.ways) expect(way.data || way.href).toBeTruthy()
}

describe('a reason with a code', () => {
  it.each(REASON_CODES)('%s is one sentence with one way on, and at most two buttons, whatever can be offered', (code) => {
    for (const can of [EVERYTHING, NOTHING_OFFERED]) {
      for (const more of [null, { app: 'Groceries', agent: 'Codex', other: 'Claude', device: 'Pixel 10', udid: 'C1', count: 2 }]) {
        const words = of(code, can, more)
        complete(words)
        expect(words.full).toBe('as the server says it')
      }
    }
  })

  it('is said as the server wrote it when it has no code, or one this viewer does not know', () => {
    expect(wordsOf({ text: 'x' }, null, EVERYTHING)).toBeNull()
    expect(wordsOf({ text: 'x', code: null }, null, EVERYTHING)).toBeNull()
    expect(wordsOf({ text: 'x', code: 'on_the_moon' }, null, EVERYTHING)).toBeNull()
  })

  it('calls the device what it is, and an app and an agent by name', () => {
    expect(of('locked').title).toBe('The phone is locked')
    expect(of('locked', EVERYTHING, null, IPAD).title).toBe('The iPad is locked')
    expect(of('text_refused', EVERYTHING, null, SIMULATOR).title).toBe('The device did not take the text')
    expect(of('text_refused').title).toBe('The phone did not take the text')
    expect(of('app_crashed', EVERYTHING, { app: 'Groceries' })).toMatchObject({ title: 'Groceries closed by itself', more: 'as the server says it' })
    expect(of('app_hangs', EVERYTHING, { app: 'Groceries', count: 10 }).more).toBe('For 10 seconds now.')
    expect(of('agent_waits', EVERYTHING, { agent: 'Codex', other: 'Claude' })).toMatchObject({ title: 'Claude wants this one too' })
    expect(labels(of('agent_waits', EVERYTHING, { agent: 'Codex' }))).toEqual(['Let Codex finish'])
  })

  it('counts what runs, and lets one more in where the settings can be changed', () => {
    expect(of('too_many').title).toBe('Too many devices run already')
    expect(of('too_many', EVERYTHING, { count: 1 }).title).toBe('One device runs already')
    const two = of('too_many', EVERYTHING, { count: 2 })
    expect([two.title, labels(two)]).toEqual(['Two devices run already', ['Allow three', 'Look again']])
    expect(two.ways[0].data).toEqual({ smv: 'change', smvPath: 'device.max_booted', smvValue: '3' })
    expect(of('too_many', EVERYTHING, { count: 12 }).title).toBe('12 devices run already')
    expect(labels(of('too_many', NOTHING_OFFERED, { count: 2 }))).toEqual(['Look again'])
  })

  it('offers only what leads somewhere here', () => {
    expect(labels(of('in_use'))).toEqual(['Look again', 'Take another one'])
    expect(labels(of('in_use', NOTHING_OFFERED))).toEqual(['Look again'])
    expect(labels(of('switched_off'))).toEqual(['Switch them on'])
    expect(labels(of('unchosen', NOTHING_OFFERED))).toEqual(['Look again'])
    expect(of('camera_denied').ways[0].href).toContain('Privacy_Camera')
    expect(labels(of('camera_denied', NOTHING_OFFERED))).toEqual(['Look again'])
    const gone = { agent: 'Codex', device: 'Pixel 10', udid: 'C1' }
    expect(of('agent_moved', EVERYTHING, gone).ways[1].data).toEqual({ smvUdid: 'C1', smvNoteClose: '' })
    expect(labels(of('agent_moved', NOTHING_OFFERED, gone))).toEqual(['All right'])
    const helper = wordsOf({ text: 'It is old. Build it again with `sim-mirror helper build`.', code: 'helper_version' }, null, EVERYTHING)!
    expect(helper.ways[0].data).toEqual({ smv: 'copy', smvCopy: 'sim-mirror helper build' })
    expect(labels(of('helper_version'))).toEqual(['Try again'])
  })
})

describe('what the viewer says of itself', () => {
  it('is complete as well, for every kind of device', () => {
    const mac: About = { name: 'Groceries', kind: 'mac', connection: null }
    for (const can of [EVERYTHING, NOTHING_OFFERED]) {
      for (const words of [
        said.starting('iPhone Air'), said.lost('It stopped answering.'), said.failed('No.'), said.hidden(), said.offline(can),
        said.otherProgram(can), said.noDevice(), said.viewOnly('No helper.', 'connectors', can), said.singlePictures(),
        said.youHold(PHONE), said.switching(), said.plainly('Kept'),
        ...[null, PHONE, SIMULATOR, mac].flatMap((device) => [said.stopped(device), said.letGo(device)]),
      ]) complete(words)
    }
    expect([said.stopped(mac), said.stopped(PHONE), said.stopped(SIMULATOR)].flatMap(labels)).toEqual(['Open the app', 'Show it', 'Start it'])
    expect([said.letGo(mac), said.letGo(PHONE), said.letGo(null)].map((words) => words.more))
      .toEqual(['The app stays open.', 'It is as it was before.', 'It keeps running for next time.'])
    complete(said.linkUsed(EVERYTHING))
    // In somebody's page there is no terminal, and nothing in the view can let anybody in again.
    expect(said.linkUsed(NOTHING_OFFERED).ways).toEqual([])
    expect([said.linkUsed(NOTHING_OFFERED).command, said.offline(NOTHING_OFFERED).command]).toEqual([undefined, undefined])
  })

  it('names how touching stands, for an iPhone and for an Android phone, and nothing where it can be touched', () => {
    const android: About = { name: 'Galaxy S25', kind: 'android', connection: 'usb' }
    const setup = (state: TouchSetup['state']): TouchSetup => ({ state, message: 'why', team: null, team_from: null, last_error: null })
    for (const state of TOUCH_SETUP_STATES) {
      for (const device of [PHONE, android]) {
        for (const can of [EVERYTHING, NOTHING_OFFERED]) {
          const words = touchWords(setup(state), device, can)
          if (state === 'ready' || state === 'not_needed') expect(words).toBeNull()
          else complete(words!)
        }
      }
    }
    expect(touchWords(setup('offer'), android, EVERYTHING)!.title).toBe('It shows a few pictures a second')
    expect(touchWords(setup('failed'), PHONE, EVERYTHING)).toMatchObject({ title: 'The helper could not start', more: 'why', tone: 'bad' })
  })
})

describe('what is said of a film', () => {
  const capture = (busiest_fps: number) => ({ fps: 60, pictures: 90, busiest_fps, longest_gap_ms: 800, stutters: true })

  it('that stopped by itself leads to the film, and to the setting where there is one', () => {
    const words = said.limit('r1', '5 minutes', EVERYTHING)
    complete(words)
    expect(labels(words)).toEqual(['Allow longer', 'Look at it'])
    const alone = said.limit('r1', '5 minutes', NOTHING_OFFERED)
    expect([labels(alone), alone.more, alone.closes]).toEqual([['Look at it'], 'The film is kept.', true])
  })

  it('that stutters says what was sent, and that a cable helps where there is none', () => {
    const wireless = { ...IPAD, connection: 'network' } as About
    expect(said.stutters('r1', capture(3), wireless).more).toBe('This iPad sent 3 pictures a second. On the cable it sends 60.')
    for (const device of [PHONE, SIMULATOR, null]) {
      const words = said.stutters('r1', capture(1), device)
      complete(words)
      expect(words.more).toBe('The screen sent 1 picture a second. For a smooth film it takes 60.')
    }
  })

  it('that could not be made is not lost, and the Finder shows it where there is one', () => {
    expect(labels(said.notMade('r1', 'why'))).toEqual(['Show it in Finder'])
    complete(said.notMade(null, 'why'))
    complete(said.whatToFilm())
  })
})
