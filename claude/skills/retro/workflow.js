export const meta = {
  name: 'retro',
  description: 'Mine session digests for recurring friction, route each pattern to a fix, audit kb notes',
  phases: [
    { title: 'Mine', detail: 'one agent per batch of session digests' },
    { title: 'Merge', detail: 'merge patterns across batches, keep the recurring ones' },
    { title: 'Route', detail: 'one agent per pattern: already fixed, or where the fix belongs' },
    { title: 'Audit kb', detail: 'one agent per kb note: stale claims, overlap' },
  ],
}

// args: { dir, batches, kbNotes: [path] }, from SKILL.md step 2.

const KINDS = ['correction', 'redirection', 'interrupt', 'rejected-tool', 'tool-errors', 'manual-step', 'confirmed-approach']

const PATTERN = {
  type: 'object',
  properties: {
    title: { type: 'string', description: 'The behaviour, in one line, e.g. "Asks for approval between /ship checkpoints"' },
    kind: { type: 'string', enum: KINDS },
    sessions: { type: 'array', items: { type: 'string' }, description: 'Session ids it was seen in' },
    evidence: { type: 'array', items: { type: 'string' }, description: 'Up to 3 short quotes, each prefixed with its session id' },
    cost: { type: 'string', enum: ['low', 'medium', 'high'], description: "Daniel's time or risk it caused" },
    cause: { type: 'string', description: 'Suspected cause: the skill, instruction, tool or missing context behind it' },
  },
  required: ['title', 'kind', 'sessions', 'evidence', 'cost', 'cause'],
}

const PATTERNS = {
  type: 'object',
  properties: { patterns: { type: 'array', items: PATTERN } },
  required: ['patterns'],
}

const MERGED = {
  type: 'object',
  properties: {
    patterns: { type: 'array', items: PATTERN },
    dropped: { type: 'array', items: { type: 'string' }, description: 'One line each: pattern and why dropped' },
  },
  required: ['patterns', 'dropped'],
}

const PROPOSAL = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['proposal', 'already-addressed', 'one-off', 'unclear'] },
    target: {
      type: 'string',
      enum: ['permission-or-hook', 'script', 'skill', 'agent', 'global-instructions', 'repo-agents-md', 'auto-memory', 'kb-note', 'none'],
    },
    file: { type: 'string', description: 'Absolute path of the file to change, or "" for none' },
    change: { type: 'string', description: 'The exact text to add or replace, as old → new where it replaces text' },
    rationale: { type: 'string', description: 'Why this fixes the cause, and why this target; for already-addressed, the commit or text that fixed it' },
  },
  required: ['status', 'target', 'file', 'change', 'rationale'],
}

const AUDIT = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['ok', 'stale', 'merge', 'retire'] },
    issues: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          claim: { type: 'string' },
          finding: { type: 'string', description: 'What is true now, and how it was checked' },
          fix: { type: 'string' },
        },
        required: ['claim', 'finding', 'fix'],
      },
    },
  },
  required: ['status', 'issues'],
}

const MINE = `You're mining digests of Daniel's Claude Code sessions for friction worth fixing in his setup.
Each digest lists the session's task, then Daniel's later messages (each after the end of the Claude text it answers), interrupts, rejected tool calls and repeated tool errors.

Find behaviour patterns: places where Daniel corrected or redirected Claude, repeated an instruction, interrupted, rejected a tool call, did a step by hand that a skill or script could do, or where a tool kept failing. Also note approaches Daniel explicitly confirmed when Claude made a non-obvious call (kind confirmed-approach), so they're kept.

Ignore ordinary task steering ("go ahead", "continue", answering a question Claude rightly asked, giving new requirements) and API or network outages. One pattern can span several sessions; merge them within this batch. A short or empty list is a good result.`

const MERGE = `Merge these behaviour patterns, mined from separate batches of Daniel's Claude Code sessions, into one list.
Combine patterns describing the same behaviour (union their sessions, keep the best 3 quotes, take the higher cost). Then keep only patterns seen in 2 or more sessions, or seen once at high cost, and every confirmed-approach. List the rest under dropped, one line each with the reason.`

const ROUTE = `This behaviour pattern recurs in Daniel's Claude Code sessions. Decide whether it's already fixed and, if not, propose the fix. Don't edit any file.

Where Claude's setup lives:
- ~/dotfiles (nix-darwin; read its AGENTS.md): skills in claude/skills/<name>/ (deployed read-only to ~/.claude/skills), subagents in claude/agents/, the global instructions (~/.claude/CLAUDE.md) in programs.claude-code.context in configuration.nix, and permissions and hooks in programs.claude-code.settings there.
- A repo's own AGENTS.md or CLAUDE.md for conventions of that repo (changed through a PR).
- Auto-memory in ~/.claude/projects/<project>/memory/ for how to work in one project.
- ~/notes/kb for knowledge about systems (read ~/notes/AGENTS.md).

Steps:
1. Read the evidence in context: open the digests in the sessions dir named below, and the transcripts (~/.claude/projects/*/<session>.jsonl) if a digest isn't enough.
2. Check whether it's already addressed: read the text that governs the behaviour now, and git log of ~/dotfiles since the sessions' dates. If a commit or current text fixes the cause, say which.
3. Otherwise find the root cause and the narrowest fix. Prefer a mechanical fix (permission rule, hook, script, a check in a skill's script) when the rule must never be broken; prose in instructions only when judgement is needed. Match the target file's style and keep it no longer than it needs to be. A confirmed-approach becomes a short rule recording it, if one doesn't exist yet.
4. One-off mishaps with no cause in the setup are status one-off.`

const KB = `Audit this note from Daniel's knowledge base (~/notes/kb; conventions in ~/notes/AGENTS.md). Don't edit it.
Check its concrete claims cheaply against current reality: files, paths, commands and flags exist and behave as stated, linked repos and code still look as described. Don't change anything, and skip claims that need production access or credentials to check. Also check whether its description is sharp enough to be matched from the index, and whether it overlaps another kb note (ls ~/notes/kb). Status: ok, stale (has wrong claims), merge (overlaps another note: name it), or retire (no longer useful).`

const kbAudit = parallel((args.kbNotes || []).map(note => () =>
  agent(`${KB}\n\nNote: ${note}`, { label: `kb:${note.split('/').pop()}`, phase: 'Audit kb', schema: AUDIT })
    .then(r => r && { note, ...r })))

const batchFiles = Array.from({ length: args.batches }, (_, i) => `${args.dir}/batches/batch-${String(i + 1).padStart(2, '0')}.md`)
// Barrier: merging needs every batch's patterns at once.
const mined = await parallel(batchFiles.map(file => () =>
  agent(`${MINE}\n\nDigests: ${file}`, { label: `mine:${file.split('/').pop()}`, phase: 'Mine', schema: PATTERNS })))
const found = mined.filter(Boolean).flatMap(r => r.patterns)
log(`${found.length} patterns from ${mined.filter(Boolean).length}/${batchFiles.length} batches`)

let merged = { patterns: [], dropped: [] }
if (found.length) {
  phase('Merge')
  merged = await agent(`${MERGE}\n\nPatterns:\n${JSON.stringify(found, null, 1)}`, { label: 'merge', phase: 'Merge', schema: MERGED })
}

const MAX_ROUTED = 15
const ranked = [...merged.patterns].sort((a, b) =>
  ['high', 'medium', 'low'].indexOf(a.cost) - ['high', 'medium', 'low'].indexOf(b.cost) || b.sessions.length - a.sessions.length)
const routed = ranked.slice(0, MAX_ROUTED)
if (ranked.length > MAX_ROUTED) log(`Routing the top ${MAX_ROUTED} of ${ranked.length} patterns; the rest are returned unrouted`)

const proposals = await pipeline(routed, p =>
  agent(`${ROUTE}\n\nSessions dir: ${args.dir}/sessions\n\nPattern:\n${JSON.stringify(p, null, 1)}`,
    { label: `route:${p.title.slice(0, 40)}`, phase: 'Route', schema: PROPOSAL })
    .then(r => r && { pattern: p, ...r }))

return {
  proposals: proposals.filter(Boolean),
  unrouted: ranked.slice(MAX_ROUTED),
  dropped: merged.dropped,
  kb: (await kbAudit).filter(Boolean),
}
