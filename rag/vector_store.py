import os
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

chroma_client = chromadb.Client(Settings(
    persist_directory="data",
    anonymized_telemetry=False
))

collection = chroma_client.get_or_create_collection(name="pdf_documents")
embedder = SentenceTransformer("all-MiniLM-L6-v2")

def add_pdf_to_vector_store(doc_id: str, text: str, metadata: dict):
    embedding = embedder.encode([text])[0].tolist()
    collection.add(
        documents=[text],
        embeddings=[embedding],
        ids=[doc_id],
        metadatas=[metadata]
    )

def search_similar_documents(query: str, top_k: int = 3):
    embedding = embedder.encode([query])[0].tolist()
    results = collection.query(
        query_embeddings=[embedding],
        n_results=top_k
    )
    return results