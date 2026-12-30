#!/usr/bin/env node
// Run from any directory: node tools/copy/extract-strings.mjs
// JSON Lines, one source occurrence per row. This is a conservative inventory,
// not a lint rule: static analysis cannot decide whether every JS literal is
// rendered, nor enumerate runtime/user/server values.
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const source = resolve(root, 'apps/web/src');

function* files(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name, 'en'))) {
    const path = resolve(dir, entry.name);
    if (entry.isDirectory()) {
      if (!['generated', 'test', 'tests', '__tests__'].includes(entry.name)) yield* files(path);
    } else if (/\.(vue|ts)$/.test(entry.name) && !/\.(test|spec|d)\.ts$/.test(entry.name)) {
      yield path;
    }
  }
}

// Keep source offsets so multiline text/attributes/expressions have real lines.
function extract(file, input) {
  const rows = [];
  const seen = new Set();
  function add(kind, value, offset) {
    const text = kind === 'literal' ? value : value.trim().replace(/\s+/g, ' ');
    if (!text) return;
    const line = input.slice(0, offset).split('\n').length;
    const key = JSON.stringify([line, kind, text]);
    if (seen.has(key)) return;
    seen.add(key);
    rows.push({ file, line, kind, text });
  }

  function literals(code, offset) {
    // Comments and strings are matched in source order so apostrophes in
    // comments do not swallow later copy. Keep even single-word literals:
    // option values, error codes and labels often use the same syntax.
    const lex = /\/\*[\s\S]*?\*\/|\/\/[^\n]*|"(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*'|`(?:\\[\s\S]|[^`\\])*`/g;
    for (const m of code.matchAll(lex)) {
      if (!m[0].startsWith('/')) add('literal', m[0].slice(1, -1), offset + m.index);
    }
    // Include formatter expressions, even if they have no literal text.
    const format = /[^\n]*(?:\b(?:Intl\.(?:DateTimeFormat|RelativeTimeFormat|NumberFormat)|toLocale(?:Date|Time)?String|toISOString|format\w*(?:Date|Time|Quantity|Unit|Money|Price|Currency|Duration|Amount)|(?:relative|format|display)\w*(?:date|time|quantity|unit|money|price|currency|duration|amount))\b)[^\n]*/gi;
    for (const m of code.matchAll(format)) add('format', m[0], offset + m.index);
    // Direct concatenations (including a literal space) may be formatters
    // without a format* helper name, e.g. amount + ' ' + unit.
    for (const m of code.matchAll(/[^\n]*(?:\+|\$\{)[^\n]*(?:unit|duration|amount|currency|expiry|date|quantity|count)[^\n]*/gi)) {
      add('format candidate', m[0], offset + m.index);
    }
  }

  if (file.endsWith('.vue')) {
    // SFCs can contain nested <template> tags; use the outer opening/closing
    // boundaries. Capture scripts separately to avoid treating CSS as copy.
    const start = /<template(?:\s[^>]*)?>/gi.exec(input);
    const end = Array.from(input.matchAll(/<\/template(?=[\s/>])[^>]*>/gi)).at(-1)?.index ?? -1;
    if (start && end >= start.index) {
      const base = start.index + start[0].length;
      const template = input.slice(base, end);
      // Quoted attributes can contain > and multiline expressions.
      const tokens = /<!--[\s\S]*?-->|\{\{[\s\S]*?\}\}|<\/?[A-Za-z][\w.:-]*(?:\s+(?:"[^"]*"|'[^']*'|[^"'<>])*)?\s*\/?>/gi;
      let previous = 0;
      function textBetween(until) {
        const chunk = template.slice(previous, until);
        const first = chunk.search(/\S/);
        if (first >= 0) add('template text', chunk, base + previous + first);
      }
      for (const m of template.matchAll(tokens)) {
        textBetween(m.index);
        const token = m[0];
        if (token.startsWith('{{')) {
          add('interpolation', token, base + m.index);
          literals(token.slice(2, -2), base + m.index + 2);
        } else if (!token.startsWith('<!--') && !token.startsWith('</')) {
          const attrs = /([^\s"'<>/=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
          for (const a of token.matchAll(attrs)) {
            const name = a[1], value = a[2] ?? a[3];
            const at = base + m.index + a.index;
            if (/^(?::|v-bind:|v-html|v-text|v-if|v-else-if|v-for|v-show|@)/.test(name)) literals(value, at + a[0].indexOf(value));
            if (/(?:^|[-:])(?:aria-label|aria-description|alt|title|placeholder|label|hint|message|description|text|heading|subtitle|caption|empty|prompt|notice|error|status|summary|name|value|unit|action|tooltip|confirm)(?:$|-)/i.test(name) || /^v-(?:text|html)$/.test(name)) {
              add('attribute ' + name, value, at);
            }
          }
        }
        previous = m.index + token.length;
      }
      textBetween(template.length);
    }
    for (const m of input.matchAll(/<script(?=[\s/>])[^>]*>([\s\S]*?)<\/script(?=[\s/>])[^>]*>/gi)) {
      literals(m[1], m.index + m[0].indexOf('>') + 1);
    }
  } else {
    literals(input, 0);
  }
  return rows.sort((a, b) => a.line - b.line || a.kind.localeCompare(b.kind, 'en'));
}

if (process.argv.includes('--self-test')) {
  const sample = [
    '<script setup lang="ts">',
    '// "not copy"',
    'const message = "Couldn\'t save. Try again."',
    'const formatQuantity = (n: number) => `\${n} kg`',
    '</script>',
    '<template>',
    '  <template v-if="ready"><button :aria-label="\`View \${name}\`">View</button></template>',
    '  <input placeholder="Search boxes" />',
    '  <p>Nothing found',
    '    try again</p>',
    '  <span>{{ ok ? "Saved" : "Not saved" }}</span>',
    '</template>',
  ].join('\n');
  const rows = extract('sample.vue', sample);
  for (const [line, kind, text] of [
    [3, 'literal', "Couldn't save. Try again."],
    [4, 'literal', '\${n} kg'],
    [7, 'attribute :aria-label', '\`View \${name}\`'],
    [7, 'template text', 'View'],
    [8, 'attribute placeholder', 'Search boxes'],
    [9, 'template text', 'Nothing found try again'],
    [11, 'literal', 'Not saved'],
  ]) assert(rows.some(r => r.line === line && r.kind === kind && r.text === text), JSON.stringify({line, kind, text, rows}));
  assert(!rows.some(r => r.text === 'not copy'));
  // HTML tag matching must not depend on tag-name casing. Check identical
  // text, attributes, script literals and line numbers for uppercase tags.
  const uppercase = sample.replace(/<\/?(?:script|template|button|input|p|span)\b/gi, tag => tag.toUpperCase());
  assert.deepEqual(extract('sample.vue', uppercase), rows);
  // HTML permits whitespace before the closing > and browsers recognise
  // end tags with a trailing slash or attributes as well.
  for (const suffix of [' ', '\t', ' /', ' ignored="value"']) {
    const alternate = uppercase.replace(/<\/(SCRIPT|TEMPLATE)>/gi, (_, name) => '</' + name + suffix + '>');
    assert.deepEqual(extract('sample.vue', alternate), rows);
  }
  console.log('Copy extractor self-test passed');
} else {
  for (const path of files(source)) {
    for (const row of extract(relative(root, path).replaceAll('\\', '/'), readFileSync(path, 'utf8'))) {
      console.log(JSON.stringify(row));
    }
  }
}
