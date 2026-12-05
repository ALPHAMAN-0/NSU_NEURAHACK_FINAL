# C4 model

The C4 model shows the architecture as maps at different zoom levels: first the whole system with its users and
neighbours, then the containers inside it, then the components inside each container. These pages are the single
source of the diagrams. The [arc42 pages](../02-arc42/README.md) link here instead of copying them.

| Level | Page | Shows | Audience |
|---|---|---|---|
| 1 | [01-system-context.md](01-system-context.md) | The platform as one box, its users and external systems | Everyone |
| 2 | [02-container.md](02-container.md) | The API Service, the Intelligence Service and the SQLite Store, and how they talk | Technical readers |
| 3 | [03-component.md](03-component.md) | The modules inside the API Service and the Intelligence Service | Developers |
| 4 | [04-code.md](04-code.md) | The fusion record, the core data shape of one DMA result | Developers |
| + | [05-deployment.md](05-deployment.md) | Where the containers run with Docker Compose | Operators |

## Legend

```mermaid
flowchart LR
    p(["<b>Person</b><br/>[Person]"])
    s["<b>Software system</b><br/>[Software System]"]
    c["<b>Container</b><br/>[Container]"]
    k["<b>Component</b><br/>[Component]"]
    x["<b>External system</b><br/>[External System]"]
    d[("<b>Data store</b><br/>[Container]")]
    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class p c4person
    class s c4system
    class c,d c4container
    class k c4component
    class x c4external
```

## Names used on every page

These names are used in the diagrams, in arc42, in the ADRs and in the RTM. Do not rename one on one page only.

| Kind | Name | Technology or type |
|---|---|---|
| Person (role) | Control room coordinator | Role |
| Person (role) | Crew lead | Role |
| Person (role) | NRW analyst | Role |
| Software system | NRW Command Platform | Two services and one store |
| Container | API Service | Python 3.12, FastAPI, Jinja2 and HTMX |
| Container | Intelligence Service | Python 3.12, FastAPI |
| Container | SQLite Store | SQLite file in WAL mode |
| External system | Data_Pack files | CSV, JSON and GeoJSON files, mounted read-only |
| External system | Web browser | Runs the operator UI |
| External system | Prometheus | Optional `obs` profile |
| External system | Locust | Optional `loadtest` profile |
| Component (API Service) | Operator UI, JSON API, Ingest Pipeline, Recompute, Fusion Policy, Ranking, Fallback Ranker, Explanations, Case Service, Runtime State | Python modules |
| Component (Intelligence Service) | Service App, Temporal Role, Hydraulic Role, Citizen Role, Impact Role | Python modules |

## Notation rules

1. Every element shows its name, its type in brackets, its technology (containers and components) and one line of
   responsibility.
2. Every arrow points one way and has a label: a verb phrase and the protocol.
3. Every diagram has a heading that gives its level and scope.
4. A diagram has at most about 20 elements. Larger areas are split.
5. Every element and arrow is backed by code, configuration or the README. Platform behaviour that the code calls
   directly is marked `(inferred)` in its label.

**Evidence:** `docker-compose.yml`, `nrw/api/app.py`, `nrw/intelligence/app.py`, `nrw/api/state.py`
