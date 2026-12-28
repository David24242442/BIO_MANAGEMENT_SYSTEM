import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  fingerIndexLabel,
  formatMinutesAsHours,
  punchStateLabel,
  statusBadgeVariant,
  verifyModeLabel,
} from '../src/utils/formatters.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = path.resolve(__dirname, '..');

test('TypeScript ZKTeco formatters and status badge variants', () => {
  assert.equal(fingerIndexLabel(6), 'Right Index (6)');
  assert.equal(fingerIndexLabel(3), 'Left Index (3)');
  assert.equal(formatMinutesAsHours(473), '7h 53m');
  assert.equal(formatMinutesAsHours(0), '0h 00m');
  assert.equal(statusBadgeVariant('PRESENT'), 'present');
  assert.equal(statusBadgeVariant('HOLIDAY_WORKED'), 'present');
  assert.equal(statusBadgeVariant('LATE'), 'late');
  assert.equal(statusBadgeVariant('MISSED_OUT'), 'danger');
  assert.equal(statusBadgeVariant('ON_LEAVE'), 'leave');
  assert.equal(verifyModeLabel(1), 'Fingerprint');
  assert.equal(punchStateLabel(0), 'Check-In');
  assert.equal(punchStateLabel(1), 'Check-Out');
});

test('All Vue 3 SFC views have valid structure, single h1, unique IDs, and zero external CDNs', () => {
  const viewsDir = path.join(FRONTEND_ROOT, 'src', 'views');
  const viewFiles = fs.readdirSync(viewsDir).filter((f) => f.endsWith('.vue'));
  assert.equal(viewFiles.length, 9, 'Expected all 9 Phase 3 + Phase 4 Vue 3 views');

  const seenIds = new Set();

  for (const file of viewFiles) {
    const content = fs.readFileSync(path.join(viewsDir, file), 'utf8');
    assert.match(content, /<script setup lang="ts">/, `${file} missing <script setup lang="ts">`);
    assert.match(content, /<template>[\s\S]+<\/template>/, `${file} missing <template>`);

    const h1Matches = content.match(/<h1\b/g) ?? [];
    assert.equal(h1Matches.length, 1, `${file} must have exactly one <h1> heading`);

    assert.doesNotMatch(content, /https?:\/\/cdn\.|fonts\.googleapis\.com/, `${file} must remain 100% LAN offline`);

    const idRegex = /\bid="([^"]+)"/g;
    let m;
    while ((m = idRegex.exec(content)) !== null) {
      const idVal = m[1];
      assert.ok(!seenIds.has(`${file}:${idVal}`), `Duplicate static id="${idVal}" in ${file}`);
      seenIds.add(`${file}:${idVal}`);
    }
  }

  const indexHtml = fs.readFileSync(path.join(FRONTEND_ROOT, 'index.html'), 'utf8');
  assert.doesNotMatch(indexHtml, /https?:\/\//, 'index.html must contain zero external network URLs');
});
