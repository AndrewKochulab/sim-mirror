// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest'

import { film, FILE, picture } from '../../test-support/kept'
import { elapsed, isPrCopy } from '../kept'
import { isPicture, kindOf, makerOf, measuresOf, sizeOf, titleOf, whenOf } from './kept-words'

describe('what was kept', () => {
  it('has a time and a size as a person reads them', () => {
    expect([elapsed(-5), elapsed(7900), elapsed(750_000)]).toEqual(['0:00', '0:07', '12:30'])
    expect([sizeOf(10), sizeOf(40_000), sizeOf(4_300_000)]).toEqual(['1 KB', '40 KB', '4.3 MB'])
    expect(measuresOf(FILE)).toBe('900 × 1952, 4.3 MB')
    // A film kept as it was recorded has no pixel size to say.
    expect(measuresOf({ ...FILE, width: 0, height: 0 })).toBe('4.3 MB')
  })

  it('is called what it was called, or what it is of, and says who made it where that is not a person here', () => {
    expect([titleOf(film()), titleOf(film({ title: null })), titleOf(picture({ title: null }))])
      .toEqual(['Share a list', 'Test iPhone, recorded', 'Test iPhone, the screen'])
    expect([makerOf(film()), makerOf(film({ by: 'Claude' })), makerOf(film({ by: undefined }))]).toEqual([null, 'Claude', null])
    // An older server does not say what it is: all it has are films.
    expect([isPicture(film({ kind: undefined })), isPicture(picture())]).toEqual([false, true])
  })

  it('names its files, and the small copy among them', () => {
    const copy = { ...FILE, name: 'f1.pr.mp4' }
    expect([isPrCopy(film(), FILE), isPrCopy(film(), copy)]).toEqual([false, true])
    expect([kindOf(film(), FILE), kindOf(film(), copy)]).toEqual(['MP4', 'MP4 for a pull request'])
  })

  it('was made at a time somebody would say', () => {
    const now = new Date(2026, 5, 10, 15, 0).getTime()
    const at = (...when: [number, number, number, number, number]) => whenOf(picture({ started_at: new Date(...when).toISOString() }), now)
    expect([at(2026, 5, 10, 14, 59), at(2026, 5, 10, 9, 5), at(2026, 5, 9, 23, 59), at(2026, 5, 8, 9, 5), at(2025, 11, 31, 9, 5)])
      .toEqual([whenOf(picture({ started_at: new Date(now - 60_000).toISOString() }), now), 'Today, 09:05', 'Yesterday, 23:59', '8 June, 09:05', '31 December 2025, 09:05'])
    // A film is as old as its end.
    expect(whenOf(film({ started_at: new Date(now - 90_000).toISOString(), duration_ms: 60_000 }), now)).toBe('Just now')
    expect(whenOf(film({ started_at: 'some day' }), now)).toBe('')
  })
})
