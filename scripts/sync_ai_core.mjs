// Puts the shared AI layer (ai-core of Bahrom787/ai-code-editor) into both versions of SelfDev.
//
//   node scripts/sync_ai_core.mjs <path to ai-core>
//
// The desktop app gets the Python version as it is. The web app has no build step, so the TypeScript
// version is written as plain JavaScript: only the types are taken out. Do not edit the copies here:
// change ai-core and run this again. tests/library_core.test.js compares them with MANIFEST.json.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

if (!process.argv[2]) { console.error('usage: node scripts/sync_ai_core.mjs <path to ai-core>'); process.exit(2) }
const core = resolve(process.argv[2]), root = fileURLToPath(new URL('../', import.meta.url))
const target = join(root, 'web/vendor/ai-core')
mkdirSync(target, { recursive: true })
for (const name of readdirSync(target)) if (/\.js$|^MANIFEST\.json$/.test(name)) rmSync(join(target, name))
const files = {}
for (const name of readdirSync(join(core, 'ts/src')).filter(n => n.endsWith('.ts')).sort()) {
  const source = readFileSync(join(core, 'ts/src', name), 'utf8').replaceAll('\r\n', '\n')
  const script = stripTypeScriptTypes(source, { mode: 'strip' }).replaceAll(/(from '\.\/[\w-]+)\.ts'/g, "$1.js'").replaceAll(/[ \t]+$/gm, '').replaceAll(/\n{3,}/g, '\n\n')
  const to = name.replace(/\.ts$/, '.js')
  writeFileSync(join(target, to), script)
  files[to] = createHash('sha256').update(script).digest('hex')
}
const version = readFileSync(join(core, 'VERSION'), 'utf8').trim()
writeFileSync(join(target, 'MANIFEST.json'), `${JSON.stringify({ note: 'ai-core from Bahrom787/ai-code-editor without its types. Do not edit here: run scripts/sync_ai_core.mjs.', version, files }, null, 2)}\n`)
execFileSync(process.execPath, [join(core, 'tools/sync.mjs'), 'python', join(root, 'library/ai_core')], { stdio: 'inherit' })
console.log(`web/vendor/ai-core: ai-core ${version}, ${Object.keys(files).length} files`)
