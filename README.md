<div align="center">

<!-- Animated Futuristic Header Banner -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:060b19,45:0d2547,100:00d4ff&height=220&section=header&text=BlastTrace&fontSize=76&fontColor=ffffff&fontAlignY=38&animation=fadeIn&desc=Context%2C%20Connected%20%E2%80%94%20Graph-Native%20Software%20Reliability&descSize=19&descAlignY=63&descColor=7dd3fc" width="100%" alt="BlastTrace Header" />

<!-- Animated Typing Subheadline -->
<a href="#relate--the-connected-intelligence-layer">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=20&duration=2800&pause=900&color=38BDF8&center=true&vCenter=true&multiline=false&width=760&height=44&lines=Predict+the+blast+radius+of+every+change+before+deployment.;Trace+production+failures+back+to+their+exact+source+commit.;Learn+continuously+from+every+engineering+investigation." alt="BlastTrace Capabilities" />
</a>

<br/>

<!-- Tech Stack Badges -->
<p>
  <img src="https://img.shields.io/badge/Graph%20DB-Relate%20by%20Neo4j-008CC1?style=for-the-badge&logo=neo4j&logoColor=white" alt="Relate by Neo4j" />
  <img src="https://img.shields.io/badge/Mode-Embedded%20Single%20File-0EA5E9?style=for-the-badge&logo=databricks&logoColor=white" alt="Embedded Single File" />
  <img src="https://img.shields.io/badge/Vector%20Memory-ChromaDB-F97316?style=for-the-badge&logo=semanticweb&logoColor=white" alt="ChromaDB" />
  <img src="https://img.shields.io/badge/AI%20Reasoning-Groq-F55036?style=for-the-badge&logo=lightning&logoColor=white" alt="Groq" />
  <img src="https://img.shields.io/badge/Backend-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Python-3.13+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Graph%20UI-Cytoscape.js-6366F1?style=for-the-badge&logo=javascript&logoColor=white" alt="Cytoscape.js" />
</p>

<!-- Quick Navigation Bar -->
<p>
  <a href="#relate--the-connected-intelligence-layer"><strong>Relate Graph Engine</strong></a> •
  <a href="#2-software-factory--predict-before-deployment"><strong>Software Factory</strong></a> •
  <a href="#3-observability--trace-backwards-from-an-alert"><strong>Observability & RCA</strong></a> •
  <a href="#getting-started"><strong>Getting Started</strong></a> •
  <a href="#integration-endpoints"><strong>API Reference</strong></a>
</p>

</div>

---

## Overview

**BlastTrace** is an AI-powered software reliability platform that connects Jira requirements, source code, GitHub commits, pull requests, CI/CD deployments, and production alerts inside a persistent knowledge graph powered by **Relate by Neo4j**.

Modern engineering teams operate across fragmented tools—Jira, GitHub, CI/CD pipelines, and observability platforms. When a production failure hits, every tool holds only one piece of the puzzle. BlastTrace continuously links these artifacts as software is built and shipped, giving engineers structural, evidence-backed intelligence before deployment and during incident response.

| Engine | Core Capability | Graph Role |
| :--- | :--- | :--- |
| **Software Factory** *(Proactive)* | Predicts affected files and microservices, generates targeted test blueprints, and verifies PR diffs against requirements. | Maps `Jira ➔ Source File ➔ Service` evidence and writes `predicted_impact` edges. |
| **Observability & RCA** *(Reactive)* | Connects production alerts to delivery history, filters out unsupported suspects, ranks probable root causes, and learns from engineer feedback. | Executes directional delivery-path traversal and persists `validated_cause` / `rejected_cause` learning. |

---

## Relate — The Connected Intelligence Layer

| Configuration | Implementation |
| :--- | :--- |
| **Database Mode** | **Single file** — Embedded Python persistent database (`relate-db==1.5.0`, imported via `import relate`) |
| **Persistent Store** | `data/blasttrace.rl` (relative to the project directory) |
| **Why Single-File Mode?** | The graph persists across restarts, stays directly alongside the FastAPI application, and can be inspected independently without deploying or managing a separate Neo4j server, Neo4j Desktop, or Docker container. |
| **What the Graph Models** | Jira requirements, ownership metadata, source files, commits, pull requests, deployments, services, environments, production alerts, and engineer validation evidence. |

> [!IMPORTANT]
> **Why a Graph Instead of Vector Search Alone?**
> Vector search can find code that *looks* textually similar to a ticket or error message, but it cannot verify system lineage. **Relate** provides deterministic structural truth: which ticket a commit implements, which pull request carried it, which deployment actually shipped it to production, and which service was updated. BlastTrace treats the graph as the primary reasoning gatekeeper—never letting unverified text similarity hallucinate a root cause.

```mermaid
flowchart LR
    classDef req fill:#1e3a8a,stroke:#60a5fa,stroke-width:2px,color:#ffffff
    classDef dev fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#e0f2fe
    classDef ops fill:#3b0764,stroke:#c084fc,stroke-width:2px,color:#f3e8ff
    classDef alert fill:#7f1d1d,stroke:#f87171,stroke-width:2px,color:#fee2e2
    classDef code fill:#064e3b,stroke:#34d399,stroke-width:2px,color:#d1fae5

    J["Jira Requirement"]:::req -->|implemented_by| C["Commit"]:::dev
    C -->|included_in| P["Pull Request"]:::dev
    D["Deployment"]:::ops -->|contains_pr| P
    D -->|updates| S["Service"]:::ops
    A["Monitoring Alert"]:::alert -->|fired_on| S
    J -.->|matched_code| F["Source File"]:::code
    C -.->|changed_file| F
    F -->|belongs_to_service| S
    J -.->|predicted_impact| S
    A -.->|validated_cause / rejected_cause| C
```

---

### 1. Build the Software Knowledge Graph

The codebase indexer scans the E-Bikes repository, chunks source files, and builds two synchronized layers of engineering context:

* **Relate (`data/blasttrace.rl`):** Stores repository-scoped `file` and `service` entities, `belongs_to_service` topology edges, and structural metadata via parameterized Cypher queries.
* **ChromaDB (`chroma_db/`):** Stores searchable code chunks, embeddings, and file/service metadata for code-level retrieval.

As Jira requirements, GitHub changes, and CI/CD deployment events arrive, BlastTrace incrementally updates the same persistent graph. Jira ownership is preserved as ticket metadata, while commit diffs and AI-generated summaries attach directly to the delivery lineage.

---

### 2. Software Factory — Predict Before Deployment

When a new requirement is created in Atlassian Jira, its webhook delivers the issue key, description, and assignee to BlastTrace:

1. **Record Requirement:** Creates or updates the `jira` entity in **Relate**.
2. **Retrieve Code Context:** Queries **ChromaDB** to locate relevant source chunks in the indexed codebase.
3. **Link Structural Evidence:** Persists `matched_code` evidence edges in **Relate** and connects the ticket to impacted services via `belongs_to_service` topology.
4. **Visualize Predicted Blast Radius:** Writes `predicted_impact` relationships rendered live beside the blueprint in the Software Factory dashboard.
5. **Generate & Publish Blueprint:** **Groq** combines retrieved code and `.blasttrace_rules.md` engineering standards to produce a structured Test & Blast-Radius Blueprint—automatically published back to the Jira issue when credentials are configured.
6. **Verify Pull Requests:** The PR verification endpoint checks submitted diffs against the generated blueprint and flags missing acceptance criteria or test coverage.

```mermaid
flowchart LR
    classDef trigger fill:#1e3a8a,stroke:#60a5fa,stroke-width:2px,color:#fff
    classDef graph fill:#0369a1,stroke:#38bdf8,stroke-width:2px,color:#fff
    classDef ai fill:#7c2d12,stroke:#fb923c,stroke-width:2px,color:#fff
    classDef ui fill:#065f46,stroke:#34d399,stroke-width:2px,color:#fff

    J["Live Jira Issue"]:::trigger --> R["Relate: Requirement Node"]:::graph
    J --> V["ChromaDB: Relevant Code"]:::ai
    V --> M["Relate: Matched Files & Predicted Services"]:::graph
    R --> M
    M --> G["Groq: Test & Blast-Radius Blueprint"]:::ai
    B["Repository Rulebook"]:::trigger --> G
    V --> G
    G --> U["Software Factory Dashboard"]:::ui
    G --> A["Jira Comment"]:::ui
```

> [!NOTE]
> **Strict Separation of Prediction vs. Production Proof:** `predicted_impact` and `matched_code` edges are isolated from recorded delivery edges (`LINK` vs. `EVIDENCE`), ensuring a pre-deployment prediction can never masquerade as deployment proof during production RCA.

---

### 3. Observability — Trace Backwards from an Alert

BlastTrace ingests Datadog webhook alerts and AppDynamics-style APM traces—including failing service, transaction, function name, observed latency, and baseline latency—and correlates events sharing an incident identifier inside **Relate**.

```mermaid
flowchart TD
    classDef alert fill:#7f1d1d,stroke:#f87171,stroke-width:2px,color:#fff
    classDef graph fill:#0369a1,stroke:#38bdf8,stroke-width:2px,color:#fff
    classDef gate fill:#4c1d95,stroke:#a78bfa,stroke-width:2px,color:#fff
    classDef drop fill:#334155,stroke:#94a3b8,stroke-width:1.5px,color:#cbd5e1
    classDef ai fill:#7c2d12,stroke:#fb923c,stroke-width:2px,color:#fff
    classDef learn fill:#065f46,stroke:#34d399,stroke-width:2px,color:#fff

    A["Incoming Production Alert / APM Trace"]:::alert --> S["Relate: Affected Service & Runtime Dependencies"]:::graph
    S --> D["Relate: Recorded Deployments"]:::graph
    D --> P["Relate: Connected Pull Requests"]:::graph
    P --> C["Relate: Candidate Commits"]:::graph
    C --> F{"Valid Delivery Path in Relate?"}:::gate
    F -->|No| X["Exclude Candidate with Explicit Reason"]:::drop
    F -->|Yes| E["Graph Path Score + Historical Relate Feedback + Component Match"]:::graph
    E --> G["Shortlist Top-3 Verified Suspects for Groq Diff Analysis"]:::ai
    G --> R["Ranked RCA Hypotheses & Auditable Evidence Paths"]:::learn
    R --> H["Engineer Validation in Analytics"]:::learn
    H --> K["Persist validated_cause / rejected_cause in Relate"]:::graph
```

#### Graph-Gated Multi-Stage Evidence Pipeline

Instead of running blind similarity searches over an entire repository, BlastTrace uses **Relate** as a deterministic structural filter before any AI reasoning begins:

| Stage | Engine | Role in Root Cause Analysis |
| :--- | :--- | :--- |
| **Stage 1 — Deterministic Gatekeeping** | **Relate Cypher + `rca_reasoning.py`** | Executes typed, directional traversal (`Alert ➔ Service ➔ Deployment ➔ PR ➔ Commit`). Automatically disqualifies commits lacking a valid deployment path, failed/unfinished releases, post-alert deployments, or mismatched environments. Missing chronology is flagged transparently rather than invented. |
| **Stage 2 — Structural & Historical Scoring** | **Relate Path & Feedback Evidence** | Evaluates structural path integrity, `changed_file` / component matches, and prior engineer validation relationships (`validated_cause` / `rejected_cause`) persisted in Relate to shortlist up to **3 graph-verified candidates**. |
| **Stage 3 — Scoped Diff Reasoning** | **ChromaDB + Groq** | Retrieves code context strictly for the graph-verified shortlist and inspects the actual diffs alongside incident telemetry to synthesize human-readable root cause explanations and final hypothesis ordering. |

> [!TIP]
> **Evidence-Backed Hypotheses, Never Hallucinations:** Every ranked hypothesis is accompanied by its exact Relate traversal path and diff evidence for human review. If no supported delivery path exists in the graph, BlastTrace returns an **inconclusive investigation** rather than fabricating a culprit.

---

### 4. Engineer Feedback — Persistent Graph Learning

When engineers validate or reject shortlisted candidates in **Analytics**, BlastTrace writes durable `validated_cause` and `rejected_cause` evidence edges in **Relate** linking the incident directly to the reviewed commits (and updates path/commit feedback weights). Resolution notes are also indexed in ChromaDB.

Future investigations with matching incident context read this stored Relate evidence directly—turning individual triage sessions into cumulative, persistent organizational memory.

---

### Graph Data Model

Relate stores `Entity` nodes with repository-scoped identifiers and a `node_type` property. Relationships are partitioned into `LINK` (delivery & operational topology) and `EVIDENCE` (semantic matches, file provenance, and human validation) with a `link_type` property so diagnostic evidence never creates artificial shortcuts in deployment-path RCA.

| Relationship (`link_type`) | Category | Connected Entities |
| :--- | :--- | :--- |
| `belongs_to_service` | Topology | Source File ➔ Service |
| `depends_on` | Topology | Service ➔ Dependency Service *(where recorded)* |
| `implemented_by` | Delivery Lineage | Jira ➔ Commit |
| `included_in` | Delivery Lineage | Commit ➔ Pull Request |
| `contains_pr` | Delivery Lineage | Deployment ➔ Pull Request |
| `updates` | Delivery Lineage | Deployment ➔ Service |
| `fired_on` | Observability | Alert ➔ Affected Service |
| `matched_code` | Evidence | Jira ➔ Retrieved Source File |
| `predicted_impact` | Prediction | Jira ➔ Potentially Affected Service |
| `changed_file` | Evidence | Commit ➔ Indexed Source File *(where available)* |
| `validated_cause` / `rejected_cause` | Learning Evidence | Alert ➔ Engineer-Reviewed Commit |

The standalone **Knowledge Graph** view renders the live Relate store alongside a real-time session execution trace. **Software Factory** displays a focused, ticket-specific subgraph beside the blueprint, while **Investigate** and **Analytics** provide full-width incident triage and feedback workflows.

---

## Technology Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Graph Database** | **Relate by Neo4j** (`relate-db==1.5.0`) | Embedded single-file persistent graph (`data/blasttrace.rl`), Cypher queries, and connected lifecycle evidence |
| **Vector Store** | **ChromaDB** | Code chunk, commit diff, and resolution feedback semantic retrieval |
| **AI Reasoning** | **Groq** (`openai/gpt-oss-120b` default) / Optional **Ollama** | Diff summaries, test blueprint generation, PR verification, and scoped RCA synthesis |
| **Backend API** | **Python 3.13+**, **FastAPI**, **Uvicorn** | Live webhook ingestion, workflow orchestration, and graph/triage REST endpoints |
| **Frontend UI** | **HTML5**, **CSS3**, **JavaScript**, **Cytoscape.js** | Interactive command center, live graph explorer, and execution trace viewer |
| **Integrations** | **Jira**, **GitHub**, **Datadog**, **AppDynamics** | End-to-end SDLC and production observability event ingestion |

---

## Getting Started

These steps use **Windows PowerShell**. Run commands from the BlastTrace project root with **Python 3.13.5**, **Git**, and internet access. A Groq API key is required for the default LLM provider.

### 1. Clone BlastTrace and the E-Bikes Repository

Clone this BlastTrace repository and enter its directory, then clone the E-Bikes test workspace alongside it:

```powershell
git clone [https://github.com/kumarisneha4121-ops/ebikes-lwc.git](https://github.com/kumarisneha4121-ops/ebikes-lwc.git) ..\ebikes-lwc
```

The indexed workspace is the [Salesforce E-Bikes repository used by BlastTrace](https://github.com/kumarisneha4121-ops/ebikes-lwc) containing Lightning Web Components and Apex code. No Salesforce org is required to test local indexing and incident workflows.

### 2. Install Dependencies

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

> [!WARNING]
> Relate is installed via `requirements.txt` as **`relate-db==1.5.0`** (imported in Python as `import relate`). Do **not** install the unrelated PyPI package named `relate`.

### 3. Configure `.env`

Create a `.env` file next to `main.py`:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
BLASTTRACE_REPO_NAME=ebikes-lwc
BLASTTRACE_REPO_PATH=C:/path/to/ebikes-lwc

JIRA_DOMAIN=[https://your-team.atlassian.net](https://your-team.atlassian.net)
JIRA_EMAIL=your_atlassian_email
JIRA_API_TOKEN=your_atlassian_api_token
```

Replace `BLASTTRACE_REPO_PATH` with the absolute path to your local `ebikes-lwc` clone and supply your own [Groq Console](https://console.groq.com/keys) API key. Jira credentials are optional for local incident replay and only needed to publish blueprint comments to live Jira tickets.

`.blasttrace_rules.md` is read from your local E-Bikes checkout (or fetched from GitHub when unavailable locally). To use local **Ollama** instead of Groq, set `LLM_PROVIDER=ollama` and configure `OLLAMA_MODEL`.

### 4. Index the Codebase *(First-Time Setup)*

Run this before starting the backend server:

```powershell
$env:BLASTTRACE_REPO_PATH = (Resolve-Path ..\ebikes-lwc).Path
python codebase_indexer.py
```

This creates the persistent **Relate** file/service graph in `data/blasttrace.rl`, indexes code embeddings in **ChromaDB**, and writes an incremental hash ledger in `data/index_cache/`.

### 5. Start the Backend — Terminal 1

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs become available at `http://127.0.0.1:8000/docs`.

### 6. Ingest GitHub Changes & Deployments — Terminal 2

Open a second terminal at the project root and activate the virtual environment:

```powershell
.\venv\Scripts\Activate.ps1
python mozilla_ingestor.py
```

This fetches PR metadata from the E-Bikes repository (with built-in fallback metadata if GitHub rate limits are hit), forwards commit diffs to `/webhook/github`, and runs PR verification. Watch for `Pipeline active for PR-...`.

**Link the PR to a Deployment:** GitHub ingestion establishes `Jira ➔ Commit ➔ PR` edges; RCA also requires `Deployment ➔ Service` proof. For live pipelines, connect your CI/CD webhook to `/webhook/deployment`. For local testing, record a successful release for the ingested PR:

```powershell
$pr = Read-Host "Enter the exact PR ID printed by mozilla_ingestor.py (without the display prefix PR-)"
$release = @{
    deployment_id = "local-test-$pr"
    pr_id         = $pr
    service       = "salesforce-lwc"
    environment   = "production"
    status        = "success"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri [http://127.0.0.1:8000/webhook/deployment](http://127.0.0.1:8000/webhook/deployment) -ContentType 'application/json' -Body $release
```

To also prepare the Product Explorer latency scenario, run:

```powershell
python simulate_day_shift.py
```

### 7. Launch the Frontend — Terminal 3

From the BlastTrace root directory:

```powershell
python -m http.server 5500 --bind 127.0.0.1
```

Open the dashboard at: **`http://127.0.0.1:5500/index.html?api=http://127.0.0.1:8000`**

---

## Try BlastTrace

### Software Factory — Live Jira

1. Point an Atlassian Jira `issue_created` webhook to your `/webhook/jira` endpoint (using a controlled gateway/tunnel while keeping local management routes private).
2. Create and assign a requirement in Jira.
3. Open **Software Factory** to inspect the matched source files, predicted blast radius, generated test blueprint, and interactive Relate subgraph.
4. Check the Jira ticket for the published blueprint comment (when Jira credentials are configured).

### Incident Investigation — Datadog & APM

Send live Datadog alerts to `/webhook/alert` and correlated APM traces to `/webhook/appdynamics`. For local testing without an active monitoring subscription, **Investigate** provides three alert-replay triggers that execute the full live Relate traversal and RCA pipeline:

| Replay Trigger | Simulated Telemetry Input |
| :--- | :--- |
| **Product Explorer** | APM slowdown trace: `4,200 ms` vs. `150 ms` baseline |
| **Investigate Incident 1** | Product Explorer slowdown: `5,200 ms` vs. `300 ms` baseline |
| **Investigate Incident 2** | Category-filter failure trace: `5,000 ms` vs. `200 ms` baseline |

Open **Analytics** to inspect ranked hypotheses, supporting graph paths, and diffs. Validate or reject a candidate, then re-run a matching investigation to observe how Relate's stored feedback updates the ranking.

---

## E-Bikes Test Scenarios

The E-Bikes workspace includes two realistic defects paired with a standalone latency fixture so BlastTrace investigates genuine code evidence rather than hardcoded answers:

| Scenario / Ticket | Modified File | Introduced Defect | Expected Runtime Symptom |
| :--- | :--- | :--- | :--- |
| **SFDC-2101** — Category Filters | `force-app/main/default/classes/ProductController.cls` | Adds `Category__c = '__NO_MATCH__'` filter when `filters.categories == null` | Valid products vanish from Product Explorer search results |
| **SFDC-2102** — Product Selection | `force-app/main/default/lwc/productTileList/productTileList.js` | Changes emitted product identifier from `event.detail` to `event.detail?.id` | Product selection publishes missing or malformed IDs |
| **Latency Fixture** (`simulate_day_shift.py`) | `connectedCallback()` fixture | Introduces `setTimeout(() => this.loadProducts(), 4200)` | 4.2-second Product Explorer load spike |

---

## Integration Endpoints

| Method & Route | Purpose |
| :--- | :--- |
| `POST /webhook/jira` | Ingest live Atlassian Jira requirement & trigger Software Factory |
| `POST /webhook/github` | Ingest PR, commit, ticket linkage, and code diff evidence |
| `POST /webhook/github/verify` | Verify PR diff against the generated test blueprint |
| `POST /webhook/deployment` | Record release status, environment, PR, and target service |
| `POST /webhook/alert` | Ingest Datadog alert and initiate RCA pipeline |
| `POST /webhook/appdynamics` | Ingest correlated APM execution trace |
| `GET /api/graph` | Retrieve stored Relate nodes and edges |
| `GET /api/graph/events` | Stream live graph execution trace events |
| `GET /api/software-factory` | Retrieve Jira blueprints and predicted impact records |
| `GET /api/incidents` | List recorded production incidents |
| `GET /triage/{alert_id}` | Retrieve RCA evidence paths and ranked hypotheses |
| `POST /triage/{alert_id}/feedback` | Persist engineer validation (`validated_cause` / `rejected_cause`) |

---

## Persistent Data & Independent Relate Inspection

| Path | Contents |
| :--- | :--- |
| `data/blasttrace.rl` | Persistent single-file **Relate** knowledge graph |
| `chroma_db/` | Persisted code, commit, and feedback vector store |
| `data/index_cache/` | Incremental hash-based codebase indexing ledger |
| `triage_store.json` | Saved RCA investigations and validation records |

Keep these local stores between restarts—there is no need to re-ingest data on subsequent runs. To inspect the Relate single-file store directly, stop the backend and run:

```python
import relate

connection = relate.connect("data/blasttrace.rl", read_only=True)
try:
    print(connection.execute("""
        MATCH (n:Entity)
        RETURN n.node_type AS entity, count(n) AS total
    """).fetchall())
    print(connection.execute("""
        MATCH (a:Entity)-[r]->(b:Entity)
        RETURN r.link_type AS relationship, count(r) AS total
    """).fetchall())
finally:
    connection.close()
```

---

## Key Project Files & Verification

| File(s) | Responsibility |
| :--- | :--- |
| `main.py` | FastAPI server, live webhooks, and dual-engine orchestration |
| `relate_client.py`, `graph_manager.py` | Embedded Relate single-file access, Cypher reads/writes, and evidence capture |
| `rca_reasoning.py` | Typed deployment-path eligibility gatekeeping and context-specific feedback scoring |
| `codebase_indexer.py`, `chroma_manager.py` | Incremental source indexing and semantic retrieval |
| `mozilla_ingestor.py`, `simulate_day_shift.py` | Repeatable GitHub/PR ingestion and local release simulation |
| `diff_analyzer.py`, `llm_client.py` | Diff summarization, test blueprint generation, and scoped RCA synthesis |
| `jira_service.py`, `pr_verifier.py` | Jira blueprint publishing and automated PR verification |
| `feedback_service.py`, `triage_store.py` | Feedback context persistence and investigation history |
| `index.html`, `graph_visualizer.js`, `graph_trace.py` | Interactive command center dashboard, Cytoscape graph UI, and trace log |
| `demo_incidents.py` | Optional monitoring telemetry replay inputs |

To run optional regression checks verifying Relate persistence and graph-gated candidate selection:

```powershell
python test_rca_reasoning.py
python test_rca_relate.py
```

---

<div align="center">

**BlastTrace — Trace Every Incident in Context.**

Powered by [Relate by Neo4j](https://relatedb.ai/) • [ChromaDB](https://www.trychroma.com/) • [Groq](https://groq.com/)

<!-- Animated Futuristic Footer Wave -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:00d4ff,55:0d2547,100:060b19&height=110&section=footer" width="100%" alt="BlastTrace Footer" />

</div>