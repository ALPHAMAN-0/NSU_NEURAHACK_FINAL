# Responsible design note

**Required by the problem statement (section 13, deliverable 6):** *data note
and responsible-design note (human review boundaries).*

This note states what the platform will not do, where a human takes over,
what the wording means, and what we know goes wrong.

---

## 1. What this platform is

A **decision-support tool for a control room**. It reads imperfect signals,
fuses them, ranks what to investigate, and explains itself.

## 2. What this platform is not

The problem statement's "Must not" list is the specification here:

| Must not | How the platform honours it |
|---|---|
| Prove illegal use | The platform never emits a theft or fraud verdict. Its vocabulary is *suspected loss*, *needs verification*, *unusual pattern*. Nothing in the codebase classifies behaviour as criminal. |
| Change billing or service automatically | There is no billing write path and no service write path. The platform writes to exactly four tables: metrics, reports, work orders, feed status, plus its own case and audit tables. |
| Control physical valves | No actuator interface exists. The platform's output is a ranked list and a suggested next step; a crew still drives. |
| Show high confidence on stale or missing data | Enforced in the fusion policy: a degraded role caps confidence at 0.60, a stale feed at 0.60, a conflict at 0.45 — and **a degraded or conflicted assessment is always held for a human**. |

Beyond the statement, the platform also does not:

- **auto-dispatch a crew.** A case is created *for* a person to own. The
  suggested owner role is a suggestion; a human assigns it.
- **act on a single role.** The confidence rule requires at least two
  non-degraded contributing roles before an assessment can exceed 0.50.
- **modify the organiser's data.** Original rows are immutable; additions
  are labelled.

---

## 3. The human-review boundaries

This is the core of the note: **where does the machine stop and a person
begin?**

### 3.1 The three gates

The fusion policy holds an assessment for a human for **three independent
reasons**. Any one of them is sufficient.

| Gate | Trigger | What it means |
|---|---|---|
| **Low confidence** | `confidence < 0.35` | We are not sure. |
| **Conflict** | The roles disagree | We are not even sure *which* story is true, so we must not pick a side. |
| **Degradation** | A role could not see its data | The assessment rests on partial evidence. |

The confidence floor alone is **not** sufficient, and this was a real defect
found by the resilience demonstration:

- A conflict caps confidence at 0.45 — **above** the 0.35 floor. Without
  the conflict gate, Scenario B's report flood would have been
  auto-dispatched despite the roles contradicting each other.
- A degraded role caps confidence at 0.60 — well above the floor. Without
  the degradation gate, a DMA with a blind feed would have been
  auto-dispatched on partial evidence.

The problem statement is explicit that the platform must not "show high
confidence on stale or missing data", so the gates are enforced on
**degradation**, not only on the confidence number.

### 3.2 What a review actually means

`review_required = true` means:

1. The DMA is **badged** in the queue, so the operator sees it is held.
2. The **next step** is `verify_first` or `manual_review` — never a repair
   crew. Verification is a *check*, not a repair; the point is to establish
   the story before anyone digs.
3. The **review reason** is shown in plain language, naming what is wrong
   ("the roles disagree…", "citizen_nlp could not see its data").
4. The **alternatives** that were considered and rejected are shown, so the
   human can act on the other reading if the primary one is wrong.

### 3.3 The decisions that stay human

| Decision | Who | Why |
|---|---|---|
| Whether to dig | The crew lead | The platform suggests a next step; it does not authorise excavation. |
| Whether a complaint cluster is about this DMA | The control room | Ambiguous landmark matches are flagged, not resolved by guesswork. |
| Whether a finding is a false positive | The NRW analyst | The case workflow has an explicit false-positive path with a required reason. |
| Whether to accept a degraded assessment | The control room coordinator | A degraded DMA stays visible and ranked; it is not hidden, and it is not acted on automatically. |
| Whether to escalate | Whoever owns the case | `escalate` is a legal transition at any non-terminal status. |

---

## 4. The wording

The problem statement asks for specific language, and the guardrails
prohibit others.

**We use:**

- *suspected loss*, *needs verification*, *unusual pattern*
- *apparent loss* — a metering difference, not a physical fact
- *the feed is stale* / *the feed is offline*
- *the roles disagree*

**We never use:**

- theft, fraud, illegal, stealing, criminal
- "confirmed leak", "proved", "certain"
- "must repair", "dispatch now", "urgent excavation"

The Bangla operator alerts follow the same rule: they state what was
measured and that a human must decide. For example, the leak alert reads
*"পানির চাপ মাপার যন্ত্র থেকে তথ্য আসতে ৪৫ মিনিট দেরি হয়েছে"* — the
pressure instrument's data is 45 minutes late — rather than asserting that
water is being stolen.

### 4.1 Explanations cite evidence fields

The problem statement says: *"LLM text must cite evidence fields or be
labelled generic guidance."*

**We do not use an LLM in the production path.** There is no model to
hallucinate with. Every sentence the platform shows is built from a stored
measurement by template, and every evidence item in the drawer carries its
`label`, `value`, `detail` and `source` — so the operator can trace any
claim back to the field it came from.

This is a deliberate trade: a template explanation cannot be wrong about a
number, because it does not generate numbers. The `alert_bn` / `alert_en`
pair is template-rendered from the assessment's own fields.

---

## 5. Known false positives, documented honestly

The problem statement requires documenting false positives (e.g. billing
spike, demand surge) and limitations honestly. Here they are.

| Pattern | What it looks like | What it is | How the platform tells them apart |
|---|---|---|---|
| **Billing-batch artefact** | Consumption jumps, apparent loss goes **negative** | A billing error, not a leak | Inflow does not follow. The temporal role's `loss_without_night_signature` pattern fires, and the platform offers "Billing or metering artefact" as an alternative. |
| **Heat demand surge** | Consumption and inflow both rise | A demand change, not a leak | **Night flow does not rise.** That absence is the discriminator. |
| **A localised service-line leak** | Night flow rises; the DMA-wide loss barely moves | A real leak, but small relative to the zone | The impact ranker's "critical site within N metres" evidence and the crew's field observation. |
| **A report cluster about a different asset** | Many complaints, flat metrics | The complaints are real but not about this DMA's mains | The **conflict** detection: reports say fault, metrics say flat. The platform refuses to pick a side and holds the item. |
| **A duplicated report cluster** | Many reports, one event | A viral post, not many incidents | Text and time similarity deduplication in the NLP role. |
| **A single isolated complaint** | One report | A resident with a problem | The volume term saturates at 6 reports and is deliberately steep below that, so two or three complaints do **not** read as a cluster. |

The last two matter most, because "many reports" is the signal a naive
system would over-trust. Our deduplication and the steep volume curve
exist specifically to stop that.

---

## 6. Privacy and data hygiene

The problem statement's guardrails require synthetic or anonymised
identities only, and no hard-coded secrets.

- **All identities are synthetic.** The Data_Pack's names are fictional
  ward and landmark names. No customer data is present, because no
  customer data exists.
- **The reject log never stores the raw row.** A rejected row is by
  definition the row most likely to contain malformed or sensitive
  content. The log keeps the reason code, the field name and a detail
  string — not the payload.
- **No secrets in the repository.** There is no credential, token, key or
  password anywhere in the code. The application needs no credentials at
  all: it talks to a local SQLite file and serves static files.
- **Input is validated at the boundary.** Every API body is validated by a
  Pydantic model; every ingested row by a JSON Schema; every reference by
  an explicit referential check.
- **No logging of personal data.** The application logs counts, timings,
  reasons and DMA identifiers. It does not log report text, and the
  `citizen_nlp` evidence carries counts and symptom tags rather than
  verbatim complaints.

### 6.1 The one place text is stored

Citizen report text is stored in the `citizen_reports` table, because the
platform's job is to read it. It is synthetic. The text is not copied into
logs, the reject log, the case audit trail, or the fusion event log.

---

## 7. Honest reporting

Three places where we report what we found rather than what would look
better:

1. **The load-test report states its own limitations.** A single-process
   measurement on a laptop is not a capacity plan. The uncached p95 of
   964 ms at concurrency 16 is reported as measured rather than omitted.

2. **The data note states that the validation is a sanity check, not an
   accuracy evaluation.** Five labelled rows cannot support a precision
   figure, so we do not publish one.

3. **The rubric self-check lists the gaps**, including the map polygons we
   did not fabricate and the rainfall we did not integrate.

We would rather be marked down for an honest gap than found out in the
demo.

---

## 8. A note on the four roles' relationship to harm

The platform can put a DMA at the top of a queue, and a queue can send a
crew to a place. That is a real pathway to real consequences, so two
things are deliberate:

- **The platform never dispatches.** It produces a ranked list and a
  suggested next step. A person opens a case, a person assigns it, a
  person decides to dig. The `review_required` gate and the "verify
  first" routing exist so that the *cheap, safe* action is the default
  when the evidence is weak.

- **A high-priority DMA with low confidence is not a strong accusation —
  it is an invitation to look.** The UI says so in words: a high-priority,
  low-confidence item needs a person. The two numbers are separate
  precisely so that this is legible.

If this platform were extended to a real utility, the first thing we would
add is a record of **who was dispatched, what they found, and whether the
finding was confirmed** — so the platform can learn from its own false
positives instead of repeating them. The `false_positive` path in the case
workflow is the seed of that loop, and it exists now, while there is no
consequence to record.
