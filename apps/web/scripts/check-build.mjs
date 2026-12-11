import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import { JSDOM } from 'jsdom'

const dist = new URL('../dist/', import.meta.url)
const read = (path) => readFile(new URL(path, dist))
const { window } = new JSDOM(await read('index.html'), { url: 'https://bitelens.example/' })
const { document } = window
assert.equal(document.documentElement.lang, 'es-AR')

const manifestPath = document.querySelector('link[rel="manifest"]')?.getAttribute('href')
assert.equal(manifestPath, '/manifest.webmanifest')
const manifest = JSON.parse(await read(manifestPath.slice(1)))
assert.equal(manifest.id, '/')
assert.equal(manifest.start_url, '/')
assert.equal(manifest.scope, '/')
assert.equal(manifest.name, 'Bite Lens')
assert.equal(manifest.short_name, manifest.name)
assert.equal(manifest.display, 'standalone')
assert.equal(document.querySelector('meta[name="theme-color"]')?.content, manifest.theme_color)

async function checkPng(path, size) {
  assert.ok(path?.startsWith('/icons/'), 'Expected a local icon URL')
  const data = await read(path.slice(1))
  assert.equal(data.toString('hex', 0, 8), '89504e470d0a1a0a', path)
  assert.equal(data.readUInt32BE(16), size, path)
  assert.equal(data.readUInt32BE(20), size, path)
}

for (const size of [192, 512]) {
  const icon = manifest.icons.find(({ sizes }) => sizes === `${size}x${size}`)
  assert.equal(icon?.type, 'image/png')
  assert.ok(icon.purpose.split(' ').includes('maskable'))
  await checkPng(icon.src, size)
}
await checkPng(document.querySelector('link[rel="apple-touch-icon"]')?.getAttribute('href'), 180)

const assets = await readdir(new URL('assets/', dist))
for (const asset of assets.filter((name) => name.endsWith('.js'))) {
  assert.doesNotMatch((await read(`assets/${asset}`)).toString(), /\/auth\/(dev-login|csrf)/, asset)
}
console.log('Production manifest and icons verified. Development sign-in adapter excluded.')
