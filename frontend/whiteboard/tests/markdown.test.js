/*
Input: markdown.js run in a node:vm context with a fake window and document
Output: exit code 0 and "markdown.js ok" when every check passes (node:assert throws otherwise)
Processing: Code inside a list item stays one block with its own text, whatever its lines look like; the list goes on after
  it; its indentation and tabs stay; tables and headings in items; lists without code are as before; nothing in a reply becomes HTML of its own
Run: node frontend/whiteboard/tests/markdown.test.js
Changed by: Claude Code
Date: 2026-12-25
*/
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const window = {}
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'markdown.js'), 'utf8'), vm.createContext({ window, document: { addEventListener() {} } }))
const { render } = window.PlovaneMarkdown
const plain = html => html.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&')
const codes = html => [...html.matchAll(/<pre><code>([\s\S]*?)<\/code><\/pre>/g)].map(m => plain(m[1]))
const count = (html, tag) => html.split(`<${tag}>`).length - 1
const indent = (code, by) => code.split('\n').map(l => l && by + l).join('\n')

// Code in a step keeps every line, and the next step is still a step.
const PY = 'import os\n\n\ndef first():\n    return 1\n\n\ndef second():\n    return 2'
const LISTY = '- name: test\n1. not a step\n\n\n# not a heading\n> not a quote'
for (const code of [PY, LISTY, 'const a = 1\n\nconst b = 2']) {
  for (const [open, by, next] of [['1. Create it:\n', '   ', '2. Run it.'], ['1. Create it:\n\n', '   ', '\n2. Run it.'], ['- Create it:\n', '  ', '- Run it.'], ['* Outer\n  - Create it:\n', '    ', '* Run it.']]) {
    const html = render(`${open}${by}\`\`\`python\n${indent(code, by)}\n${by}\`\`\`\n${next}`)
    assert.deepEqual(codes(html), [code], `${open}${code}`)
    assert.equal(count(html, 'li'), open.startsWith('*') ? 3 : 2, `${open}${code}`)
    assert.match(html, /Run it\.<\/li><\/[ou]l>$/)
  }
}
// A line, or the closing fence, that is less indented than the step does not end the code or the list.
let html = render('1. Create it:\n   ```python\nimport os\n\n   x = 1\n```\n2. Run it.')
assert.deepEqual(codes(html), ['import os\n\n   x = 1'])
assert.equal(count(html, 'li'), 2)
// Code that starts on the item's own line, with either fence.
for (const mark of ['```', '~~~']) {
  html = render(`- ${mark}js\n  const a = 1\n\n  const b = 2\n  ${mark}\n- Done.`)
  assert.deepEqual(codes(html), ['const a = 1\n\nconst b = 2'])
  assert.equal(count(html, 'li'), 2)
}
// Cut off in the middle of the code: what came is shown as code.
assert.deepEqual(codes(render('1. Create it:\n   ```js\n   const a = 1\n\n   const b')), ['const a = 1\n\nconst b'])
// A step's code that is never closed ends where the next step starts: the later steps are not swallowed.
for (const [text, code, items] of [
  ['1. Install:\n   ```sh\n   npm install\n2. Start it.\n3. Open it.', 'npm install', 3],
  ['1. Install:\n   ```sh\n   npm install\n\n2. Start it:\n   ```sh\n   npm start\n   ```\n3. Open it.', 'npm install|npm start', 3],
  ['- Install:\n  ```sh\n  npm install\n- Start it.', 'npm install', 2],
  ['1. Install:\n   ```sh\n   npm install\n2. Start it:\n   ```sh\n   npm start\n3. Open it.', 'npm install|npm start', 3],
]) {
  html = render(text)
  assert.deepEqual(codes(html), code.split('|'), text)
  assert.equal(count(html, 'li'), items, text)
}
// The same with the fence at the start of the line.
html = render('1. Install:\n```bash\nnpm i\n2. Start\n3. Open')
assert.deepEqual(codes(html), ['npm i'])
assert.match(html, /<ol start="2"><li>Start<\/li><li>Open<\/li><\/ol>$/)
html = render('1. Install:\n```bash\nnpm i\n\n2. Start:\n```bash\nnpm start\n```\n3. Open')
assert.deepEqual(codes(html), ['npm i', 'npm start'])
assert.match(html, /<ol start="3"><li>Open<\/li><\/ol>$/)
// Code that is closed keeps its numbered lines, and code cut off without a next step stays whole.
assert.deepEqual(codes(render('1. Append this:\n```text\n2. second\n3. third\n```\n2. Run it')), ['2. second\n3. third'])
assert.deepEqual(codes(render('1. One\n2. Two\n\n```yaml\n- a\n5. b')), ['- a\n5. b'])
// Text after the list, at its own margin, is not the code's either.
html = render('1. Install:\n   ```sh\n   npm install\n2. Start it.\n\nThen you are done.')
assert.match(html, /<\/ol><p>Then you are done\.<\/p>$/)
// Three backticks around code on one line are inline code, and what follows is not swallowed.
html = render('- ```npm install```\n- ```npm test``` runs the tests\n\nDone.')
assert.deepEqual(codes(html), [])
assert.equal(html, '<ul><li><code>npm install</code></li><li><code>npm test</code> runs the tests</li></ul><p>Done.</p>')

// Code outside a list, and lists without code, are as before.
assert.deepEqual(codes(render(`Here:\n\n\`\`\`python\n${PY}\n\`\`\`\n`)), [PY])
assert.equal(render('1. One\n\n   more\n2. Two\n   - in\n   - it\n\nAfter'), '<ol><li>One more</li><li>Two<ul><li>in</li><li>it</li></ul></li></ol><p>After</p>')
assert.equal(render('- a\n1. b'), '<ul><li>a</li></ul><ol><li>b</li></ol>')
assert.equal(render('- [x] done\n- [ ] open'), '<ul><li class="md-task"><input type="checkbox" disabled checked> done</li><li class="md-task"><input type="checkbox" disabled> open</li></ul>')

// Copied code is what the AI wrote: a method keeps its indentation, a Makefile its tabs. Only the step's own goes.
const METHOD = '    def pay(self):\n        return 1', MAKE = 'all:\n\techo hi\n\n\ttest a\tb'
for (const code of [METHOD, MAKE]) {
  assert.deepEqual(codes(render(`\`\`\`\n${code}\n\`\`\``)), [code])
  assert.deepEqual(codes(render(`1. Do:\n   \`\`\`\n${indent(code, '   ')}\n   \`\`\`\n2. Next`)), [code])
}
assert.deepEqual(codes(render('- a\n\t- ```js\n\t  if (a)\n\t    b()\n\t  ```')), ['if (a)\n  b()'])
assert.deepEqual(codes(render('1. Do:\n   ```make\n   all:\n\techo hi\n   ```')), ['all:\n\techo hi'])

// A table or a heading in an item is one, and the list goes on after it.
const CELLS = '<div class="md-table"><table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table></div>'
for (const gap of ['', '\n']) assert.equal(render(`1. Compare:\n${gap}   | A | B |\n   |---|---|\n   | 1 | 2 |\n2. Next`), `<ol><li>Compare:${CELLS}</li><li>Next</li></ol>`)
assert.equal(render('- One\n  ## Two\n  three'), '<ul><li>One<h3>Two</h3><p>three</p></li></ul>')
assert.equal(render('- a | b\n  goes on'), '<ul><li>a | b goes on</li></ul>')

// Text of a reply never becomes HTML: in code, in its language name, in an item.
const BAD = '<img src=x onerror=alert(1)>'
for (const text of [`1. ${BAD}\n   \`\`\`${BAD}\n   ${BAD}\n\n\n   ${BAD}\n   \`\`\`\n2. ${BAD}`, `- \`\`\`"><script>\n  ${BAD}\n  \`\`\``, `- \`\`\`${BAD}\`\`\``]) {
  assert.doesNotMatch(render(text), /<(img|script)/, text)
}

console.log('markdown.js ok')
