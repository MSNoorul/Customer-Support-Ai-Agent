#!/usr/bin/env node
// Build one LLD explainer page: template + spec JSON.
//
//   node build.mjs <spec.json> <out.html>
//
// It embeds every file the steps touch, whole, from spec.meta.repo_root, so the
// page shows the code (or, in design mode, the documents) as they are on disk at
// build time. It then runs each step's `checks` and `contract` against the repo,
// and checks the file sections, the flow, the LLD and, for an agentic flow, the
// graph, the run budget and the state keys against the steps. Any problem exits
// non-zero.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const [specPath, outPath] = process.argv.slice(2);
if (!specPath || !outPath) {
  console.error('usage: node build.mjs <spec.json> <out.html>');
  process.exit(2);
}
const spec = JSON.parse(fs.readFileSync(specPath, 'utf8'));
const root = spec.meta?.repo_root;
if (!root) throw new Error('spec.meta.repo_root is required');

const problems = [];
const cache = new Map();
function fileLines(rel) {
  const abs = path.join(root, rel);
  if (!cache.has(abs)) cache.set(abs, fs.existsSync(abs) ? fs.readFileSync(abs, 'utf8').split(/\r?\n/) : null);
  return cache.get(abs);
}
function excerpt(ref) {
  const m = /^(.+?):(\d+)(?:-(\d+))?$/.exec(ref || '');
  if (!m) return null;
  const [, rel, a, b] = m;
  const lines = fileLines(rel);
  const start = Number(a), end = Math.min(b ? Number(b) : start + 24, lines ? lines.length : 0);
  if (!lines || start > lines.length) return null;
  return { path: rel, start, end, lines: lines.slice(start - 1, end) };
}

// ── static verification ────────────────────────────────────────────────────
const SKIP_DIRS = ['node_modules', 'gen', '.git', '.venv', 'venv', '__pycache__', 'dist', 'build', '.next'];
const SRC_EXT = /\.(go|ts|tsx|js|mjs|kt|py|sql|proto|ya?ml|json|toml|md)$|Caddyfile$/;
const TEST_FILE = /_test\.go$|\.test\.tsx?$|^test_.*\.py$|_test\.py$/;
function filesUnder(rel) {
  const abs = path.join(root, rel);
  if (!fs.existsSync(abs)) return [];
  if (fs.statSync(abs).isFile()) return [rel];
  const out = [];
  for (const e of fs.readdirSync(abs, { withFileTypes: true })) {
    const r = path.posix.join(rel.replace(/\\/g, '/'), e.name);
    if (e.isDirectory()) { if (!SKIP_DIRS.includes(e.name)) out.push(...filesUnder(r)); }
    else if (SRC_EXT.test(e.name) && !TEST_FILE.test(e.name)) out.push(r);
  }
  return out;
}
// { claim, in: "<file or dir>", pattern: "<regex>" }: passes when the pattern
// matches somewhere under `in`; the first match is linked on the page.
function runCheck(c) {
  const re = new RegExp(c.pattern);
  for (const rel of filesUnder(c.in)) {
    const lines = fileLines(rel);
    const i = lines.findIndex(l => re.test(l));
    if (i >= 0) return { ...c, ok: true, at: `${rel}:${i + 1}` };
  }
  return { ...c, ok: false };
}
// { producer: "path:a-b", consumer: "path:a-b", ignore? }: the keys the producer
// writes ("key": or 'key':) against the keys the consumer reads (["key"],
// json:"key" or .get("key")). Works for event payloads, queue jobs, HTTP bodies
// and the partial state a graph node returns. A key read but never sent is the
// bug a code-read misses most.
function keysIn(ref, re) {
  const ex = excerpt(ref);
  if (!ex) return null;
  const keys = new Set();
  for (const l of ex.lines) for (const m of l.matchAll(re)) keys.add(m[1] || m[2] || m[3]);
  return [...keys];
}
function runContract(k) {
  const sent = keysIn(k.producer, /["']([a-z][a-z0-9_]*)["']\s*:/g);
  const read = keysIn(k.consumer, /\[["']([a-z][a-z0-9_]*)["']\]|json:"([a-z][a-z0-9_]*)[,"]|\.get\(\s*["']([a-z][a-z0-9_]*)["']/g);
  if (!sent || !read) return { ...k, sent: [], read: [], missing: ['(contract ref did not resolve)'] };
  const ignore = new Set(k.ignore || []);
  return { ...k, sent, read, missing: read.filter(x => !sent.includes(x) && !ignore.has(x)) };
}

const lineNums = s => [].concat(s.line ?? []).flatMap(x => {
  const [a, b] = String(x).split('-').map(Number);
  return b ? Array.from({ length: b - a + 1 }, (_, k) => a + k) : [a];
});
const order = [];
(spec.steps || []).forEach((s, i) => {
  const tag = `step ${i + 1} (${s.fn})`;
  const ex = excerpt(s.ref);
  if (!ex) problems.push(`${tag}: ref does not resolve: ${s.ref}`);
  else {
    s.code = { path: ex.path, start: ex.start, end: ex.end };
    if (!order.includes(ex.path)) order.push(ex.path);
    for (const n of lineNums(s)) if (n < ex.start || n > ex.end) problems.push(`${tag}: line ${n} is outside ${s.ref}`);
  }
  s.checks = (s.checks || []).map(runCheck);
  for (const c of s.checks) if (!c.ok) problems.push(`${tag}: check failed: ${c.claim}  /${c.pattern}/ in ${c.in}`);
  if (s.contract) {
    s.contract = runContract(s.contract);
    if (s.contract.missing.length) problems.push(`${tag}: payload key read but not sent: ${s.contract.missing.join(', ')}`);
  }
});
for (const f of spec.findings || []) {
  if (f.ref && !excerpt(f.ref)) problems.push(`finding "${f.title}": ref does not resolve: ${f.ref}`);
}

// files: every file a step touches is explained section by section. A section
// is "on the path" when a step highlights a line inside it.
spec.files = spec.files || {};
for (const p of Object.keys(spec.files)) if (!order.includes(p)) order.push(p);
for (const p of order) {
  const f = spec.files[p], lines = fileLines(p);
  if (!f) { problems.push(`files: no entry for ${p} (every file a step touches needs role, overview, sections)`); continue; }
  if (!lines) { problems.push(`files: ${p} does not exist`); continue; }
  if (!f.overview) problems.push(`files: ${p} has no overview`);
  const secs = (f.sections || []).sort((x, y) => x.lines[0] - y.lines[0]);
  secs.forEach((sec, k) => {
    const [a, b] = sec.lines || [];
    if (!(a >= 1 && b >= a && b <= lines.length)) problems.push(`files: ${p} section "${sec.title}" lines ${a}-${b} outside 1-${lines.length}`);
    if (k && a <= secs[k - 1].lines[1]) problems.push(`files: ${p} section "${sec.title}" overlaps "${secs[k - 1].title}"`);
    if (!sec.explain) problems.push(`files: ${p} section "${sec.title}" has no explain`);
    sec.steps = [];
  });
  (spec.steps || []).forEach((s, i) => {
    if (s.code?.path !== p) return;
    for (const n of lineNums(s)) {
      const sec = secs.find(x => n >= x.lines[0] && n <= x.lines[1]);
      if (!sec) problems.push(`step ${i + 1} (${s.fn}): line ${n} of ${p} is in no section`);
      else if (!sec.steps.includes(i + 1)) sec.steps.push(i + 1);
    }
  });
  secs.forEach(sec => { sec.on = sec.steps.length > 0; });
}
spec.file_order = order;
spec.src = Object.fromEntries(order.filter(p => fileLines(p)).map(p => [p, fileLines(p)]));

// flow: actors and messages agree; a message's step exists.
const nSteps = (spec.steps || []).length;
if (!spec.flow) problems.push('flow: missing (actors + messages, starting at the front end)');
else {
  const actors = new Set((spec.flow.actors || []).map(a => a.id));
  (spec.flow.messages || []).forEach((m, k) => {
    for (const end of [m.from, m.to]) if (!actors.has(end)) problems.push(`flow message ${k + 1}: unknown actor ${end}`);
    if (m.step && !(m.step >= 1 && m.step <= nSteps)) problems.push(`flow message ${k + 1}: step ${m.step} out of 1-${nSteps}`);
  });
}

// lld: node refs resolve, edges join known nodes, every node is connected.
if (!spec.lld) problems.push('lld: missing (nodes + edges of the feature)');
else {
  const ids = new Set(), seen = new Set();
  for (const n of spec.lld.nodes || []) {
    if (ids.has(n.id)) problems.push(`lld: duplicate node ${n.id}`);
    ids.add(n.id);
    if (n.ref && !excerpt(n.ref)) problems.push(`lld node ${n.id}: ref does not resolve: ${n.ref}`);
  }
  for (const e of spec.lld.edges || []) {
    for (const end of [e.from, e.to]) { if (!ids.has(end)) problems.push(`lld edge ${e.from} → ${e.to}: unknown node ${end}`); seen.add(end); }
  }
  for (const id of ids) if (!seen.has(id)) problems.push(`lld: node ${id} has no edge`);
}

// agent: an agentic flow (LLM calls, a graph, tools). All optional; a spec
// without them is a plain flow and none of this runs.
//   step.node      the graph node the step runs in
//   step.state     the partial update this step merges into the run state
//                  (null is a value, as None is in LangGraph; nothing is deleted)
//   step.reads     state keys this step needs: each must already be set
//   step.llm       one LLM call; step.tool one tool call or an array (parallel)
//   step.branches  [{ when, to?, step?, taken? }]: the other paths at this point
const A = spec.agent;
const isAgent = !!A || (spec.steps || []).some(s => s.llm || s.tool || s.state || s.node);
if (!['code', 'design', undefined].includes(spec.meta.mode)) problems.push(`meta.mode must be "code" or "design", not ${spec.meta.mode}`);
if (isAgent) {
  const gnodes = new Set(((A && A.graph && A.graph.nodes) || []).map(n => n.id));
  let state = {}, llm = 0, tools = 0;
  (spec.steps || []).forEach((s, i) => {
    const tag = `step ${i + 1} (${s.fn})`;
    if (s.node && gnodes.size && !gnodes.has(s.node)) problems.push(`${tag}: node ${s.node} is not in agent.graph.nodes`);
    for (const k of s.reads || []) if (!(k in state)) problems.push(`${tag}: reads state key "${k}" that no earlier step set`);
    Object.assign(state, s.state || {});
    if (s.llm) llm++;
    if (s.tool) tools += [].concat(s.tool).length;
    if (s.llm && s.llm.prompt_ref && !excerpt(s.llm.prompt_ref)) problems.push(`${tag}: llm.prompt_ref does not resolve: ${s.llm.prompt_ref}`);
    for (const b of s.branches || []) {
      if (b.step && !(b.step >= 1 && b.step <= (spec.steps || []).length)) problems.push(`${tag}: branch step ${b.step} out of range`);
      if (b.to && gnodes.size && !gnodes.has(b.to)) problems.push(`${tag}: branch to unknown graph node ${b.to}`);
    }
    s.budget_at = { llm_calls: llm, tool_calls: tools };
  });
  const B = (A && A.budget) || {};
  if (B.llm_calls != null && llm > B.llm_calls) problems.push(`budget: ${llm} LLM calls on this path, limit ${B.llm_calls}`);
  if (B.tool_calls != null && tools > B.tool_calls) problems.push(`budget: ${tools} tool calls on this path, limit ${B.tool_calls}`);
  if (A && A.graph) {
    const seen = new Set(), nSteps = (spec.steps || []).length;
    for (const n of A.graph.nodes || []) {
      if (n.ref && !excerpt(n.ref)) problems.push(`graph node ${n.id}: ref does not resolve: ${n.ref}`);
      if (n.step && !(n.step >= 1 && n.step <= nSteps)) problems.push(`graph node ${n.id}: step ${n.step} out of range`);
    }
    for (const e of A.graph.edges || []) for (const end of [e.from, e.to]) { if (!gnodes.has(end)) problems.push(`graph edge ${e.from} → ${e.to}: unknown node ${end}`); seen.add(end); }
    for (const id of gnodes) if (!seen.has(id)) problems.push(`graph: node ${id} has no edge`);
  } else problems.push('agent.graph: missing (the agentic flow needs its graph: nodes + edges)');
}
spec.is_agent = isAgent;
for (const c of spec.coverage || []) if (c.ref && !excerpt(c.ref)) problems.push(`coverage ${c.id}: ref does not resolve: ${c.ref}`);

const tpl = fs.readFileSync(path.join(here, 'explain-page.html'), 'utf8');
const json = JSON.stringify(spec).replace(/<\//g, '<\/');
fs.writeFileSync(outPath, tpl.replace('/*__SPEC__*/null', () => json));

const checks = (spec.steps || []).reduce((n, s) => n + s.checks.length + (s.contract ? 1 : 0), 0);
const agentNote = isAgent ? `, agentic: ${(A?.graph?.nodes || []).length} graph nodes, ${spec.steps.at(-1)?.budget_at?.llm_calls ?? 0} LLM + ${spec.steps.at(-1)?.budget_at?.tool_calls ?? 0} tool calls` : '';
console.log(`wrote ${outPath}: ${spec.meta.mode || 'code'} mode, ${nSteps} steps, ${order.length} files, ${(spec.flow?.messages || []).length} flow hops, ${(spec.lld?.nodes || []).length} lld nodes${agentNote}, ${checks} checks, ${problems.length} problem(s)`);
if (problems.length) {
  console.error(problems.map(p => '  ✗ ' + p).join('\n'));
  process.exitCode = 1;
}
