// SPDX-License-Identifier: Apache-2.0
/**
 * Why a start did not happen, from the error a transport gave: the server's own reason, nothing answering, a link that is
 * spent, or a program that is not SimMirror. A host's transport of its own rejects as it likes; what is not recognised here
 * is said in the words it came with.
 */
import type { ReasonAbout } from './protocol.generated'
import { said, wordsOf, type About, type Offers, type Words } from './reasons'

/** What a page of SimMirror's own answers for a link that lets nobody in any more. */
export const LINK_USED = 'link_used'

interface Answered {
  status?: unknown
  body?: unknown
}

/** An error's words, when the viewer has its own; null when all there is to say is its message. */
export function refusalWords(error: unknown, device: About | null, can: Offers): Words | null {
  const { status, body } = error as Answered
  // `fetch` rejects with a TypeError when nothing answered; a body that is no JSON is nobody's answer but another program's.
  if (error instanceof SyntaxError) return said.otherProgram(can)
  if (error instanceof TypeError) return said.offline(can)
  if (typeof status !== 'number') return null
  const { code, about } = (body ?? {}) as { code?: unknown; about?: ReasonAbout | null }
  // A host's own page may ask somebody to sign in again; one opened from a terminal has a link that was spent.
  if (code === LINK_USED || (status === 401 && can.terminal)) return said.linkUsed(can)
  if (!body || typeof body !== 'object') {
    return status === 404 || status < 400 ? said.otherProgram(can) : status >= 500 ? said.offline(can) : null
  }
  return wordsOf({ text: (error as Error).message, code, about }, device, can)
}
