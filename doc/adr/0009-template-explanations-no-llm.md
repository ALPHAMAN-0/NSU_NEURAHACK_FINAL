# ADR-0009: Template explanations, no LLM

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- An explanation role, if built, must be a template or a RAG/LLM generator bound to stored metrics (AI-09).
- Explanations must not invent readings. LLM text must cite evidence fields or be labelled generic guidance (NO-09, GRD-04).
- The event is CPU only (EVT-02).
- No secret may be hard-coded (OPS-07).
- A chatbot that has nothing to do with the queue is listed as "not sufficient" (NO-13).

The platform has two pieces of explanatory text: the evidence card for a DMA, and the sample Bangla alert. The question is how that text is produced.

## Decision

In this design, the evidence card and the Bangla alert are deterministic templates. They are filled only from fields of the stored fusion record (the one record per DMA that fusion writes at each recompute). A sentence is left out when its field is missing.

No LLM is used anywhere in the platform.

## Alternatives Considered

### Alternative 1: An LLM or retrieval-augmented text generator bound to stored metrics
- **Pros**: Allowed by CLAUDE.md (AI-09). The language would be less stiff than a template.
- **Cons**: A risk of invented numbers (NO-09). A network or GPU dependency (EVT-02). An API key to manage (OPS-07).
- **Why not**: Each of those three costs touches a rule the design must keep, and a template meets AI-09 without any of them.

### Alternative 2: A chatbot
- **Pros**: None recorded.
- **Cons**: It is not tied to the ranked queue.
- **Why not**: CLAUDE.md lists a chatbot unrelated to the queue as "not sufficient" (NO-13).

## Consequences

### Positive
- The text is deterministic: the same fusion record always gives the same wording.
- It works offline, with no network call and no key.
- It can be checked by the planned wording lint, which keeps system text to phrases such as "suspected loss", "needs verification" and "unusual pattern" (GRD-02).

### Negative
- The language is stiffer than free text.

### Risks
- **Open:** the Bangla template needs a review by a native speaker.

## Related

- [05-fusion-and-ranking.md](../05-fusion-and-ranking.md): the fusion record that the templates read.
- [07-operator-ui.md](../07-operator-ui.md): the evidence card and the Bangla alert sample.
- [08-api.md](../08-api.md): the rendered card and alert in the API response.
- [13-responsible-design-note.md](../13-responsible-design-note.md): safe wording rules.
