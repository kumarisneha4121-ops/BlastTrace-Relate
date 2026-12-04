# BlastTrace — Relate migration

Based on the original `BlastTrace-main.zip` (commit `30e83b52c356daf19d652af09c4c258b0c2c9249`). No Switch, PayPal, new modules or frontend redesign were added.

## Run on Windows (PowerShell)

Use the same Python environment as your working original BlastTrace. Stop the original server first. Extract this ZIP to a separate folder and open a terminal there.

```powershell
python -m pip install relate-db==1.5.0
python test_graph.py
python -m uvicorn main:app --reload --port 8000
```

If using a fresh environment, install the original dependencies (NetworkX replaced by Relate): `python -m pip install -r requirements.txt`. Keep your existing `.env`, Ollama model (`llama3:8b`), Jira/GitHub setup, and codebase indexing configuration. Open the existing `index.html` exactly as before. Do not run two server workers against the same embedded graph file. Stop the server before running `codebase_indexer.py` or `visualize_graph.py` (the single-file database permits only one writer). The optional standalone visualizer still requires matplotlib (`python -m pip install matplotlib` if not already installed); its layout is now circular rather than NetworkX spring layout. The web UI is unchanged.

The database is automatically created at `data/blasttrace.rl` relative to the source directory. It is not a Neo4j server. No separate server or Docker installation is required. The graph uses `:Entity` nodes and `:LINK` directed relationships with the original `node_type` and `link_type` properties; this retains the original one-edge-per-ordered-pair semantics. Reachability, shortest paths, neighbors, successors and property updates are performed by Relate via parameterized Cypher. The client serializes SDK calls on the same thread. The app closes its connection on shutdown.

## Existing data

The source ZIP did not contain `data/graph.gexf`, ChromaDB data, `.env`, or an indexing cache. No live database or credentials are supplied. This version starts with an empty graph. Back up the original directory and retain the old GEXF file; it is not automatically imported or deleted. To reconstruct the graph, rerun the existing codebase indexer and replay the original Jira, GitHub, deployment and alert events in order. If reusing an existing index cache, move it aside first so unchanged files are indexed into Relate. The original `triage_store.json` is included unchanged; it contains prior RCA records, not a graph. For a clean demo, move that file aside before starting. Do not use `/system/reset` unless you intend to clear the graph, ChromaDB and triage data. If you copy an old ChromaDB, avoid duplicate commit records when replaying old webhooks; using fresh test data is simplest.

## Changed files

- `relate_client.py` (new): persistent connection, parameterized queries and thread-safe lifecycle.
- `graph_manager.py`: replaces NetworkX/GEXF with Relate, preserves ID generation, node/edge creation, graph reads, context, feedback, reset and traversal. The original undirected candidate-selection policy is preserved (no new time/depth filters).
- `main.py`: all direct NetworkX reads/writes migrated to the new manager; existing routes, frontend response keys and webhook processing retained.
- `codebase_indexer.py`: closes the Relate handle after indexing.
- `visualize_graph.py`: reads graph nodes/edges from Relate rather than GEXF; no NetworkX plotting dependency.
- `requirements.txt`: replace NetworkX with `relate-db==1.5.0`; normalize UTF-16 to UTF-8. Other dependency pins unchanged.
- `test_graph.py`: original traversal fixture plus isolated tests for persistence, metadata, feedback, edge deduplication, disconnected nodes, stub hydration and predicted impact refresh; never deletes the live graph.

Graph-specific bug fixes: use actual path rather than `[]` for the graph score (original 60/25/15 ranking weights and path-weight formula unchanged); pass the current graph paths for recorded candidates to the existing relationship feedback mechanism; hydrate stub metadata when real records arrive; retain service name for service stubs; surface graph errors instead of swallowing them in migrated code. Feedback paths are resolved against the current graph, not historical snapshots. These fixes can change scores relative to the original. No changes to AI prompts, vector storage, PR verification, UI, route paths or existing external integration settings.

## Verification status

All Python files syntax-compiled in the packaging environment. The Relate SDK was not available there and installation returned no matching distribution, so the native database tests and full application were **not executed**. The Python API and Cypher are based on the official Relate 1.5.0 documentation (https://relatedb.ai/docs/reference/api/python/ and https://relatedb.ai/docs/reference/cypher/patterns/). Run `python test_graph.py` locally before running the app. Expected last line: `ALL GRAPH TESTS PASSED`. Then test the existing Software Factory, deployment, RCA and feedback flows. The provided source contains prior demo data; its old scores do not reflect the new score fix.
