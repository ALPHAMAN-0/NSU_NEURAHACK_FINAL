# C4 Level 1: System Context, whole platform

This diagram shows the NRW Command Platform as one box, the three roles of people who use it and the external
systems it reads from or serves. It is for everyone, including judges and new maintainers.

```mermaid
flowchart TB
    coord(["<b>Control room coordinator</b><br/>[Person]<br/>Reads the ranked queue and assigns cases"])
    crew(["<b>Crew lead</b><br/>[Person]<br/>Acknowledges cases and records status"])
    analyst(["<b>NRW analyst</b><br/>[Person]<br/>Validates signals and marks false positives"])
    platform["<b>NRW Command Platform</b><br/>[Software System]<br/>Ranks DMA investigation work with evidence, confidence and case ownership"]
    browser["<b>Web browser</b><br/>[External System]<br/>Shows the operator UI"]
    files["<b>Data_Pack files</b><br/>[External System]<br/>Synthetic CSV, JSON and GeoJSON inputs, mounted read-only"]
    prom["<b>Prometheus</b><br/>[External System]<br/>Optional scraper of health and metrics"]
    locust["<b>Locust</b><br/>[External System]<br/>Optional load test on the queue endpoint"]

    coord -->|"Reads the queue and cases using<br/>[HTTP in a browser]"| browser
    crew -->|"Updates case status using<br/>[HTTP in a browser]"| browser
    analyst -->|"Reviews signals using<br/>[HTTP in a browser]"| browser
    browser -->|"Requests pages and JSON using<br/>[HTTP on 127.0.0.1]"| platform
    files -->|"Loaded at start and by upload or replay using<br/>[file read]"| platform
    prom -->|"Scrapes health and metrics using<br/>[HTTP]"| platform
    locust -->|"Reads the ranked queue using<br/>[HTTP JSON]"| platform

    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class coord,crew,analyst c4person
    class platform c4system
    class browser,files,prom,locust c4external
```

## Elements

| Element | Type | Technology | Responsibility |
|---------|------|------------|----------------|
| Control room coordinator | Person (role) | Browser | Reads the ranked queue, the evidence and the case list; assigns cases |
| Crew lead | Person (role) | Browser | Acknowledges cases and records status |
| NRW analyst | Person (role) | Browser | Validates a signal and marks a false positive with a reason |
| NRW Command Platform | Software system | Two Python services and one SQLite file | Ingests the data, scores each DMA, ranks the queue and keeps case audit |
| Web browser | External system | Any modern browser | Renders the server-side pages |
| Data_Pack files | External system | CSV, JSON, GeoJSON | Synthetic input files; the folder is mounted read-only into the API Service |
| Prometheus | External system (optional) | Prometheus, `obs` profile | Scrapes the metrics endpoints of both services |
| Locust | External system (optional) | Locust, `loadtest` profile | Sends load to the queue endpoint and writes the results |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Control room coordinator | Web browser | Reads the queue and cases | Browser |
| Crew lead | Web browser | Updates case status | Browser |
| NRW analyst | Web browser | Reviews signals | Browser |
| Web browser | NRW Command Platform | Requests pages and JSON | HTTP on 127.0.0.1, port 8000 |
| Data_Pack files | NRW Command Platform | Loaded at start, uploaded or replayed | File read, read-only mount |
| Prometheus | NRW Command Platform | Scrapes health and metrics | HTTP |
| Locust | NRW Command Platform | Reads the ranked queue | HTTP JSON |

The platform does not call any external service on the network at run time. Scripts and fonts are vendored in the
repository (`nrw/api/static/VENDORED.md`). There is no SCADA, billing or customer-information integration.

**Evidence:** `README.md`, `docker-compose.yml`, `nrw/api/static/VENDORED.md`, `doc/01-problem-and-scope.md`
