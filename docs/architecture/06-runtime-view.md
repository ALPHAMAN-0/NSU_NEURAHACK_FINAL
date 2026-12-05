# 6. Runtime view

Four scenarios show how the parts work together at run time. The sequences follow the code paths in
`nrw/api/state.py`, `nrw/fusion/recompute.py`, `nrw/ingest/pipeline.py` and `nrw/cases/transitions.py`. The detailed
timings are in [../../doc/10-resilience.md](../../doc/10-resilience.md).

## 6.1 Operator opens the queue

The queue reads the latest snapshot from memory. It does not call the intelligence service.

```mermaid
sequenceDiagram
    participant Op as "Operator browser"
    participant API as "api routes"
    participant ST as "AppState snapshot"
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

## 6.2 Ingest an upload, then recompute

The ingest call writes accepted rows. Recompute runs only when at least one row was accepted.

```mermaid
sequenceDiagram
    participant Op as "Operator or nrwctl"
    participant API as "api ingest route"
    participant P as "ingest pipeline"
    participant DB as "SQLite store"
    participant RC as "Recomputer"
    participant IN as "intelligence service"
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

## 6.3 Model service stops, then recovers

The probe checks the model service every 5 seconds by default. A change counts only after two equal results.

```mermaid
sequenceDiagram
    participant Probe as "api probe loop"
    participant IN as "intelligence service"
    participant RC as "Recomputer"
    participant ST as "AppState"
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

## 6.4 Case assignment and audit

Each action has a guard on the server. The UI only hides actions that would be refused.

```mermaid
sequenceDiagram
    participant Op as "Coordinator in the UI"
    participant API as "api case route"
    participant TR as "transitions"
    participant DB as "SQLite store"
    Op->>API: "transition request: assign with a review note when needed"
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
