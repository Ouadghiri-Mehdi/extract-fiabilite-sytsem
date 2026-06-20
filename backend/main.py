import os
import re
import pdfplumber
import pytesseract
from pdf2image import convert_from_bytes
import unicodedata
import logging
from typing import Dict, Set, List, Optional
import io
import requests
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.vectorstores import FAISS
from langchain.embeddings import HuggingFaceEmbeddings
from langchain.docstore.document import Document
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload, MediaIoBaseDownload

app = FastAPI(title="PDF Search Engine with Drive", version="4.1")

# Configuration CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
SERVICE_ACCOUNT_FILE = 'backend/credentials.json'
SCOPES = ['https://www.googleapis.com/auth/drive']
MAIN_FOLDER_ID = '1H2bLGDviZMzxuP9nWDF4BLfCTFtu3l15'  # Pour upload/search/extract
ASK_FOLDER_ID = '1rrM2gB_iiIgd-gsTvsVXEiqIrS1V4nrv'   # Spécifique à ask
EMBEDDING_MODEL = "sentence-transformers/all-mpnet-base-v2"

# Initialisation Google Drive
credentials = service_account.Credentials.from_service_account_file(
    SERVICE_ACCOUNT_FILE, scopes=SCOPES
)
drive_service = build('drive', 'v3', credentials=credentials)

# Stockage des données
class DriveDatabase:
    def __init__(self):
        self.pdf_index: Dict[str, Dict] = {}
        self.vector_db: Optional[FAISS] = None
        self.full_texts_dict: Dict[str, str] = {}

main_db = DriveDatabase()  # Pour upload/search/extract
ask_db = DriveDatabase()   # Spécifique à ask

# Modèles Pydantic
class QuestionRequest(BaseModel):
    question: str
    model: str = "mistral"

# ============ FONCTIONS UTILITAIRES ============

def normalize_text(text: str) -> str:
    text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode()
    return text.lower()

def extract_keywords(text: str) -> Set[str]:
    words = re.findall(r"\b\w{3,}\b", text)
    return set(words)

async def extract_text_from_pdf(file_content: bytes, use_ocr: bool = True) -> str:
    full_text = ""
    try:
        with pdfplumber.open(io.BytesIO(file_content)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                full_text += page_text + "\n"
        
        if use_ocr:
            images = convert_from_bytes(file_content, dpi=200)
            for img in images:
                full_text += "\n[OCR] " + pytesseract.image_to_string(img, lang='fra+eng')
                
    except Exception as e:
        raise RuntimeError(f"Erreur d'extraction PDF: {str(e)}")
    return full_text.strip()

async def upload_to_drive(file: UploadFile, folder_id: str) -> str:
    file_metadata = {
        'name': file.filename,
        'parents': [folder_id]
    }
    file_content = await file.read()
    media = MediaIoBaseUpload(io.BytesIO(file_content), mimetype='application/pdf')
    uploaded_file = drive_service.files().create(
        body=file_metadata,
        media_body=media,
        fields='id'
    ).execute()
    return uploaded_file.get('id')

def download_from_drive(file_id: str) -> io.BytesIO:
    request = drive_service.files().get_media(fileId=file_id)
    file_stream = io.BytesIO()
    downloader = MediaIoBaseDownload(file_stream, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    file_stream.seek(0)
    return file_stream

def list_drive_pdfs(folder_id: str) -> List[dict]:
    results = drive_service.files().list(
        q=f"'{folder_id}' in parents and mimeType='application/pdf'",
        fields="files(id, name)"
    ).execute()
    return results.get("files", [])

def create_vector_db(texts: List[str], metadatas: List[dict]) -> FAISS:
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200
    )
    
    documents = []
    for i, text in enumerate(texts):
        for chunk in text_splitter.split_text(text):
            documents.append(Document(
                page_content=chunk,
                metadata={"source": metadatas[i]["source"]}
            ))
    
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    return FAISS.from_documents(documents, embeddings)

async def rebuild_index(db: DriveDatabase, folder_id: str, use_ocr: bool = True):
    pdf_files = list_drive_pdfs(folder_id)
    all_texts = []
    metadata = []
    db.full_texts_dict = {}
    
    for file in pdf_files:
        file_id = file["id"]
        filename = file["name"]
        try:
            file_stream = download_from_drive(file_id)
            full_text = await extract_text_from_pdf(file_stream.getvalue(), use_ocr)
            
            normalized_text = normalize_text(full_text)
            keywords = extract_keywords(normalized_text)

            db.pdf_index[filename] = {
                "file_id": file_id,
                "keywords": keywords,
                "full_text": normalized_text
            }
            
            all_texts.append(full_text)
            metadata.append({"source": filename})
            db.full_texts_dict[filename] = full_text
            
        except Exception as e:
            print(f"Erreur d'indexation pour {filename}: {e}")
    
    if all_texts:
        db.vector_db = create_vector_db(all_texts, metadata)

# ============ ENDPOINTS ============

@app.post("/upload/")
async def upload_pdf(file: UploadFile = File(...), use_ocr: bool = True):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Seuls les fichiers PDF sont acceptés")

    try:
        # Upload sur Google Drive (dossier principal)
        file_id = await upload_to_drive(file, MAIN_FOLDER_ID)

        # Extraction texte
        file.file.seek(0)
        file_content = await file.read()
        raw_text = await extract_text_from_pdf(file_content, use_ocr)
        normalized_text = normalize_text(raw_text)

        # Mise à jour des index
        main_db.pdf_index[file.filename] = {
            "file_id": file_id,
            "keywords": extract_keywords(normalized_text),
            "full_text": normalized_text
        }

        # Mise à jour de la base vectorielle
        if main_db.vector_db:
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200
            )
            chunks = text_splitter.split_text(raw_text)
            main_db.vector_db.add_texts(
                texts=chunks,
                metadatas=[{"source": file.filename} for _ in chunks]
            )
        else:
            main_db.full_texts_dict[file.filename] = raw_text
            main_db.vector_db = create_vector_db([raw_text], [{"source": file.filename}])

        return {
            "status": "success",
            "filename": file.filename,
            "file_id": file_id,
            "keywords_count": len(main_db.pdf_index[file.filename]["keywords"])
        }

    except Exception as e:
        raise HTTPException(500, f"Erreur lors du traitement: {str(e)}")

@app.get("/search/")
def search_pdfs(term: str, partial_match: bool = True, limit: int = 10):
    term = normalize_text(term)
    results = {}

    for filename, data in main_db.pdf_index.items():
        matches = []
        if partial_match:
            pattern = re.compile(rf"\b{term}\w*\b")
            matches = list(set(pattern.findall(data["full_text"])))
        else:
            matches = [term] if term in data["keywords"] else []

        if matches:
            sample_lines = [
                line for line in data["full_text"].split('\n')
                if any(m in line for m in matches)
            ][:limit]

            results[filename] = {
                "matches": matches,
                "sample_lines": sample_lines,
                "file_id": data["file_id"]
            }

    return {"results": results}

# Configuration
SIMILARITY_THRESHOLD = 0.72  # Seuil de similarité à ajuster
MAX_DOCS = 3                  # Nombre max de documents à considérer
TIMEOUT = 30                  # Timeout pour l'appel à Ollama

@app.post("/ask")
async def ask_question(request: QuestionRequest):
    try:
        # Vérification initiale
        if not ask_db.vector_db:
            raise HTTPException(503, "Service indisponible: base vectorielle non initialisée")
        
        # 1. Recherche sémantique avec score de similarité
        docs_with_scores = ask_db.vector_db.similarity_search_with_score(
            request.question, 
            k=MAX_DOCS
        )
        
        # Filtrage des documents trop éloignés
        filtered_docs = [doc for doc, score in docs_with_scores if score >= SIMILARITY_THRESHOLD]
        
        if not filtered_docs:
            logging.info(f"Question hors contexte: {request.question}")
            return {
                "answer": "Je ne trouve pas d'informations pertinentes dans mes documents pour répondre à cette question.",
                "sources": [],
                "confidence": 0
            }
        
        # 2. Construction du contexte optimisé
        context_parts = []
        source_details = []
        
        for doc in filtered_docs:
            source = doc.metadata.get("source", "source inconnue")
            page_content = doc.page_content[:1000]  # Truncation pour éviter les prompts trop longs
            context_parts.append(f"### Document: {source}\n{page_content}")
            source_details.append(source)
        
        context = "\n\n".join(context_parts)
        
        # 3. Prompt engineering amélioré
        prompt = f"""You are an expert assistant that answers strictly based on the documents provided below.

Reference Documents:
{context}

Instructions:
- Always answer in **English**
- Only respond if the documents contain the necessary information
- Be concise and precise
- Always cite the source in brackets like [source]
- If the question is off-topic, say so clearly

Question: {request.question}
Answer:"""
        
        # 4. Appel à Ollama avec gestion du timeout
        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": request.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.3  # Réduit les hallucinations
                    }
                },
                timeout=TIMEOUT
            )
            response.raise_for_status()
            
            llm_response = response.json().get("response", "").strip()
            
            # Post-traitement de la réponse
            if "je ne peux pas" in llm_response.lower() or "hors sujet" in llm_response.lower():
                sources = []
            else:
                sources = list(set(source_details))  # Déduplication des sources
            
            return {
                "answer": llm_response,
                "sources": sources,
                "confidence": min(int(docs_with_scores[0][1] * 100), 100)  # Score en pourcentage
            }
            
        except requests.exceptions.Timeout:
            logging.error("Timeout lors de l'appel à Ollama")
            raise HTTPException(504, "Le modèle IA a mis trop de temps à répondre")
        except requests.exceptions.RequestException as e:
            logging.error(f"Erreur Ollama: {str(e)}")
            raise HTTPException(502, f"Erreur du modèle IA: {str(e)}")
            
    except HTTPException:
        raise
    except Exception as e:
        logging.exception("Erreur inattendue dans ask_question")
        raise HTTPException(500, "Une erreur interne est survenue")

@app.get("/list/")
def list_pdfs():
    return {"pdfs": list(main_db.pdf_index.keys())}

@app.get("/download/{filename}")
def download_file(filename: str):
    if filename not in main_db.pdf_index:
        raise HTTPException(404, "Fichier introuvable")

    file_id = main_db.pdf_index[filename]["file_id"]
    try:
        file_stream = download_from_drive(file_id)
        return StreamingResponse(
            file_stream,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{filename}"'}
        )
    except Exception as e:
        print(f"[ERREUR] Fichier: {filename} | ID: {file_id} | Erreur: {str(e)}")
        raise HTTPException(500, "Erreur lors du téléchargement")

@app.get("/rebuild_index")
async def rebuild_index_endpoint():
    await rebuild_index(main_db, MAIN_FOLDER_ID)
    await rebuild_index(ask_db, ASK_FOLDER_ID)
    return {
        "status": "rebuild complete",
        "main_files": len(main_db.pdf_index),
        "ask_files": len(ask_db.pdf_index)
    }

# Structured response model
# ------------------------
class ExtractedData(BaseModel):
    filename: str
    titre: str
    date: Optional[str]
    objet: Optional[str]
    service: Optional[str]
    mode_transport: Optional[str]
    extrait: str

# ------------------------
# Helper functions
# ------------------------
def extract_date_from_text(text: str) -> Optional[str]:
    patterns = [
        r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",     # 12/03/2024 or 12-03-2024
        r"\b\d{4}[/-]\d{1,2}[/-]\d{1,2}\b",       # 2024-03-12
        r"\b(?:\d{1,2}\s)?(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s\d{4}\b"  # 12 mars 2024
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(0)
    return None

def detect_transport_mode(text: str) -> Optional[str]:
    modes = {
        "routier": ["routier", "camion", "route", "poids lourd"],
        "maritime": ["maritime", "navire", "bateau", "port"],
        "aérien": ["aérien", "avion", "aéroport"],
        "ferroviaire": ["ferroviaire", "train", "voie ferrée"]
    }
    for mode, keywords in modes.items():
        if any(keyword in text.lower() for keyword in keywords):
            return mode
    return None

# ------------------------
# Extraction endpoint
# ------------------------
@app.get("/extract/{filename}", response_model=ExtractedData)
def extract_structured_data(filename: str):
    if filename not in main_db.pdf_index:
        raise HTTPException(404, "Fichier introuvable")

    full_text = main_db.full_texts_dict.get(filename)
    if not full_text:
        raise HTTPException(404, "Texte non disponible")

    try:
        lines = [line.strip() for line in full_text.splitlines() if line.strip()]
        if not lines:
            raise HTTPException(422, "Contenu vide ou mal formaté")

        # Extraction de champs
        title = lines[0]
        joined_text = " ".join(lines)

        date = extract_date_from_text(joined_text)
        object_line = next((line for line in lines if "objet" in line.lower()), "")
        service_line = next((line for line in lines if any(word in line.lower() for word in ["ministère", "direction"])), "")
        mode_transport = detect_transport_mode(joined_text)
        preview = "\n".join(lines[:10])

        return ExtractedData(
            filename=filename,
            titre=title,
            date=date,
            objet=object_line,
            service=service_line,
            mode_transport=mode_transport,
            extrait=preview
        )
    except Exception as e:
        logging.error(f"[ERREUR extraction] {filename} : {repr(e)}", exc_info=True)
        raise HTTPException(500, "Erreur lors de l'extraction")

# ============ STARTUP ============

@app.on_event("startup")
async def startup_event():
    print("Initialisation des index...")
    await rebuild_index(main_db, MAIN_FOLDER_ID)
    await rebuild_index(ask_db, ASK_FOLDER_ID)
    print(f"Index principal prêt avec {len(main_db.pdf_index)} fichiers")
    print(f"Index ask prêt avec {len(ask_db.pdf_index)} fichiers")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)