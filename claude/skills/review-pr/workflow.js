export const meta = {
  name: 'review-pr',
  description: "Run review-pr's reviewers (and the CI bot prompt) in parallel and refute each blocker or major finding",
  phases: [
    { title: 'Review', detail: 'core reviewers, triggered specialists, CI bot' },
    { title: 'Refute', detail: 'one refuter per blocker or major finding not reproduced' },
  ],
}

// args, from SKILL.md step 2:
// {
//   skillDir: string,   // where reviewers.md and scripts/ are
//   brief: string,      // the shared brief's facts (reviewers.md, *Shared brief*)
//   intent: string,     // the PR intent, for refuters
//   codeAt: string,     // where to read the code at the head SHA, for refuters
//   reviewers: [{ key, section, agentType, demmy?, extra? }],  // demmy: a domain reviewer's brief name
//   ciBot: [{ repo, base, intent? }],  // one per reviewed repo; [] for none
// }

const FINDING = {
  type: 'object',
  properties: {
    file: { type: 'string' },
    line: { type: 'integer' },
    end_line: { type: 'integer' },
    side: { type: 'string', enum: ['RIGHT', 'LEFT'] },
    severity: { type: 'string', enum: ['blocker', 'major', 'minor', 'nit'] },
    evidence: { type: 'string', enum: ['reproduced', 'confirmed', 'inferred'] },
    trigger: { type: 'string' },
    consequence: { type: 'string' },
    fix: { type: 'string' },
    rule: { type: ['string', 'null'] },
  },
  required: ['file', 'line', 'severity', 'evidence', 'trigger', 'consequence', 'fix', 'rule'],
}

const REVIEW = {
  type: 'object',
  properties: {
    findings: { type: 'array', items: FINDING },
    verdict: { type: 'string', description: 'Architecture reviewer only: net-positive / net-positive with required fixes / needs rework' },
    notes: { type: 'string', description: 'Anything else the brief asks for: questions for the author, assumptions, risks, missing decisions, tests run and their result, what could not be checked' },
  },
  required: ['findings', 'notes'],
}

const REFUTATION = {
  type: 'object',
  properties: {
    verdict: { type: 'string', enum: ['holds', 'refuted', 'unclear'] },
    evidence: { type: 'string', description: 'file:line, test output, in a few sentences' },
  },
  required: ['verdict', 'evidence'],
}

const BRIEFS = `${args.skillDir}/reviewers.md`
// What each reviewer checks lives in Demmy (reviewers.md, top). A domain reviewer names its brief in `demmy`.
const DEMMY = {
  'Diff-bug reviewer': 'diff_bugs',
  'Context reviewer': 'context',
  'Architecture reviewer': 'architecture',
  'Security reviewer': 'security',
  'Data and compatibility reviewer': 'data',
  'Reliability reviewer': 'reliability',
  'Design reviewer': 'ui',
  'Copy reviewer': 'copy',
  Refuter: 'refuter',
}
const demmyBriefs = names =>
  `First run \`git -C ~/Dema.ai/repositories/demmy fetch -q origin main\`, then read these briefs with \`git -C ~/Dema.ai/repositories/demmy show origin/main:src/demmy/review/briefs/<name>.md\`: ${names.map(n => `${n}.md`).join(', ')}.`

const reviewerPrompt = r => `You're a reviewer in Daniel's review-pr skill. ${demmyBriefs(['shared', 'untrusted', r.demmy || DEMMY[r.section]])} Then read ${BRIEFS}: its "Shared brief", "Finding format" and "${r.section}" sections; where they differ from the Demmy briefs, they win. Follow them. Return your findings in the structured output's findings field, in the finding format, instead of a json block.

${args.brief}${r.extra ? `\n\n${r.extra}` : ''}`

const ciBotPrompt = c => `Run Daniel's CI review bot prompt locally and return its findings. Run, with a 20 minute timeout:

python3 ${args.skillDir}/scripts/ci_bot_review.py ${c.repo} ${c.base}${c.intent ? ` --intent ${c.intent}` : ''}

Exit code 3 means the repo has no bot: return no findings, and say so in notes. Otherwise its reply ends in a json block of findings: map each to the finding format, with severity important → major and nit → minor, evidence confirmed, and rule null. Don't review the code yourself.`

const refuterPrompt = f => `You're a refuter in Daniel's review-pr skill. ${demmyBriefs(['refuter', 'untrusted'])} Then read the "Refuter" section of ${BRIEFS}; where it differs, it wins. Follow them.

PR intent: ${args.intent}
Code: ${args.codeAt}
Claim, at ${f.file}:${f.line}${f.end_line ? `-${f.end_line}` : ''}${f.side === 'LEFT' ? ' (base side)' : ''}:
- Trigger: ${f.trigger}
- Consequence: ${f.consequence}`

const jobs = args.reviewers.map(r => ({ ...r, prompt: reviewerPrompt(r) }))
for (const c of args.ciBot || []) {
  jobs.push({ key: `ci-bot:${c.repo.replace(/\/+$/, '').split('/').pop()}`, agentType: 'general-purpose', prompt: ciBotPrompt(c) })
}

const needsRefuter = f => (f.severity === 'blocker' || f.severity === 'major') && f.evidence !== 'reproduced'

// No barrier: each reviewer's findings go to refuters as soon as it's done.
// A finding two reviewers both raise is refuted twice; step 3 merges them.
const results = await pipeline(
  jobs,
  job => agent(job.prompt, { label: job.key, phase: 'Review', schema: REVIEW, agentType: job.agentType }),
  (review, job) => {
    if (!review) {
      log(`${job.key} returned nothing`)
      return { key: job.key, failed: true, findings: [], notes: '' }
    }
    return parallel(review.findings.map(f => () =>
      needsRefuter(f)
        ? agent(refuterPrompt(f), { label: `refute:${job.key}:${f.file.split('/').pop()}:${f.line}`, phase: 'Refute', schema: REFUTATION, agentType: 'general-purpose' })
          .then(refutation => ({ ...f, refutation: refutation || { verdict: 'unclear', evidence: 'refuter failed' } }))
        : Promise.resolve(f)))
      .then(findings => ({ key: job.key, ...review, findings }))
  },
)

return { reviewers: results.map((r, i) => r || { key: jobs[i].key, failed: true, findings: [], notes: '' }) }
