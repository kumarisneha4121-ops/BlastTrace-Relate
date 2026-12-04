import chromadb
import os

class ChromaManager:
    def __init__(self):
        self.db_path = os.path.join(os.path.dirname(__file__), "chroma_db")
        self.client = chromadb.PersistentClient(path=self.db_path)
        self.collection = self.client.get_or_create_collection(name="blasttrace_context")

    def add_context(self, document_id: str, text_content: str, metadata: dict):
        self.collection.add(
            documents=[text_content],
            metadatas=[metadata],
            ids=[document_id]
        )

    def query_semantic_similarity(self, query_text: str, n_results: int = 3,candidate_commit_ids :list[str] | None =None , source_type:str |None=None):
        if not query_text.strip():
            raise ValueError("query_text cannot be empty")
        query_arguments={"query_texts":[query_text] , "n_results":n_results , "include":["documents" ,"metadatas","distances"]}
        if candidate_commit_ids:
            chroma_ids=[f"commit_{commit_id}"
                        for commit_id in candidate_commit_ids
                        ]
            query_arguments["ids"]=chroma_ids
            query_arguments["n_results"]=min(n_results,len(chroma_ids))

        if source_type:
            query_arguments["where"]={"source_type":source_type }



        return self.collection.query(
           **query_arguments
        )
    
    def upsert_code_chunk(self, chunk_id: str, text: str, metadata: dict):
        """Store one code file chunk in ChromaDB. If the same chunk already exists, update it."""
        required_fields = ["repo_name","service","file_path" ,"file_hash", "chunk_index", "is_active"]
        for field in required_fields:
            if field not in metadata:
                raise ValueError(f"Missing required metadata {field}")
        
        metadata["source_type"] = "code_file"
        metadata["repo_name"] = str(metadata["repo_name"])
        metadata["file_path"] = str(metadata["file_path"])
        metadata["service"] = str(metadata["service"])
        metadata["file_hash"] = str(metadata["file_hash"])
        metadata["chunk_index"] = int(metadata["chunk_index"])
        metadata["is_active"] = bool(metadata["is_active"])

        return self.collection.upsert(ids=[chunk_id], documents=[text], metadatas=[metadata])
    
    def replace_code_chunks_for_file(self, repo_name: str, file_path: str):
        """Delete old ChromaDB chunks for one file before adding fresh chunks."""
        try:
            self.collection.delete(
                where={"$and": [
                    {"repo_name": repo_name},
                    {"file_path": file_path},
                    {"source_type": "code_file"}
                ]}
            )
        except Exception as e:
            print(f"  [ChromaDB] Cleanup skipped/failed for {file_path}: {e}")

chroma_manager = ChromaManager()