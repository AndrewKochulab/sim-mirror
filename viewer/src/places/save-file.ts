// SPDX-License-Identifier: Apache-2.0
/** Save a file where the browser keeps what it downloads. */

/** A browser may still be reading the address when the press is over. */
const KEEPS_MS = 60_000

export function saveFile(file: Blob, name: string): void {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(file)
  link.download = name
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), KEEPS_MS)
}
