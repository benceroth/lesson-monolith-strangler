# Architecture

```mermaid
flowchart LR
    C[Clients / load generator] --> R[Router<br/>weights, header override,<br/>kill switch]
    F[(flags/flags.yaml)] -. live reload .-> R
    R -->|legacy, always for writes| M[Monolith<br/>invoices, pricing, capture]
    R -->|canary share + internal cohort| N[invoice-service<br/>new, same contract]
    R -. shadow copy of legacy-bound GETs .-> X[Mirror<br/>bounded queue, tokenize]
    X --> N
    X --> K[Comparator<br/>tolerance rules, report]
    R --> Q[/_router/metrics.json<br/>/metrics/]
    Q --> G[gates/evaluate.py<br/>exit code]
    G -->|FAIL| B[flagctl rollback<br/>weight = 0]
    B --> F
    M --> S[(capture store<br/>idempotency + outbox, sqlite)]
```

## Components

| Component | Responsibility | Notes |
|---|---|---|
| `router/` | Routes `GET /invoices/*`; everything else goes to the monolith. Records latency/status per backend. | Pure decision logic in `routing.py`; precedence in [rollout-rules](../runbooks/rollout-rules.md) |
| `flags/flags.yaml` | Weights, shadow %, cohort, exclusions, kill switch | Re-read on change, last good config kept on parse errors |
| `shadow/mirror` | Copies legacy-bound GETs to the new service with `X-Shadow: 1`, discards the response for the caller | Never blocks (bounded queue, drop + count), own timeout, GET only, tokenizes sensitive fields |
| `shadow/comparator` | Field-level diff: ignore / normalize timestamps / numeric tolerance / categorize | Output in finance language; non-zero exit on critical mismatches |
| `gates/` | Reads router metrics (+ monolith ledger), compares with `gates.yaml` | Exit 0 pass, 1 fail, 2 unreadable; `--strict` makes "no data" a failure |
| `write-path/` | Idempotent capture and transactional outbox on sqlite | Used by the monolith's `/payments/capture` |
| `load/` | Steady, month-end, promo profiles | Stands in for k6 |

## The loop

1. Router serves from flags. 2. Mirror + comparator catch behaviour differences before users see them. 3. Router metrics feed the gates. 4. A failing gate triggers `flagctl rollback` (weight 0), which the router picks up on the next request.

## Sequence: gate failure

```mermaid
sequenceDiagram
    participant L as Load
    participant R as Router
    participant N as invoice-service
    participant G as Gate evaluator
    participant O as Operator/script
    L->>R: GET /invoices/...
    R->>N: 25% of requests
    N-->>R: slow / 503 (injected)
    G->>R: GET /_router/metrics.json?window=3
    G-->>O: exit 1 (error_rate FAIL)
    O->>R: flagctl rollback (weight 0)
    L->>R: GET /invoices/...
    R-->>L: monolith (X-Backend: monolith)
```
