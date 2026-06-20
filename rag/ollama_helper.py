import requests

OLLAMA_URL = "http://localhost:11434/api/generate"

def generate_answer_with_ollama(query: str, context: str, model: str = "mistral"):
    prompt = f"""You are a smart assistant. Use the following context to answer:
Context:
{context}

Question:
{query}

Answer in English:
"""

    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })

    if response.status_code == 200:
        return response.json()["response"].strip()
    else:
        return "Erreur lors de l'appel à Ollama."
