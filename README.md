# BlastTrace — Context, Connected

**Predict the impact of software changes. Trace production failures back to their source. Learn from every investigation.**

Built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/).

BlastTrace is an AI-powered software reliability platform that connects Jira requirements, source files, GitHub commits, pull requests, deployments and monitoring alerts in a persistent Relate knowledge graph. It uses those relationships to explain predicted software impact and narrow down root cause candidates before asking an AI model to analyse them.

## Use case

Modern engineering teams work across issue trackers, source control, CI/CD pipelines and observability tools. When a production incident occurs, an alert tells the team what failed, but the evidence needed to identify the responsible code change is spread across these systems.

BlastTrace connects this information throughout the software lifecycle. It supports developers, QA teams and site reliability engineers in two complementary workflows:

- **Software Factory:** predict which services a requirement may affect and generate targeted test blueprints before development.
- **Incident investigation:** trace an alert back to relevant deployments, pull requests and commits, rank the strongest root cause hypotheses and capture engineer validation.

## How it uses Relate

| | Implementation |
|---|---|
| **Mode** | Embedded Python, persistent single-file database |
| **Package** | `relate-db==1.5.0` (`import relate`) |
| **Store** | `data/blasttrace.rl`, relative to the project directory |
| **Why this mode?** | The graph persists across restarts, stays close to the application and can be inspected without deploying or managing a separate Neo4j server. |
| **What the graph models** | Jira tickets, ownership metadata, source files, commits, PRs, deployments, services, environments, alerts and validation evidence. |

Relate is not used merely to render a graph. Its stored relationships determine which software changes have supporting deployment evidence for an incident, and preserve the provenance of impact predictions and engineer feedback.

### 1. Build connected knowledge

The codebase indexer scans and chunks source files. ChromaDB stores searchable code chunks and embeddings; Relate stores file entities and `belongs_to_service` relationships. As Jira, GitHub and deployment inputs arrive, BlastTrace adds or updates connected records using parameterized Cypher queries.

### 2. Predict blast radius — Software Factory

When a Jira requirement arrives, semantic retrieval finds relevant code chunks. BlastTrace records the matched files in Relate and connects the requirement to potentially affected services. The Software Factory graph shows the evidence behind each prediction, while the Groq-powered model uses the retrieved code and available project rules to generate a test blueprint.

```mermaid
flowchart LR
    J[Jira requirement] -->|matched_code| F[Relevant source files]
    F -->|belongs_to_service| S[Services]
    J -.->|predicted_impact| S
    J -->|implemented_by| C[Commit]
    C -->|included_in| P[Pull request]
    D[Deployment] -->|contains_pr| P
    D -->|updates| S
    A[Monitoring alert] -->|fired_on| S
```

The `predicted_impact` relationship is a prediction, not proof of a deployed change. The graph makes this distinction visible.

### 3. Investigate production failures — RCA

An incoming alert is connected to its affected service. BlastTrace reads the stored graph from Relate using Cypher, then performs typed, directional traversal in Python. The investigation follows the recorded delivery chain backwards: alert, service, deployment, pull request and commit. Linked Jira context and changed-file evidence help explain the resulting hypothesis.

The candidate selection logic:

1. Follows actual service and dependency relationships, rather than treating every connected commit as a valid suspect.
2. Excludes candidates with no supported deployment path, unsuccessful deployments, known deployments after the alert and incompatible recorded environments. Incomplete timing or status information is reported as uncertainty.
3. Retrieves semantic context for eligible commits only, using ChromaDB, and considers matching code symbols and historical feedback.
4. Shortlists up to three candidates for Groq-based analysis of the actual available diffs and incident observations.
5. Returns ranked hypotheses and captured evidence paths, or an inconclusive result when the required evidence is missing.

The final ranking uses three signals:

| Signal | Weight |
|---|---:|
| Semantic relevance (AI-assessed evidence strength, with vector-only fallback) | 60% |
| Graph path score | 25% |
| Historical feedback score | 15% |

These scores rank hypotheses; they are not calibrated probabilities that a commit caused a failure. A human engineer makes the final validation decision.

### 4. Learn from engineer feedback

Engineers can validate or reject shortlisted candidates in Analytics. Relate persists `validated_cause` and `rejected_cause` evidence relationships from the incident to the corresponding commits. Later investigations with matching incident context can use that evidence to adjust their feedback scores.

This makes the graph an evolving source of connected knowledge, rather than a disposable representation of one incident.

### Graph schema and inspection

The physical graph uses the `Entity` node label with a `node_type` property and repository-scoped IDs. `LINK` and `EVIDENCE` relationships use a `link_type` property to distinguish their meaning. Evidence such as semantic matches and engineer decisions is kept separate from delivery links, so it cannot accidentally create a shortcut during deployment-based RCA.

| Relationship | Meaning |
|---|---|
| `belongs_to_service` | Indexed file mapped to a service |
| `matched_code` | Requirement matched a source file through semantic retrieval |
| `predicted_impact` | Service potentially affected by a requirement |
| `implemented_by`, `included_in`, `contains_pr`, `updates` | Recorded delivery lineage |
| `depends_on`, `runs_in`, `fired_on` | Runtime and operational context |
| `changed_file` | Recorded changed-file evidence where available |
| `validated_cause`, `rejected_cause` | Engineer-validated investigation evidence |

The standalone **Knowledge Graph** view shows stored records and a session execution trace. The **Software Factory** page presents a focused, ticket-specific graph beside the generated output. Investigate and Analytics retain their full-width incident and RCA layouts.

## Architecture

```mermaid
flowchart TD
    A[Jira / GitHub / CI-CD events] --> API[FastAPI]
    B[Datadog / AppDynamics alerts] --> API
    C[Local source repository] --> IDX[Codebase indexer]
    IDX --> R[(Relate: persistent lifecycle graph)]
    IDX --> V[(ChromaDB: semantic context)]
    API <--> R
    API <--> V
    R --> F[Deployment-path eligibility / evidence]
    F --> Q[Context retrieval and shortlist]
    V --> Q
    Q --> L[Groq: code analysis and RCA reasoning]
    V --> T[Groq: test blueprint generation]
    T --> UI[BlastTrace dashboard]
    L --> UI
    UI --> H[Engineer validation]
    H --> R
    R --> UI
```

## Technology stack

| Component | Technology |
|---|---|
| Graph database | Relate by Neo4j, embedded Python SDK, Cypher |
| Vector retrieval | ChromaDB |
| AI reasoning and generation | Groq API, `openai/gpt-oss-120b` (configurable); optional Ollama `llama3:8b` |
| Backend | Python, FastAPI, Uvicorn |
| Frontend | HTML, CSS, JavaScript, Cytoscape.js |
| Integrations | Jira, GitHub, CI/CD event ingestion, Datadog, AppDynamics |

Groq is used for commit-diff summaries, predictive test blueprints, PR verification and RCA reasoning. ChromaDB provides semantic retrieval; Relate provides durable graph context. No separate Neo4j Desktop or server is required.

## Setup and run

### Prerequisites

- Python 3.13 (the development environment uses 3.13.5) and Git.
- A Groq API key, or a running local Ollama installation and the configured model.
- A local checkout of the source repository to index. The demo uses `ebikes-lwc`; the current file-to-service mapping is tailored to that repository structure.
- Internet access for Groq, the frontend graph library CDN and the initial embedding-model download if it is not cached.

Clone this BlastTrace repository and open a terminal in the directory containing `main.py`. Create a virtual environment if desired, activate it, then run:

```bash
python -m pip install -r requirements.txt
python -c "import relate; print(relate.__version__)"
```

The correct package is **`relate-db`**, not the unrelated `relate` package on PyPI.

### Configure the environment

Create a `.env` file in the same directory as `main.py` (or use `.env.groq.example` as a reference):

```env
LLM_PROVIDER=groq
GROQ_API_KEY=your_own_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
BLASTTRACE_REPO_NAME=ebikes-lwc
BLASTTRACE_REPO_PATH=C:/path/to/ebikes-lwc
```

The existing integration references the [ebikes-lwc demo repository](https://github.com/kumarisneha4121-ops/ebikes-lwc). If that repository is available to you, clone it locally and use its checkout path. Otherwise, obtain a permitted copy of the demo source before indexing. Replace the repository path with your actual local checkout. Use your own API key from [Groq Console](https://console.groq.com/keys). If model access differs, configure an available compatible model.

For a local alternative, change the provider settings to:

```env
LLM_PROVIDER=ollama
OLLAMA_MODEL=llama3:8b
OLLAMA_HOST=http://localhost:11434
```

For optional live Jira comment delivery, configure `JIRA_DOMAIN`, `JIRA_EMAIL` and `JIRA_API_TOKEN`. These credentials are not needed for the local replay workflow. A `.blasttrace_rules.md` file in the indexed repository can provide project-specific guidelines to AI analysis.

### Launch BlastTrace

Terminal 1 — backend:

```bash
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — frontend, from the same project folder:

```bash
python -m http.server 5500 --bind 127.0.0.1
```

Open [BlastTrace](http://127.0.0.1:5500/index.html?api=http://127.0.0.1:8000). The API documentation is available at [localhost:8000/docs](http://127.0.0.1:8000/docs).

Run one backend process against the persistent Relate file. Do not run a separate indexer against the same open store.

## Reproduce the demo

A paid Datadog or AppDynamics subscription is not required. Use a clean local checkout of BlastTrace and a permitted source repository. The following steps use the original Product Explorer fixture, not a fabricated RCA response.

1. **Index the repository.** Open **Knowledge Graph** and select **Index repository**. Wait for indexing to finish. Inspect file and service nodes and their relationships.
2. **Create a requirement.** Send a Jira webhook or run the following PowerShell command from a separate terminal. Leave Jira credentials unset to avoid posting comments to real tickets during a local demonstration.

   ```powershell
   $ticket = @{
       ticket_id = 'SFDC-99'
       title = 'Improve Product Explorer loading'
       description = 'Load and filter product listings without unnecessary delay'
   } | ConvertTo-Json
   Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/webhook/jira' -ContentType 'application/json' -Body $ticket
   ```

   Open **Software Factory**, select the ticket and inspect the generated blueprint, matched files and predicted service connections.
3. **Record a code change and deployment.** On a clean demo store, run:

   ```bash
   python simulate_day_shift.py
   ```

   This sends the supplied GitHub-style diff and deployment inputs through the actual ingestion pipeline, building the relevant lifecycle graph and commit context. Wait for the backend to finish. Do not duplicate these events unnecessarily in an already populated database.
4. **Investigate.** Open **Investigate** and click **Product Explorer**. The button replays an APM-style latency alert (4,200 ms versus a 150 ms baseline), generating a fresh incident ID. The graph selection, semantic retrieval and RCA analysis run dynamically. The original fixture contains a code change introducing a 4.2-second delay.
5. **Inspect the result.** Open **Analytics** for the selected incident to see the ranked hypotheses and code evidence. Use the standalone Knowledge Graph and its execution trace to inspect the recorded delivery connections and candidate-selection events.
6. **Validate.** Once the evidence supports a finding, submit engineer validation. Repeat a matching investigation to inspect the resulting feedback-score contribution. Restart the backend to verify that graph records persist.

The other two incident buttons replay the supplied slowdown and category-filter inputs. They require relevant historical commit and deployment data to produce meaningful competing candidates; the single day-shift fixture is not a complete dataset for all three scenarios.

## Where the data lives

| Path | Contents |
|---|---|
| `data/blasttrace.rl` | Persistent Relate graph: lifecycle entities, relationships and validation evidence |
| `chroma_db/` | Persisted code and commit vector context |
| `triage_store.json` | Saved RCA results, evidence paths and engineer feedback |
| `data/index_cache/` | Repository indexing ledger |

On a fresh setup, the database is populated by indexing and ingesting events. The graph is not an in-memory-only visualization. The execution trace is session-local; the database and saved RCA records persist.

To inspect the actual Relate file independently, stop the backend first and run this from the project directory:

```python
import relate

with relate.connect('data/blasttrace.rl', read_only=True) as db:
    print(db.execute('MATCH (n:Entity) RETURN count(n) AS nodes').fetchall())
    print(db.execute('MATCH (a:Entity)-[r]->(b:Entity) '
                     'RETURN r.link_type AS relationship, count(r) AS total').fetchall())
```

A sanitized populated store can be shared for inspection, or demonstrated in the submission video. Runtime data directories are ignored by default. Never publish private source code, monitoring payloads, credentials or personal information just to provide a sample database.

## Verification

Run the isolated regression checks:

```bash
python test_rca_reasoning.py
python test_rca_relate.py
python test_graph.py
python test_graph_visualization.py
python test_demo_incidents.py
python test_llm_client.py
```

Optional live provider check:

```bash
python test_llm_client.py --live
```

The tests cover exclusion of unsupported delivery paths, recorded relationship evidence, incident-specific feedback scoring, native Relate persistence and the replay and LLM adapter interfaces. Native database tests use temporary stores. Mocked LLM tests do not require an API key.

## Key implementation files

| File | Responsibility |
|---|---|
| `relate_client.py` | Embedded Relate connection and query execution |
| `graph_manager.py` | Persistent graph writes, reads and evidence capture |
| `rca_reasoning.py` | Typed deployment-path filtering and feedback scoring |
| `codebase_indexer.py`, `chroma_manager.py` | Code indexing and semantic retrieval |
| `diff_analyzer.py`, `llm_client.py` | Diff summaries, AI analysis, ranking and test generation |
| `main.py` | Webhooks, workflow orchestration and frontend APIs |
| `index.html`, `graph_visualizer.js`, `graph_trace.py` | Dashboard, graph rendering and execution trace |
| `demo_incidents.py` | Reusable monitoring inputs, not pre-generated RCA answers |

## Demo provenance, limitations and disclosures

- The project builds on an earlier BlastTrace implementation that used NetworkX and ChromaDB. The Relate hackathon extension migrates the graph to an embedded persistent database, records code-match evidence, introduces typed deployment-path candidate selection, persists incident-specific feedback and adds graph visualization and replay tooling. Earlier code is reused and disclosed; only new contest-period work is presented for judging. Eligibility of the extension remains subject to the official rules and organizer confirmation.
- Monitoring integrations accept live inputs, while the demo buttons replay existing AppDynamics-style fixtures. GitHub and deployment fixtures avoid repeated external API calls. The explanatory graph animation uses reconstructed and illustrative records to demonstrate candidate selection; it is not a recording of the live database. Live dashboard investigations are separate from that animation.
- Significant AI assistance was used for implementation, debugging, tests, documentation and demo animation/narration preparation, including ChatGPT. The application uses Groq or optionally Ollama for inference.
- The source-file-to-service mapping is currently repository-specific. Missing release metadata can limit candidate selection; ranked results require engineer review. The project does not claim measured production RCA accuracy or an independently validated speed improvement.
- Run as a local prototype. Webhooks and management endpoints are not a production authentication boundary. In particular, do not publicly expose the reset endpoint. Groq sends relevant prompt context to an external inference service; use only authorized data.

## Resources

- [Relate by Neo4j — official documentation](https://relatedb.ai/)
- [Relate Python client](https://relatedb.ai/docs/guides/embed/python/)
- [Relate source repository](https://github.com/relatedb/relate)
- [Relate hackathon and submission requirements](https://relate.devpost.com/)
- [Official hackathon rules](https://relate.devpost.com/rules)

**BlastTrace — trace every incident in context.**
