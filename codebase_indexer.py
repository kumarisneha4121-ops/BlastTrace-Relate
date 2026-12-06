import os
from pathlib import Path
import hashlib
import re
from chroma_manager import chroma_manager
from graph_manager import GraphManager

USEFUL_EXTENSIONS = {".py", ".js", ".cls", ".trigger", ".html", ".xml", ".yml", ".md", ".json"}
IGNORED_DIRS = {".git", "node_modules", "dist", "build", "venv", ".venv", "__pycache__"}
INDEX_CACHE_FILE  = ".index_cache.json"

def should_ignore_path(path: Path) -> bool:
    """
    Return True if this file path belongs to a noisy folder.
    Example: node_modules, .git, dist, build, venv.
    """
    return any(part in IGNORED_DIRS for part in path.parts)

def is_useful_file(path: Path) -> bool:
    """
    Return True only for source/config/doc files we want to index.
    """
    return path.suffix.lower() in USEFUL_EXTENSIONS

def scan_repo_file(repo_path:str) -> list[str]:
    """
    Walk through the repository and return useful relative file paths.
    """
    repo = Path(repo_path).resolve()
    if not repo.exists():
        raise FileNotFoundError(f"Repository path does not exist: {repo_path}")
    useful_files=[]
    
    for path in repo.rglob("*"):
        if path.is_dir():
            continue
        if should_ignore_path(path):
            continue
        if is_useful_file(path):
            relative_path = path.relative_to(repo)
            useful_files.append(str(relative_path).replace("\\", "/"))
    return useful_files

def calculate_hash(content:str) -> str:
    return hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()
 
def logical_chunk_file(content: str, suffix: str) -> list[str]:
    """
    Slices file context along logical code boundaries (methods, functions, classes).
    """
    if suffix == '.py':
        pattern = r'(?=\bdef \w+|\bclass \w+)'
    elif suffix in {'.js', '.cls', '.trigger'}:
        pattern = r'(?=\bfunction \w+|\bclass \w+|\bpublic \w+|\bprivate \w+|\bglobal \w+)'
    else:
        pattern = r'\n{2,}'

    raw_chunks = re.split(pattern, content)
    chunks = []
    current_window = ""

    for chunk in raw_chunks:
        chunk = chunk.strip()
        if not chunk:
            continue

        if len(current_window) + len(chunk) < 1200:
            current_window = f"{current_window}\n\n{chunk}".strip()
        else:
            if current_window:
                chunks.append(current_window)
            
            if len(chunk) > 2000:
                lines = chunk.splitlines()
                for i in range(0, len(lines), 35):
                    sub_block = "\n".join(lines[i:i+35]).strip()
                    if sub_block:
                        chunks.append(sub_block)
                current_window = ""
            else:
                current_window = chunk

    if current_window:
        chunks.append(current_window)

    return [c for c in chunks if len(c) > 30]

def get_index_cache_path(repo_name: str) -> Path:
    cache_dir = Path("data/index_cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    safe_repo_name = repo_name.replace("/", "_").replace("\\", "_")
    return cache_dir / f"{safe_repo_name}.index_cache.json"

def load_index_cache(repo_name: str) -> dict:
    cache_path = get_index_cache_path(repo_name)
    if not cache_path.exists():
        return {}
    import json
    return json.loads(cache_path.read_text(encoding="utf-8"))

def save_index_cache(repo_name: str, cache: dict) -> None:
    cache_path = get_index_cache_path(repo_name)
    import json
    cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")

def index_repository(repo_path: str, repo_name: str, graph_manager=None) -> None:
    """
    Orchestration Engine: Loads the ledger, checks hashes, chunks modified files, and updates the cache.
    """
    repo = Path(repo_path).resolve()
    print(f"[*] Loading cache ledger for '{repo_name}'...")
    old_cache = load_index_cache(repo_name)
    new_cache = {}
    
    print(f"[*] Scanning repository paths at: {repo}")
    files_to_process = scan_repo_file(str(repo))
    print(f"[+] Found {len(files_to_process)} useful files to evaluate.")
    
    stats = {"unchanged": 0, "updated": 0, "errors": 0}
    owns_graph = graph_manager is None
    graph_manager = graph_manager or GraphManager(repo_name)
    graph_manager.trace.emit("index_started", total_files=len(files_to_process), repo=repo_name)
    
    for file_number, rel_path_str in enumerate(files_to_process, 1):
        full_path = repo / rel_path_str
        
        try:

            content = full_path.read_text(encoding="utf-8", errors="ignore")
            current_hash = calculate_hash(content)
            
            existing_entry = old_cache.get(rel_path_str)
            service_name = "salesforce-backend" if "classes" in rel_path_str else "salesforce-lwc"
            file_node_id = graph_manager.make_node_id("file", rel_path_str)
            # A reset may remove the graph but leave the index cache. Re-index missing nodes.
            if existing_entry and existing_entry.get("hash") == current_hash and graph_manager.has_node(file_node_id):
                graph_manager.add_file_node(rel_path_str, file_hash=current_hash, chunk_count=len(existing_entry.get("chunks", [])))
                service_node_id = graph_manager.add_service_node(service_name)
                graph_manager.link_nodes(file_node_id, service_node_id, "belongs_to_service")
                new_cache[rel_path_str] = existing_entry
                stats["unchanged"] += 1
            else:
                suffix = full_path.suffix.lower()
                chunks = logical_chunk_file(content, suffix)
                
                chroma_manager.replace_code_chunks_for_file(repo_name, rel_path_str)
                


                for idx, chunk_text in enumerate(chunks):
                    chunk_id = f"{repo_name}_{current_hash[:8]}_{idx}"
                    chroma_manager.upsert_code_chunk(
                        chunk_id=chunk_id,
                        text=chunk_text,
                        metadata={
                            "repo_name": repo_name,
                            "source_type": "code_file",
                            "file_path": rel_path_str,
                            "service": service_name,
                            "file_hash": current_hash,
                            "chunk_index": idx,
                            "is_active": True
                        }
                    )
                
                # Only claim an indexed file after all Chroma upserts completed successfully.
                file_node_id = graph_manager.add_file_node(rel_path_str, file_hash=current_hash, chunk_count=len(chunks))
                service_node_id = graph_manager.add_service_node(service_name)
                graph_manager.link_nodes(file_node_id, service_node_id, "belongs_to_service")
                new_cache[rel_path_str] = {
                    "hash": current_hash,
                    "chunks": chunks
                }
                stats["updated"] += 1
                print(f"    -> [PROCESSED] {rel_path_str} ({len(chunks)} chunks)")
                
        except Exception as e:
            print(f"    -> [ERROR] Failed processing {rel_path_str}: {e}")
            stats["errors"] += 1
        graph_manager.trace.emit("index_progress", processed=file_number, total_files=len(files_to_process), file_path=rel_path_str, stats=dict(stats))

    save_index_cache(repo_name, new_cache)
    graph_manager.trace.emit("index_finished", total_files=len(files_to_process), stats=dict(stats))
    if owns_graph:
        graph_manager.close()
    
    print("\n--- Indexing Process Complete ---")
    print(f"Unchanged files:  {stats['unchanged']}")
    print(f"Processed/Updated:{stats['updated']}")
    print(f"Errors occurred:  {stats['errors']}")


if __name__ == "__main__":

    REPO_NAME = "ebikes-lwc"

    REPO_PATH = os.getenv("BLASTTRACE_REPO_PATH", r"C:\Users\Sneha\ebikes-lwc")

    index_repository(REPO_PATH, REPO_NAME)