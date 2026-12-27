// SPDX-License-Identifier: Apache-2.0
// The page of states (`states/`): `npm run states` opens it, `npm run states:build` writes it into one file,
// `states-dist/index.html`, that any browser opens by itself: no server, no address of ours, nothing loaded. Neither is
// part of the package.
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const here = import.meta.dirname

/** Script and sheets into the page itself: a page opened from a folder may not load a module. */
function oneFile(): Plugin {
  return {
    name: 'one-file',
    enforce: 'post',
    generateBundle(_, bundle) {
      const page = bundle['index.html']
      if (page?.type !== 'asset') return
      let html = String(page.source)
      for (const [name, part] of Object.entries(bundle)) {
        if (part === page) continue
        const [tag, inside] = part.type === 'chunk'
          ? [new RegExp(`<script[^>]*${name}[^>]*></script>`), `<script type="module">${part.code.replaceAll('</script', '<\\/script')}</script>`]
          : [new RegExp(`<link[^>]*${name}[^>]*>`), `<style>${part.source}</style>`]
        html = html.replace(tag, () => inside)
        delete bundle[name]
      }
      page.source = html
    },
  }
}

export default defineConfig({
  root: resolve(here, 'states'),
  base: './',
  build: { rollupOptions: { output: { inlineDynamicImports: true } }, outDir: resolve(here, 'states-dist'), emptyOutDir: true, assetsInlineLimit: () => true, modulePreload: false },
  plugins: [oneFile()],
})
