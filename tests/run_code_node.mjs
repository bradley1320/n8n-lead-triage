// Runs one n8n Code node's JavaScript outside n8n, with the few n8n globals it
// uses faked, so the tests can check the workflow's real logic.
//
//   node run_code_node.mjs <code.js> <input.json>
// input.json: {"items": [...json objects...], "settings": {...},
//              "memory": {...static data...}, "matching": [...json objects...]}
// Prints {"out": [...], "memory": {...}}.
import { readFileSync } from 'node:fs';

const [codePath, inputPath] = process.argv.slice(2);
const code = readFileSync(codePath, 'utf8');
const input = JSON.parse(readFileSync(inputPath, 'utf8'));
const memory = input.memory || {};

const $input = { all: () => input.items.map((json) => ({ json })) };
const $ = (name) => ({
  first: () => ({ json: input.settings || {} }),
  itemMatching: (i) => ({ json: (input.matching || [])[i] }),
});
const $getWorkflowStaticData = () => memory;
const $now = { toFormat: () => '2026-12-01 12:00' };

const run = new Function('$input', '$', '$getWorkflowStaticData', '$now', code);
const out = run($input, $, $getWorkflowStaticData, $now);
console.log(JSON.stringify({ out: out.map((o) => o.json), memory }));
