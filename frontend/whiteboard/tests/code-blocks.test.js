/*
Input: code-blocks.js loaded through module.exports
Output: exit code 0 and "code-blocks.js ok" when every check passes (node:assert throws otherwise)
Processing: Checks the import block at the top of Python, JavaScript and TypeScript files (multi-line imports,
  require, docstrings and comments before them), the outline's line ranges, how a long function is cut into
  blocks at blank lines and comments, the block titles (from the comment above, else a verb-object phrase) and the
  reader header's language badge, TypeScript declaration kinds and the clipping of very long lines.
Run: node frontend/whiteboard/tests/code-blocks.test.js
Changed by: Claude Code
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const CB = require('../code-blocks.js');
const L = text => text.replace(/^\n/, '').split('\n');

// -- Languages -----------------------------------------------------------------------------------
assert.equal(CB.languageOf('a/b/x.py'), 'python');
assert.equal(CB.languageOf('x.tsx'), 'typescript');
assert.equal(CB.languageOf('x.mjs'), 'javascript');
assert.equal(CB.languageOf('README.md'), 'text');

// -- Imports: Python -----------------------------------------------------------------------------
const py = L(`
#!/usr/bin/env python3
"""Payments.

Takes money.
"""
from __future__ import annotations

import os
import sys  # for argv
from typing import (
    Any,
    Optional,
)
# local
from .db import connect

LIMIT = 10
`);
assert.deepEqual(CB.importRange(py, 'python'), { start: 6, end: 15, count: 5 });
assert.equal(CB.importRange(L('x = 1\nimport os'), 'python'), null);   // imports must lead the file
assert.equal(CB.importRange(L('def f():\n    import os'), 'python'), null);

// -- Imports: JavaScript ---------------------------------------------------------------------------
const js = L(`
// Server entry
'use strict'
const fs = require('fs')
const { join,
  resolve } = require('path')
import express from 'express'
import {
  a,
  b,
} from './lib.js'
import './side-effect.css'

const app = express()
`);
assert.deepEqual(CB.importRange(js, 'javascript'), { start: 3, end: 11, count: 5 });
assert.equal(CB.importRange(L("const x = 1\nconst fs = require('fs')"), 'javascript'), null);
assert.equal(CB.importRange(L("import('./lazy.js')"), 'javascript'), null);

// -- Imports: TypeScript ---------------------------------------------------------------------------
const ts = L(`
/**
 * Types and helpers.
 */
import type { User } from './types'
import * as path from 'node:path'
import fs = require('fs')
export { helper } from './helper'

export function main(): void {}
`);
assert.deepEqual(CB.importRange(ts, 'typescript'), { start: 4, end: 7, count: 4 });

// -- The comment or docstring that opens a file ------------------------------------------------
assert.deepEqual(CB.headerRange(py, 'python'), { start: 2, end: 5, text: 'Payments' });
assert.deepEqual(CB.headerRange(ts, 'typescript'), { start: 1, end: 3, text: 'Types and helpers' });
assert.deepEqual(CB.headerRange(L('/*\nInput: x\nOutput: y\nProcessing: Draws the board. More.\nDate: 2026\n*/\nlet a'), 'javascript'), { start: 1, end: 6, text: 'Draws the board' });
assert.equal(CB.headerRange(L('import os\n"""late"""'), 'python'), null);

// -- Outline -------------------------------------------------------------------------------------
const pyOutline = CB.outline(L(`
import os

@decorator
def load(path):
    text = """
not code
"""
    return text

class Store:
    def get(self, key):
        return key

    async def put(self, key,
                  value):
        pass

def after():
    pass
`), 'python');
assert.deepEqual(pyOutline.map(i => [i.name, i.kind, i.start, i.end, i.depth]), [
  ['load', 'function', 3, 8, 0], ['Store', 'class', 10, 16, 0], ['get', 'method', 11, 12, 1], ['put', 'method', 14, 16, 1], ['after', 'function', 18, 19, 0],
]);

const jsOutline = CB.outline(L(`
export async function load(url, opts = {}) {
  const re = /}/g
  const s = \`\${'}'}\`
  return fetch(url)
}

const add = (a, b) => a + b

class Cart extends Base {
  total() {
    return this.items.reduce((s, i) => s + i, 0)
  }
  static from(list) {
    if (!list) { return null }
    return new Cart(list)
  }
}

const handler = async (req) => {
  return req
}
`), 'javascript');
assert.deepEqual(jsOutline.map(i => [i.name, i.kind, i.start, i.end]), [
  ['load', 'function', 1, 5], ['add', 'function', 7, 7], ['Cart', 'class', 9, 17], ['total', 'method', 10, 12], ['from', 'method', 13, 16], ['handler', 'function', 19, 21],
]);

// -- Blocks in a long function ---------------------------------------------------------------------------
const longPy = L(`
def checkout(cart, user):
    """Charge the user for the cart."""
    if not user:
        raise ValueError("no user")
    total = 0

    # Add up every line, with tax
    for item in cart.items:
        total += item.price
        total += item.tax
        log(item)

    rows = self.db.fetch_rows(user.id)
    seen = set()
    for row in rows:
        seen.add(row.id)

    payment = Payment(total)
    payment.save()
    receipt = build_receipt(
        payment,
        rows,
    )

    # Tell the user
    send_email(user, receipt)
    notify(user)
    audit(user)
    return receipt
`);
const fn = CB.outline(longPy, 'python')[0];
assert.equal(fn.end - fn.start + 1, 29);
const blocks = CB.splitBlocks(longPy, fn, 'python');
assert.deepEqual(blocks.map(b => [b.start, b.end, b.title, b.from]), [
  [3, 5, 'Handle missing user', 'code'],
  [7, 11, 'Add up every line, with tax', 'comment'],
  [13, 16, 'Fetch rows', 'code'],
  [18, 23, 'Create payment', 'code'],
  [25, 29, 'Tell the user', 'comment'],
]);
// Short functions are not split; nor is a long one with nowhere to cut.
assert.deepEqual(CB.splitBlocks(longPy, { ...fn, end: 20 }, 'python'), []);
const noGaps = ['def f():', ...Array.from({ length: 30 }, (_, i) => `    x${i} = ${i}`)];
assert.deepEqual(CB.splitBlocks(noGaps, CB.outline(noGaps, 'python')[0], 'python'), []);

const longJs = L(`
function render(state) {
  const items = state.items.filter(Boolean)
  const total = items.length
  let html = ''

  // Draw the header
  html += '<h1>'
  html += state.title
  html += '</h1>'

  for (const item of items) {
    html += item.name
    html += '<br>'
  }

  if (!total) {
    html += 'Nothing here'
    return html
  }

  const footer = makeFooter(total)
  html += footer
  html += '<hr>'
  html += '<p>end</p>'
  return html
}
`);
const jsBlocks = CB.splitBlocks(longJs, CB.outline(longJs, 'javascript')[0], 'javascript');
assert.deepEqual(jsBlocks.map(b => [b.start, b.end, b.title]), [
  [2, 4, 'Filter items'], [6, 9, 'Draw the header'], [11, 14, 'Loop over items'], [16, 19, 'Handle missing total'], [21, 25, 'Make footer'],
]);

// analyse(): a long function nested in a long one gets its own blocks, each inside one block of its parent.
const nested = ['def outer():', '    x = load()', '    y = parse(x)', '    z = 1', '', ...longPy.map(l => '    ' + l), '', '    # Finish up', '    save(x)', '    close(y)', '    done(z)']
const all = CB.analyse(nested, 'python');
const outerBlocks = all.blocks.filter(b => b.fn === 'outer'), innerBlocks = all.blocks.filter(b => b.fn === 'checkout');
assert.deepEqual(outerBlocks.map(b => b.title), ['Load x', 'Define checkout', 'Finish up']);
assert.equal(innerBlocks.length, 5);
assert.ok(innerBlocks.every(b => b.start > outerBlocks[1].start && b.end <= outerBlocks[1].end));
assert.deepEqual(all.blocks.map(b => b.start), [...all.blocks.map(b => b.start)].sort((a, b) => a - b));
assert.equal(all.imports, null);

// Named callbacks are outline items: event listeners and route handlers.
const cb = CB.outline(L(`
document.addEventListener('pointerdown', e => {
  start(e)
})
app.get('/users', async (req, res) => {
  res.send(1)
})
`), 'javascript');
assert.deepEqual(cb.map(i => [i.name, i.start, i.end]), [['on pointerdown', 1, 3], ['get /users', 4, 6]]);

// -- Titles ------------------------------------------------------------------------------------------
const P = CB.phrase;
assert.equal(P('data = json.loads(text)'), 'Parse data');
assert.equal(P('user = await getUserById(id);'), 'Get user by id');
assert.equal(P('results = []'), 'Start results');
assert.equal(P('for i in range(len(rows)):'), 'Loop over rows');
assert.equal(P('for (let i = 0; i < items.length; i++) {'), 'Loop over items');
assert.equal(P('while True:'), 'Repeat until done');
assert.equal(P('with open(path) as f:'), 'Open path');
assert.equal(P('self.items.append(x)'), 'Add to items');
assert.equal(P('console.log("hi")'), 'Log progress');
assert.equal(P('return None'), 'Return early');
assert.equal(P('return build_response(rows)'), 'Return build response');
assert.equal(P('raise ValueError("bad")'), 'Raise ValueError');
assert.equal(P('throw new HttpError(404)'), 'Throw HttpError');
assert.equal(P('if (!config.ready) {'), 'Handle missing config ready');
assert.equal(P('if isinstance(value, str):'), 'Check type of value');
assert.equal(P('const { a, b } = props'), 'Unpack props');
assert.equal(P('count += 1'), 'Add to count');
assert.equal(P('try:', ['conn = connect(url)']), 'Try to connect conn');
assert.equal(P('switch (action.type) {'), 'Choose by action type');
assert.equal(P('def helper(x):'), 'Define helper');
assert.equal(CB.commentTitle('# Step 2: load the config. Then cache it'), 'Load the config');
assert.equal(CB.commentTitle('// eslint-disable-next-line no-console'), '');
assert.equal(CB.commentTitle('# ---------------'), '');
assert.equal(CB.commentTitle('/* Build the index */'), 'Build the index');
assert.ok(CB.commentTitle('# ' + 'word '.repeat(30)).length <= 57);
assert.equal(CB.words('fetchHTTPRows'), 'fetch HTTP rows');

// -- Labelled doc comments above a definition ------------------------------------------------------------
const docPy = L(`
import json

# -- Parsing ---------------------------------
# Input: text (str)
# Output: Any
# Processing: Parse a model's JSON reply, tolerating a \`\`\`json fence
#   around it.
# Changed by: Claude Code
# Date: 2026-11-09
@cache
def parse_model_json(text):
    return json.loads(text)

# Just a note, not a doc block
def plain():
    pass

class Box:
    # Input: none
    # Output: int
    def size(self):
        return 1
`);
const pyDocs = CB.docComments(docPy, 'python');
assert.deepEqual(pyDocs.map(d => [d.start, d.end, d.def, d.indent]), [[4, 9, 10, 0], [19, 20, 21, 4]]);
assert.equal(pyDocs[0].text, "Parse a model's JSON reply, tolerating a ```json fence around it");
assert.equal(pyDocs[0].fields['changed by'], 'Claude Code');
assert.equal(pyDocs[1].text, 'int'); // no Processing: falls back to Output
assert.deepEqual(CB.analyse(docPy, 'python').docs.map(d => d.def), [10, 21]);

const docJs = L(`
// Input: name (string)
// Output: number
// Processing: A steady hue for an agent.
// Changed by: Claude Code
// Date: 2026-11-18
function hue(name) { return 1 }

  /**
   * Input: b (object)
   * Output: string
   * Processing: The project path a block stands for, if any.
   * Changed by: Claude Code
   */
  const pathOf = b => {
    return b.path
  }

/* a closed comment */
// Input: only one label
function lonely() {}
`);
const jsDocs = CB.docComments(docJs, 'javascript');
assert.deepEqual(jsDocs.map(d => [d.start, d.end, d.def, d.text]), [
  [1, 5, 6, 'A steady hue for an agent'],
  [8, 13, 14, 'The project path a block stands for, if any'],
]);
// A docstring-looking comment inside a Python string is not a doc block; plain text has none.
assert.deepEqual(CB.docComments(L(`
s = """
# Input: x
# Output: y
"""
def f():
    pass
`), 'python'), []);
assert.deepEqual(CB.docComments(['# Input: a', '# Output: b', 'def f(): pass'], 'text'), []);

// -- The reader header's badge: the card's language icon text, never an unreadable glyph ------------------------
assert.deepEqual(CB.fileBadge('cli/app.py'), { text: 'Py', color: '#9CC8FF' });
assert.equal(CB.fileBadge('frontend/whiteboard/code-view.js').text, 'JS');
assert.equal(CB.fileBadge('src/App.TSX').text, 'TS');
assert.equal(CB.fileBadge('kernels/add.cu').text, 'C+');
assert.equal(CB.fileBadge('frontend/landing/landing.css').text, '#');
assert.equal(CB.fileBadge('README.md').text, '¶');
assert.equal(CB.fileBadge('Makefile').text, '≡');
assert.equal(CB.fileBadge('').text, '≡');

// -- TypeScript declarations: interfaces, enums, namespaces and object types get their own kind ----------------
const tsDecl = L(`
declare module "node:quic" {
    import { Writer } from "node:stream/iter";
    function listen(onsession: OnSession, options?: SessionOptions): Promise<QuicEndpoint>;
    interface ListEndpointsOptions {
        all?: boolean;
    }
    class QuicEndpoint {
        close(): Promise<void>;
    }
    namespace QuicEndpoint {
        interface Stats {
            bytes: bigint;
        }
    }
    namespace constants {
        const enum cc {
            RENO = "reno",
            CUBIC = "cubic",
        }
    }
    export type Pair = {
        a: number;
    };
    namespace a.b {
        function inner() {
            return 1;
        }
    }
}
`);
assert.deepEqual(CB.outline(tsDecl, 'typescript').map(i => [i.name, i.kind, i.start, i.end, i.depth]), [
  ['ListEndpointsOptions', 'interface', 4, 6, 0], // the bodiless declaration above does not swallow this brace
  ['QuicEndpoint', 'class', 7, 9, 0],
  ['QuicEndpoint', 'namespace', 10, 14, 0],
  ['Stats', 'interface', 11, 13, 1],
  ['constants', 'namespace', 15, 20, 0],
  ['cc', 'enum', 16, 19, 1],
  ['Pair', 'type', 21, 23, 0],
  ['a.b', 'namespace', 24, 28, 0],
  ['inner', 'function', 25, 27, 1], // a function in a namespace stays a function, not a method
]);
// A quoted `declare module "x"` wrapper is not an item (it would push every definition a level down the jump list),
// and the declaration kinds are never cut into blocks.
assert.ok(!CB.outline(tsDecl, 'typescript').some(i => /node:quic/.test(i.name)));
const longIface = ['interface Big {', ...Array.from({ length: 40 }, (_, i) => `    f${i}: number;${i % 5 === 4 ? '\n' : ''}`).join('\n').split('\n'), '}'];
assert.deepEqual(CB.analyse(longIface, 'typescript').blocks, []);
// JavaScript has no enum or namespace keywords; C++ namespaces and enum classes get their kinds.
assert.deepEqual(CB.outline(L(`
namespace geo {
enum class Shape { Circle, Square };
int area(int w) {
  return w * w;
}
}
`), 'cpp').map(i => [i.name, i.kind, i.depth]), [['geo', 'namespace', 0], ['Shape', 'enum', 1], ['area', 'function', 1]]);
assert.deepEqual(CB.outline(['const enumValue = (x) => {', '  return x', '}'], 'javascript').map(i => [i.name, i.kind]), [['enumValue', 'function']]);

// -- Very long lines: a minified bundle shows its start and how much is left out -----------------------------------
assert.deepEqual(CB.clipLine('short line'), { head: 'short line', hidden: 0 });
assert.equal(CB.clipLine('x'.repeat(1250)).hidden, 0); // a little over the limit is drawn whole
const bundle = ('var a=1,b=function(){return a};').repeat(400); // 12,800 characters
const clipped = CB.clipLine(bundle);
assert.ok(clipped.head.length <= CB.LONG_LINE && clipped.head.length > CB.LONG_LINE * 7 / 8);
assert.ok(/[ ,;)}\]]$/.test(clipped.head)); // cut after a separator, not mid-word
assert.equal(clipped.head.length + clipped.hidden, bundle.length);
assert.deepEqual(CB.clipLine('y'.repeat(5000), 1000), { head: 'y'.repeat(1000), hidden: 4000 }); // no separator: cut at the limit
assert.deepEqual(CB.clipLine(undefined), { head: '', hidden: 0 });

console.log('code-blocks.js ok');
