/*
Input: code-blocks.js through module.exports; whiteboard.js, open-view.js, code-view.js and workbench.js read as text
  (code-view.js also run in a vm with a stub window and document so its highlighter can be called)
Output: exit code 0 and "languages ok" when every check passes (node:assert throws otherwise)
Processing: The board's file languages (backend codegen.py BOARD_EXTENSION_LANGUAGE: java, kotlin, swift, objc, besides
  python, javascript, typescript, cpp) each have a card badge in whiteboard.js and open-view.js (the same text and
  colour in both, and the same as the reader header's badge from code-blocks.js fileBadge), a language and label in
  the code reader (code-view.js) and the editor (workbench.js), and keywords the reader colours.
Run: node frontend/whiteboard/tests/languages.test.js
Changed by: Claude Code
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const CB = require('../code-blocks.js');
const src = f => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');
// An object literal from a source line, e.g. `const LANG_ICONS = {...};`
const literal = (text, name) => {
  const m = new RegExp(`(?:const|let|var)\\s+${name}\\s*=\\s*(\\{[^\\n]*\\})`).exec(text);
  assert.ok(m, `${name} not found`);
  return JSON.parse(JSON.stringify(vm.runInNewContext(`(${m[1]})`)));
};

const BOARD = ['python', 'javascript', 'typescript', 'cpp', 'java', 'kotlin', 'swift', 'objc'];
const SAMPLE = { python: 'a.py', javascript: 'a.js', typescript: 'a.ts', cpp: 'a.cpp', java: 'A.java', kotlin: 'A.kt', swift: 'A.swift', objc: 'A.m' };

// -- Card badges: whiteboard.js and open-view.js agree, and match the reader's header badge --------------------
const cards = literal(src('whiteboard.js'), 'LANG_ICONS');
const open = literal(src('open-view.js'), 'LANG_ICON');
for (const lang of BOARD) {
  assert.ok(cards[lang], `whiteboard.js has no badge for ${lang}`);
  assert.deepEqual(open[lang], cards[lang], `open-view.js badge for ${lang}`);
  const b = CB.fileBadge(SAMPLE[lang]);
  assert.deepEqual([b.text, b.color], cards[lang], `fileBadge(${SAMPLE[lang]})`);
}
assert.deepEqual(CB.fileBadge('ios/Foo.mm'), CB.fileBadge('ios/Foo.m'));
assert.deepEqual(CB.fileBadge('build.gradle.kts'), CB.fileBadge('Main.kt'));
// Badges stay short enough for the card icon slot, and distinct across languages.
for (const lang of BOARD) assert.ok(cards[lang][0].length <= 2, lang);
assert.equal(new Set(BOARD.map(l => cards[l][0])).size, BOARD.length);
// Analysis languages are unchanged: Java/Kotlin/Swift/ObjC are not cut into Python/JS blocks.
assert.equal(CB.languageOf('A.kt'), 'text');
assert.equal(CB.languageOf('A.m'), 'text');

// -- Code reader (code-view.js): language, label and keywords ----------------------------------------------------
const cv = src('code-view.js');
const LANGUAGES = literal(cv.replace(/\n\s+java: 'java'/, " java: 'java'"), 'LANGUAGES');
const LABELS = literal(cv, 'LABELS');
assert.deepEqual({ java: LANGUAGES.java, kt: LANGUAGES.kt, kts: LANGUAGES.kts, swift: LANGUAGES.swift, m: LANGUAGES.m, mm: LANGUAGES.mm },
  { java: 'java', kt: 'kotlin', kts: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc' });
for (const lang of BOARD) assert.ok(LABELS[lang], `code-view.js has no label for ${lang}`);
assert.equal(LABELS.objc, 'Objective-C');

// Run code-view.js with stubs to reach its highlighter.
const node = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => '' : node()), apply: () => node() });
const window = { PlovaneWhiteboard: { render() {}, request: () => Promise.resolve({}), on() {}, board: null }, PlovaneCodeBlocks: CB,
  addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }) };
const ctx = { window, document: node(), localStorage: { getItem: () => null, setItem() {} }, requestAnimationFrame() {}, setTimeout,
  console, getComputedStyle: () => ({}), ResizeObserver: function () { return { observe() {} } }, MutationObserver: function () { return { observe() {} } } };
vm.runInNewContext(cv, ctx);
const hl = (line, lang) => window.PlovaneCodeView.highlight(line, lang, { block: false });
const kw = html => [...html.matchAll(/<span class="tk-kw">([^<]+)<\/span>/g)].map(m => m[1]);
assert.deepEqual(kw(hl('fun main(args: Array<String>) { val x = 1 }', 'kotlin')), ['fun', 'val']);
assert.deepEqual(kw(hl('public final class A extends B { private int n; }', 'java')), ['public', 'final', 'class', 'extends', 'private', 'int']);
assert.deepEqual(kw(hl('guard let x = y else { return nil }', 'swift')), ['guard', 'let', 'else', 'return', 'nil']);
assert.deepEqual(kw(hl('#import "EXNotifications.h"', 'objc')), ['#import']);
assert.deepEqual(kw(hl('@property (nonatomic, strong) id delegate;', 'objc')), ['property', 'nonatomic', 'strong', 'id']);
assert.match(hl('val a = 1 // note', 'kotlin'), /<span class="tk-cm">\/\/ note<\/span>/);
assert.match(hl('String s = "fun";', 'java'), /<span class="tk-str">&quot;fun&quot;<\/span>/);

// -- Editor (workbench.js) ---------------------------------------------------------------------------------------
const wbsrc = src('workbench.js');
const LANG = literal(wbsrc, 'LANG'), LABEL = literal(wbsrc, 'LABEL');
for (const [ext, lang] of Object.entries({ java: 'java', kt: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc' })) {
  assert.equal(LANG[ext], lang, ext);
  assert.ok(LABEL[lang], lang);
}

console.log('languages ok');
