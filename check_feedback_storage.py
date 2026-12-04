from chroma_manager import ChromaManager


chroma_manager = ChromaManager()

result = chroma_manager.collection.get(
    ids=["feedback_alert-101"],
    include=["documents", "metadatas"],
)

print(result)