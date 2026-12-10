<div align="center">

<!-- Animated Futuristic Banner -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:020617,38:0f172a,78:0369a1,100:22d3ee&height=240&section=header&text=BlastTrace&fontSize=82&fontColor=ffffff&fontAlignY=37&animation=twinkling&desc=Context%2C%20Connected%20%E2%80%94%20Graph-Native%20Software%20Reliability%20Engine&descSize=18&descAlignY=62&descColor=bae6fd" width="100%" alt="BlastTrace Header" />

<!-- Animated CLI Telemetry Typing Banner -->
<a href="#relate--the-connected-intelligence-layer">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=19&duration=2600&pause=900&color=38BDF8&center=true&vCenter=true&multiline=false&width=820&height=46&lines=%24+blasttrace+predict+--before-deploy+%7C+Map+service+blast+radius+in+Relate;%24+blasttrace+trace+--from-alert+%7C+Isolate+verified+deployment+lineage;%24+blasttrace+learn+--from-engineers+%7C+Persist+validation+in+the+graph" alt="BlastTrace CLI Animation" />
</a>

<br/>

<!-- Core Stack Badges -->
<p>
  <img src="https://img.shields.io/badge/Graph%20Engine-Relate%20by%20Neo4j-008CC1?style=for-the-badge&logo=neo4j&logoColor=white" alt="Relate by Neo4j" />
  <img src="https://img.shields.io/badge/Storage-Embedded%20Single%20File-0284C7?style=for-the-badge&logo=databricks&logoColor=white" alt="Embedded Single File" />
  <img src="https://img.shields.io/badge/Vector%20Store-ChromaDB-EA580C?style=for-the-badge&logo=semanticweb&logoColor=white" alt="ChromaDB" />
  <img src="https://img.shields.io/badge/LLM%20Inference-Groq-F55036?style=for-the-badge&logo=lightning&logoColor=white" alt="Groq" />
  <img src="https://img.shields.io/badge/API-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Runtime-Python%203.13+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13+" />
  <img src="https://img.shields.io/badge/Graph%20Canvas-Cytoscape.js-6366F1?style=for-the-badge&logo=javascript&logoColor=white" alt="Cytoscape.js" />
</p>

<!-- Quick Jump Matrix -->
<p>
  <a href="#system-overview"><strong>Overview</strong></a> &nbsp;◈&nbsp;
  <a href="#relate--the-connected-intelligence-layer"><strong>Relate Graph Core</strong></a> &nbsp;◈&nbsp;
  <a href="#2-software-factory--predict-before-deployment"><strong>Software Factory</strong></a> &nbsp;◈&nbsp;
  <a href="#3-observability--trace-backwards-from-an-alert"><strong>Observability & RCA</strong></a> &nbsp;◈&nbsp;
  <a href="#getting-started"><strong>Quickstart</strong></a> &nbsp;◈&nbsp;
  <a href="#integration-endpoints"><strong>API Reference</strong></a>
</p>

<br/>

<!-- Futuristic Architecture Telemetry Grid -->
<table>
  <tr>
    <td align="center" width="25%">
      <br/>
      <strong>GRAPH BACKBONE</strong><br/>
      <sub>Embedded Single-File Store</sub><br/>
      <code>data/blasttrace.rl</code><br/>
      <sub>Zero external DB server</sub>
      <br/><br/>
    </td>
    <td align="center" width="25%">
      <br/>
      <strong>DUAL-ENGINE LOOP</strong><br/>
      <sub>Proactive + Reactive</sub><br/>
      <code>Predict ➔ Trace ➔ Learn</code><br/>
      <sub>Full SDLC coverage</sub>
      <br/><br/>
    </td>
    <td align="center" width="25%">
      <br/>
      <strong>RCA GATEKEEPER</strong><br/>
      <sub>Deterministic Filtering</sub><br/>
      <code>LINK vs EVIDENCE</code><br/>
      <sub>Zero hallucinated paths</sub>
      <br/><br/>
    </td>
    <td align="center" width="25%">
      <br/>
      <strong>PERSISTENT MEMORY</strong><br/>
      <sub>Human-in-the-Loop</sub><br/>
      <code>validated / rejected</code><br/>
      <sub>Compounding graph intel</sub>
      <br/><br/>
    </td>
  </tr>
</table>

</div>

<img src="https://capsule-render.vercel.app/api?type=rect&color=0:020617,50:00d4ff,100:020617&height=3" width="100%" alt="divider" />

## System Overview

**BlastTrace** is a graph-native software reliability platform that unifies Jira requirements, indexed source files, GitHub commits, pull requests, CI/CD deployments, and production alerts inside a persistent **Relate by Neo4j** knowledge graph.

Engineering teams operate across disconnected silos—issue trackers, Git repositories, release pipelines, and observability tools. When a production outage occurs, every tool holds only a fragment of the truth. BlastTrace captures and links these artifacts continuously as code is written and shipped, delivering structural, evidence-backed intelligence before deployment and during live incident triage.

| Engine | Operating Mode | Core Capability | Relate Graph Responsibility |
| :--- | :---: | :--- | :--- |
| **Software Factory** | `PROACTIVE` | Predicts affected files and services, generates targeted test blueprints, and verifies PR diffs against requirements. | Maps `Jira ➔ Source File ➔ Service` context and records isolated `predicted_impact` edges. |
| **Observability & RCA** | `REACTIVE` | Connects production alerts to release history, disqualifies unsupported suspects, ranks probable root causes, and learns from engineers. | Runs typed delivery-path traversal (`Alert ➔ Service ➔ Deployment ➔ PR ➔ Commit`) and persists `validated_cause` / `rejected_cause` learning. |

```text
┌───────────────────────────────────────────────────────────────────────────────────┐
│  BLASTTRACE LIVE INTELLIGENCE LOOP                                                │
├───────────────────────────────────────────────────────────────────────────────────┤
│  [01] INDEX      Codebase AST/chunks ──► Relate (belongs_to_service) + ChromaDB   │
│  [02] PREDICT    Jira Requirement    ──► Matched files ──► Predicted Blast Radius │
│  [03] SHIP       Commit ──► PR       ──► Deployment    ──► Service Topology       │
│  [04] ISOLATE    Production Alert    ──► Graph Gatekeeper prunes invalid paths    │
│  [05] SYNTHESIZE Top-3 Graph Suspects──► Scoped Diff Analysis via Groq            │
│  [06] EVOLVE     Engineer Validation ──► Persistent Relate Evidence Edges         │
└───────────────────────────────────────────────────────────────────────────────────┘
```

<img src="https://capsule-render.vercel.app/api?type=rect&color=0:020617,50:00d4ff,100:020617&height=3" width="100%" alt="divider" />

## Relate — The Connected Intelligence Layer

| Configuration | Implementation |
| :--- | :--- |
| **Database Mode** | **Single file** — Embedded Python persistent database (`relate-db==1.5.0`, imported via `import relate`) |
| **Persistent Store** | `data/blasttrace.rl` *(relative to the project directory)* |
| **Why Single-File Mode?** | The graph persists across restarts, stays directly alongside the FastAPI backend, and can be inspected independently without deploying or managing a separate Neo4j server, Neo4j Desktop, or Docker container. |
| **Modeled Entities** | Jira requirements, ownership metadata, source files, commits, pull requests, deployments, services, environments, monitoring alerts, and engineer validation evidence. |

> [!IMPORTANT]
> **Why Graph-Gated Reasoning Beats Flat Vector Search**
> Vector search can surface code that *looks* textually similar to a ticket or error message, but it cannot verify system lineage. **Relate** enforces deterministic structural truth: which requirement a commit implemented, which PR carried it, which deployment shipped it to production, and which service received the release. BlastTrace uses the graph as its primary reasoning gatekeeper—preventing unverified similarity matches from masquerading as root causes.

```mermaid
flowchart LR
    classDef reqNode fill:#1e3a8a,stroke:#60a5fa,stroke-width:2px,color:#ffffff
    classDef devNode fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#e0f2fe
    classDef opsNode fill:#3b0764,stroke:#c084fc,stroke-width:2px,color:#f3e8ff
    classDef alertNode fill:#7f1d1d,stroke:#f87171,stroke-width:2px,color:#fee2e2
    classDef codeNode fill:#064e3b,stroke:#34d399,stroke-width:2px,color:#d1fae5

    J["Jira Requirement"]:::reqNode -->|implemented_by| C["Commit"]:::devNode
    C -->|included_in| P["Pull Request"]:::devNode
    D["Deployment"]:::opsNode -->|contains_pr| P
    D -->|updates| S["Service"]:::opsNode
    A["Monitoring Alert"]:::alertNode -->|fired_on| S
    J -.->|matched_code| F["Source File"]:::codeNode
    C -.->|changed_file| F
    F -->|belongs_to_service| S
    J -.->|predicted_impact| S
    A -.->|validated_cause / rejected_cause| C
```

---

### 1. Build the Software Knowledge Graph

The codebase indexer scans the E-Bikes repository, chunks source files, and constructs two synchronized context layers:

* **Relate (`data/blasttrace.rl`):** Stores repository-scoped `file` and `service` entities, `belongs_to_service` topology edges, and operational metadata via parameterized Cypher queries.
* **ChromaDB (`chroma_db/`):** Stores searchable code chunks, embeddings, and file/service metadata for code-level semantic retrieval.

As Jira requirements, GitHub changes, and CI/CD deployment events arrive, BlastTrace incrementally updates the same persistent graph. Jira ownership is preserved as ticket metadata, while commit diffs and AI-generated summaries attach directly to the delivery chain.

---

### 2. Software Factory — Predict Before Deployment

When a new requirement is created in Atlassian Jira, its webhook delivers the issue key, description, and assignee to BlastTrace:

1. **Record Requirement:** Creates or updates the `jira` entity in **Relate**.
2. **Retrieve Code Context:** Queries **ChromaDB** to locate relevant source chunks from the indexed repository.
3. **Link Structural Evidence:** Persists `matched_code` evidence edges in **Relate** and connects the ticket to impacted services through `belongs_to_service` topology.
4. **Visualize Predicted Blast Radius:** Writes `predicted_impact` relationships displayed live beside the blueprint in the Software Factory dashboard.
5. **Generate & Publish Blueprint:** **Groq** combines retrieved code and `.blasttrace_rules.md` engineering standards to produce a structured Test & Blast-Radius Blueprint—automatically published back to the original Jira issue when credentials are configured.
6. **Verify Pull Requests:** The PR verification endpoint inspects submitted diffs against the blueprint and flags missing acceptance criteria or test coverage.

```mermaid
flowchart LR
    classDef triggerNode fill:#1e3a8a,stroke:#60a5fa,stroke-width:2px,color:#ffffff
    classDef relateNode fill:#0369a1,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    classDef aiNode fill:#7c2d12,stroke:#fb923c,stroke-width:2px,color:#ffffff
    classDef uiNode fill:#065f46,stroke:#34d399,stroke-width:2px,color:#ffffff

    J["Live Jira Issue"]:::triggerNode --> R["Relate: Requirement Node"]:::relateNode
    J --> V["ChromaDB: Relevant Code"]:::aiNode
    V --> M["Relate: Matched Files & Predicted Services"]:::relateNode
    R --> M
    M --> G["Groq: Test & Blast-Radius Blueprint"]:::aiNode
    B["Repository Rulebook"]:::triggerNode --> G
    V --> G
    G --> U["Software Factory Dashboard"]:::uiNode
    G --> A["Jira Comment"]:::uiNode
```

> [!NOTE]
> **Strict Isolation of Predictions vs. Delivery Proof:** `predicted_impact` and `matched_code` edges are kept distinct from recorded deployment edges (`LINK` vs. `EVIDENCE`), ensuring a pre-deployment prediction can never act as false deployment proof during RCA.

---

### 3. Observability — Trace Backwards from an Alert

BlastTrace ingests Datadog webhook alerts and AppDynamics-style APM traces—including failing service, transaction, function name, observed latency, and baseline latency—and correlates events sharing an incident identifier inside **Relate**.

```mermaid
flowchart TD
    classDef alertNode fill:#7f1d1d,stroke:#f87171,stroke-width:2px,color:#ffffff
    classDef relateNode fill:#0369a1,stroke:#38bdf8,stroke-width:2px,color:#ffffff
    classDef gateNode fill:#4c1d95,stroke:#a78bfa,stroke-width:2px,color:#ffffff
    classDef dropNode fill:#334155,stroke:#94a3b8,stroke-width:1.5px,color:#cbd5e1
    classDef aiNode fill:#7c2d12,stroke:#fb923c,stroke-width:2px,color:#ffffff
    classDef learnNode fill:#065f46,stroke:#34d399,stroke-width:2px,color:#ffffff

    A["Incoming Production Alert / APM Trace"]:::alertNode --> S["Relate: Affected Service & Runtime Dependencies"]:::relateNode
    S --> D["Relate: Recorded Deployments"]:::relateNode
    D --> P["Relate: Connected Pull Requests"]:::relateNode
    P --> C["Relate: Candidate Commits"]:::relateNode
    C --> F{"Valid Delivery Path in Relate?"}:::gateNode
    F -->|No| X["Exclude Candidate with Explicit Reason"]:::dropNode
    F -->|Yes| E["Graph Path Score + Historical Relate Feedback + Component Match"]:::relateNode
    E --> G["Shortlist Top-3 Verified Suspects for Groq Diff Analysis"]:::aiNode
    G --> R["Ranked RCA Hypotheses & Auditable Evidence Paths"]:::learnNode
    R --> H["Engineer Validation in Analytics"]:::learnNode
    H --> K["Persist validated_cause / rejected_cause in Relate"]:::relateNode
```

#### Graph-Gated Multi-Stage Evidence Pipeline

Instead of running blind similarity searches across thousands of unrelated commits, BlastTrace executes a strict three-stage pipeline anchored in **Relate**:

| Stage | Engine | Role in Root Cause Analysis |
| :--- | :--- | :--- |
| **Stage 1 — Deterministic Gatekeeping** | **Relate Cypher + `rca_reasoning.py`** | Executes typed, directional traversal (`Alert ➔ Service ➔ Deployment ➔ PR ➔ Commit`). Automatically disqualifies commits without a valid deployment path, failed/unfinished releases, post-alert deployments, or mismatched environments. Missing chronology is surfaced transparently rather than invented. |
| **Stage 2 — Structural & Historical Scoring** | **Relate Path & Feedback Evidence** | Evaluates graph path integrity, `changed_file` / component matches, and persisted engineer feedback edges (`validated_cause` / `rejected_cause`) to shortlist up to **3 graph-verified candidates**. |
| **Stage 3 — Scoped Diff Reasoning** | **ChromaDB + Groq** | Retrieves code context strictly for the graph-verified shortlist and inspects the actual commit diffs alongside runtime telemetry to produce explainable hypotheses and final candidate ordering. |

```mermaid
sequenceDiagram
    autonumber
    participant A as Datadog / APM Alert
    participant R as Relate (data/blasttrace.rl)
    participant G as RCA Gatekeeper
    participant V as ChromaDB
    participant L as Groq Reasoning
    participant H as Engineer (Analytics)

    A->>R: Record Alert node & fired_on edge
    R->>G: Return Service, Deployments, PRs, Commits & Evidence
    rect rgb(30, 41, 59)
        Note over G: Deterministic Structural Filtering
        G->>G: Reject unsupported paths, failed/post-alert releases & env mismatches
        G->>G: Score valid paths + historical validated/rejected edges
    end
    G->>V: Fetch semantic context for graph-eligible commits ONLY
    V-->>G: Scoped code & diff embeddings
    G->>L: Send Top-3 verified suspects + actual diffs + telemetry
    L-->>H: Ranked RCA hypotheses & auditable Relate evidence paths
    H->>R: Persist validated_cause / rejected_cause edges & updated weights
```

> [!TIP]
> **Evidence-Backed Hypotheses, Zero Fabrications:** Every ranked hypothesis includes its exact Relate traversal path and diff evidence for engineer review. If required delivery evidence is absent from the graph, BlastTrace returns an **inconclusive investigation** rather than guessing a culprit.

---

### 4. Engineer Feedback — Persistent Graph Learning

When engineers validate or reject shortlisted candidates in **Analytics**, BlastTrace writes durable `validated_cause` and `rejected_cause` `EVIDENCE` relationships in **Relate** from the incident to the reviewed commits and updates path/commit feedback weights. Resolution notes are also stored in ChromaDB.

Subsequent investigations with matching incident context read this persisted Relate evidence directly—transforming individual triage decisions into compounding operational intelligence.

---

### Graph Data Model

Relate stores `Entity` nodes using repository-scoped identifiers (`{repo}::{type}::{id}`) and a `node_type` property. Relationships are strictly separated into `LINK` (delivery & operational topology) and `EVIDENCE` (semantic matches, changed-file provenance, and human validation) via a `link_type` property so diagnostic evidence never creates artificial shortcuts during deployment-based RCA.

| Relationship (`link_type`) | Edge Label | Category | Connected Entities |
| :--- | :---: | :--- | :--- |
| `belongs_to_service` | `LINK` | Topology | Source File ➔ Service |
| `depends_on` | `LINK` | Topology | Service ➔ Dependency Service *(where recorded)* |
| `runs_in` | `LINK` | Runtime | Service ➔ Environment |
| `implemented_by` | `LINK` | Delivery Lineage | Jira ➔ Commit |
| `included_in` | `LINK` | Delivery Lineage | Commit ➔ Pull Request |
| `contains_pr` | `LINK` | Delivery Lineage | Deployment ➔ Pull Request |
| `updates` | `LINK` | Delivery Lineage | Deployment ➔ Service |
| `fired_on` | `LINK` | Observability | Alert ➔ Affected Service |
| `predicted_impact` | `LINK` | Pre-Deploy Prediction | Jira ➔ Potentially Affected Service |
| `matched_code` | `EVIDENCE` | Semantic Provenance | Jira ➔ Retrieved Source File |
| `changed_file` | `EVIDENCE` | Diff Provenance | Commit ➔ Indexed Source File *(where available)* |
| `validated_cause` / `rejected_cause` | `EVIDENCE` | Learning Memory | Alert ➔ Engineer-Reviewed Commit |

The standalone **Knowledge Graph** view renders the live Relate store alongside a real-time session execution trace. **Software Factory** displays a focused, ticket-specific subgraph beside the generated blueprint, while **Investigate** and **Analytics** provide full-width incident triage and feedback controls.

<details>
<summary><strong>Peek Under the Hood — Live Cypher Patterns Executed by <code>graph_manager.py</code></strong></summary>

```cypher
// 1. Idempotent Entity Upsert (Jira, Commit, PR, Deployment, Service, Alert)
MERGE (n:Entity {id: $id})
SET n += $props

// 2. Typed Delivery Topology Link with Calibrated Edge Weight
MERGE (a:Entity {id: $source})
MERGE (b:Entity {id: $target})
MERGE (a)-[r:LINK]->(b)
ON CREATE SET r.weight = $weight
SET r.link_type = $link_type,
    r.weight = coalesce(r.weight, $weight)

// 3. Isolated Evidence Edge (Never pollutes deployment-path RCA traversals)
MATCH (a:Entity {id: $source}), (b:Entity {id: $target})
MERGE (a)-[r:EVIDENCE]->(b)
SET r.link_type = $relationship

// 4. Shortest Path Topology Inspection
MATCH (a:Entity {id: $source}), (b:Entity {id: $target})
MATCH p = shortestPath((a)-[:LINK*]-(b))
RETURN [n IN nodes(p) | n.id] AS path
```

</details>

<img src="https://capsule-render.vercel.app/api?type=rect&color=0:020617,50:00d4ff,100:020617&height=3" width="100%" alt="divider" />

## Technology Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Graph Database** | **Relate by Neo4j** (`relate-db==1.5.0`) | Embedded single-file persistent graph (`data/blasttrace.rl`), Cypher queries, and connected lifecycle evidence |
| **Vector Store** | **ChromaDB** | Code chunk, commit diff, and resolution feedback semantic retrieval |
| **AI Reasoning** | **Groq** (`openai/gpt-oss-120b` default) / Optional **Ollama** | Diff summarization, test blueprint generation, PR verification, and scoped RCA synthesis |
| **Backend API** | **Python 3.13+**, **FastAPI**, **Uvicorn** | Live webhook ingestion, dual-engine orchestration, and graph/triage REST APIs |
| **Frontend UI** | **HTML5**, **CSS3**, **JavaScript**, **Cytoscape.js** | Interactive command center, live graph explorer, and execution trace stream |
| **Integrations** | **Jira**, **GitHub**, **Datadog**, **AppDynamics** | End-to-end SDLC and production observability telemetry ingestion |

<img src="https://capsule-render.vercel.app/api?type=rect&color=0:020617,50:00d4ff,100:020617&height=3" width="100%" alt="divider" />

## Getting Started

These commands use **Windows PowerShell**. Run them from the BlastTrace project root with **Python 3.13.5**, **Git**, and internet access. A Groq API key is required for the default AI provider.

### 1. Clone BlastTrace & the E-Bikes Repository

Clone this BlastTrace repository, enter its directory, and clone the E-Bikes test workspace alongside it:

```powershell
git clone [https://github.com/kumarisneha4121-ops/ebikes-lwc.git](https://github.com/kumarisneha4121-ops/ebikes-lwc.git) ..\ebikes-lwc
```

The indexed workspace is the [Salesforce E-Bikes repository used by BlastTrace](https://github.com/kumarisneha4121-ops/ebikes-lwc) containing Lightning Web Components and Apex code. No Salesforce org is required to test local indexing and incident investigations.

### 2. Install Dependencies

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

> [!WARNING]
> Relate is installed via `requirements.txt` as **`relate-db==1.5.0`** (imported in Python via `import relate`). Do **not** install the unrelated PyPI package named `relate`.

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

Replace `BLASTTRACE_REPO_PATH` with the absolute path to your local `ebikes-lwc` checkout and supply your own [Groq Console](https://console.groq.com/keys) key. Jira credentials are optional for local incident replay and only required to publish blueprints directly onto live Jira issues.

`.blasttrace_rules.md` is read from your local E-Bikes checkout (or fetched from GitHub if absent locally). For fully local inference via **Ollama**, set `LLM_PROVIDER=ollama` and configure `OLLAMA_MODEL`.

### 4. Index the Codebase *(First-Time Setup)*

Run this before starting the backend server:

```powershell
$env:BLASTTRACE_REPO_PATH = (Resolve-Path ..\ebikes-lwc).Path
python codebase_indexer.py
```

This populates the persistent **Relate** file/service graph (`data/blasttrace.rl`), writes code embeddings to **ChromaDB**, and records an incremental hash ledger in `data/index_cache/`.

### 5. Start the Backend — Terminal 1

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

### 6. Ingest GitHub Changes & Deployments — Terminal 2

Open a second terminal at the project root and activate the virtual environment:

```powershell
.\venv\Scripts\Activate.ps1
python mozilla_ingestor.py
```

This fetches PR metadata from the E-Bikes repository (with built-in fallback metadata if GitHub rate limits are reached), forwards commit diffs to `/webhook/github`, and runs PR verification. Watch for `Pipeline active for PR-...`.

**Link the PR to a Deployment:** GitHub ingestion creates `Jira ➔ Commit ➔ PR` edges; RCA also requires `Deployment ➔ Service` delivery proof. Connect your CI/CD webhook to `/webhook/deployment` in live setups, or record a local release for the ingested PR:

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

From the BlastTrace project root:

```powershell
python -m http.server 5500 --bind 127.0.0.1
```

Open the command center dashboard at: **`http://127.0.0.1:5500/index.html?api=http://127.0.0.1:8000`**

<img src="https://capsule-render.vercel.app/api?type=rect&color=0:020617,50:00d4ff,100:020617&height=3" width="100%" alt="divider" />

## Try BlastTrace

### Software Factory — Live Jira

1. Point an Atlassian Jira `issue_created` webhook to `/webhook/jira` (using a controlled gateway/tunnel while keeping local management endpoints private).
2. Create and assign a requirement in Jira.
3. Open **Software Factory** to inspect matched source files, predicted blast radius, generated test blueprint, and the interactive Relate subgraph.
4. Check the original Jira issue for the automatically posted blueprint comment *(when Jira credentials are configured)*.

### Incident Investigation — Datadog & APM

Send live Datadog alerts to `/webhook/alert` and correlated APM traces to `/webhook/appdynamics`. For local testing without an active monitoring subscription, **Investigate** provides three alert-replay triggers that execute the full live Relate traversal and RCA pipeline dynamically:

| Replay Trigger | Simulated Telemetry Input |
| :--- | :--- |
| **Product Explorer** | APM slowdown trace: `4,200 ms` vs. `150 ms` baseline |
| **Investigate Incident 1** | Product Explorer slowdown: `5,200 ms` vs. `300 ms` baseline |
| **Investigate Incident 2** | Category-filter failure trace: `5,000 ms` vs. `200 ms` baseline |

Open **Analytics** to inspect ranked hypotheses, supporting graph paths, and diffs. Validate or reject a candidate, then re-run a matching investigation to observe how persisted Relate feedback shapes subsequent rankings.

---

## E-Bikes Test Scenarios

The E-Bikes workspace includes two realistic defects paired with a standalone latency fixture so BlastTrace investigates genuine code evidence rather than hardcoded outcomes:

| Scenario / Ticket | Modified File | Introduced Defect | Expected Runtime Symptom |
| :--- | :--- | :--- | :--- |
| **SFDC-2101** — Category Filters | `force-app/main/default/classes/ProductController.cls` | Adds `Category__c = '__NO_MATCH__'` filter when `filters.categories == null` | Valid products disappear from Product Explorer search results |
| **SFDC-2102** — Product Selection | `force-app/main/default/lwc/productTileList/productTileList.js` | Changes emitted product identifier from `event.detail` to `event.detail?.id` | Product selection publishes missing or malformed IDs |
| **Latency Fixture** (`simulate_day_shift.py`) | `connectedCallback()` fixture | Introduces `setTimeout(() => this.loadProducts(), 4200)` | 4.2-second Product Explorer load spike |

<img src="https://capsule-render.vercel.app/api?type=rect&color=0:020617,50:00d4ff,100:020617&height=3" width="100%" alt="divider" />

## Integration Endpoints

| Method | Route | Purpose |
| :---: | :--- | :--- |
| `POST` | `/webhook/jira` | Ingest live Atlassian Jira requirement & trigger Software Factory |
| `POST` | `/webhook/github` | Ingest PR, commit, ticket linkage, and code diff evidence |
| `POST` | `/webhook/github/verify` | Verify PR diff against the generated test blueprint |
| `POST` | `/webhook/deployment` | Record release status, environment, PR, and target service |
| `POST` | `/webhook/alert` | Ingest Datadog alert and initiate graph-gated RCA pipeline |
| `POST` | `/webhook/appdynamics` | Ingest correlated APM execution trace |
| `GET` | `/api/graph` | Read stored Relate nodes and edges |
| `GET` | `/api/graph/events` | Stream live graph execution trace events |
| `GET` | `/api/software-factory` | Read Jira blueprints and predicted impact records |
| `GET` | `/api/incidents` | List recorded production incidents |
| `GET` | `/triage/{alert_id}` | Retrieve RCA evidence paths and ranked hypotheses |
| `POST` | `/triage/{alert_id}/feedback` | Persist engineer validation (`validated_cause` / `rejected_cause`) |

---

## Persistent Data & Independent Relate Inspection

| Path | Contents |
| :--- | :--- |
| `data/blasttrace.rl` | Persistent single-file **Relate** knowledge graph |
| `chroma_db/` | Persisted code, commit, and feedback vector store |
| `data/index_cache/` | Incremental hash-based codebase indexing ledger |
| `triage_store.json` | Saved RCA investigations and validation records |

Keep these local stores between restarts—there is no need to re-ingest data on subsequent runs. To inspect the single-file Relate store independently, stop the backend first and run:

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
| `index.html`, `graph_visualizer.js`, `graph_trace.py` | Interactive command center dashboard, Cytoscape graph UI, and execution trace |
| `demo_incidents.py` | Optional monitoring telemetry replay inputs |

<details>
<summary><strong>Run Optional Regression Checks (Relate Persistence & Graph Gatekeeping)</strong></summary>

```powershell
python test_rca_reasoning.py
python test_rca_relate.py
```

</details>

<br/>

<div align="center">

**BlastTrace — Trace Every Incident in Context.**

Powered by [Relate by Neo4j](https://relatedb.ai/) • [ChromaDB](https://www.trychroma.com/) • [Groq](https://groq.com/)

<!-- Animated Futuristic Footer Wave -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:22d3ee,35:0369a1,75:0f172a,100:020617&height=120&section=footer" width="100%" alt="BlastTrace Footer" />

</div>