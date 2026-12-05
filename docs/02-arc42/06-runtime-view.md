# 6. Runtime view

Four scenarios show how the parts work together at run time. They follow the code paths in `nrw/api/state.py`,
`nrw/fusion/recompute.py`, `nrw/ingest/pipeline.py` and `nrw/cases/transitions.py`. The participants use the same names
as the [C4 Level 2 container view](../03-c4-model/02-container.md). The detailed timings are in
[doc/10-resilience.md](../../doc/10-resilience.md).

## 6.1 Operator opens the queue

The queue reads the latest snapshot from memory. It does not call the Intelligence Service.

```mermaid
sequenceDiagram
    participant Op as "Web browser"
    participant API as "API Service"
    participant ST as "Runtime State"
    Op->>API: "GET queue page or queue endpoint"
    API->>ST: "read latest snapshot"
    alt "no snapshot yet"
        ST-->>API: "none"
        API-->>Op: "503 no_snapshot_yet"
    else "snapshot exists"
        ST-->>API: "ranked records with ranker and reasons"
        API-->>Op: "queue with banner if fallback or degraded"
    end
```

**Points to note:** the queue endpoint is `GET /api/v1/queue` (`nrw/api/routes_api.py`). The banner names the reason when
the snapshot came from the fallback ranker or when a feed is degraded.

## 6.2 Ingest an upload, then recompute

The ingest call writes accepted rows. A recompute runs only when at least one row was accepted.

```mermaid
sequenceDiagram
    participant Op as "Operator or nrwctl"
    participant API as "API Service"
    participant P as "Ingest Pipeline"
    participant DB as "SQLite Store"
    participant RC as "Recompute"
    participant IN as "Intelligence Service"
    Op->>API: "POST ingest for one entity with a file"
    API->>P: "ingest bytes inside one write transaction"
    P->>P: "normalise and validate each row"
    P->>DB: "write accepted rows and rejection rows"
    P-->>API: "counts: accepted, rejected, unchanged"
    alt "at least one row accepted"
        API->>RC: "request recompute with trigger ingest"
        RC->>DB: "read one consistent view"
        RC->>IN: "POST scoring request"
        IN-->>RC: "role outputs per DMA"
        RC->>RC: "fuse per DMA, order, crew plan"
        RC->>DB: "write snapshot and fusion records"
    end
    API-->>Op: "batch result with rejection reasons"
```

**Points to note:** a whole-file failure (unreadable file, oversize upload, invalid JSON) writes nothing and returns
`file_invalid` (`nrw/ingest/pipeline.py`). A bad row is rejected with a reason code and its row number; the other rows
are kept ([ADR-0019](../../doc/adr/0019-row-level-ingest-rejection.md)).

## 6.3 Model service stops, then recovers

The probe checks the Intelligence Service every 5 seconds by default. A change counts only after two equal results.

```mermaid
sequenceDiagram
    participant Probe as "API Service probe loop"
    participant IN as "Intelligence Service"
    participant RC as "Recompute"
    participant ST as "Runtime State"
    Probe->>IN: "GET health"
    IN--xProbe: "no answer"
    Probe->>Probe: "second equal result confirms down"
    Probe->>RC: "request recompute with trigger probe"
    RC->>IN: "POST scoring request"
    IN--xRC: "connection failed"
    RC->>RC: "fallback ranker on stored data"
    RC->>ST: "snapshot with ranker fallback and every item for review"
    Note over Probe,ST: "The queue keeps being served. The banner names the reason"
    Probe->>IN: "GET health after restart"
    IN-->>Probe: "ok"
    Probe->>RC: "recompute with fusion when the snapshot is fallback"
    RC->>ST: "snapshot with ranker fusion"
```

**Points to note:** the recorded run shows the fallback engaged about 7 seconds after the service was stopped, and fusion
back about 10 seconds after it restarted (see [§10](10-quality-requirements.md)). The fallback ranker is described in
[ADR-0018](../../doc/adr/0018-rules-only-fallback-ranker.md).

## 6.4 Case assignment and audit

Each action has a guard on the server. The UI only hides actions that would be refused.

```mermaid
sequenceDiagram
    participant Op as "Control room coordinator in the UI"
    participant API as "API Service case route"
    participant TR as "Case transitions"
    participant DB as "SQLite Store"
    Op->>API: "transition request: assign, with a review note when needed"
    API->>TR: "run transition"
    TR->>DB: "read case and current status"
    alt "guard refuses"
        TR-->>API: "refusal code"
        API-->>Op: "redirect with the refusal, nothing written"
    else "guard passes"
        TR->>DB: "update case status and owner"
        TR->>DB: "append one audit event"
        TR-->>API: "updated case"
        API-->>Op: "case page with the new status"
    end
```

**Points to note:** the audit event carries the actor, the time and the versions. The history tables are append-only
(triggers abort any UPDATE or DELETE, see [§8](08-crosscutting-concepts.md)), so a later action adds a new event instead
of changing an old one.

**Evidence:** `nrw/api/state.py`, `nrw/fusion/recompute.py`, `nrw/ingest/pipeline.py`, `nrw/cases/transitions.py`,
`nrw/api/routes_api.py`, `ops/evidence/resilience/`
