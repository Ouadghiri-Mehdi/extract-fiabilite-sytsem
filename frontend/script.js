// Variables globales
let chatVisible = false;

// DOM Elements
const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');
const uploadBtn = document.getElementById('uploadBtn');
const uploadStatus = document.getElementById('uploadStatus');
const searchInput = document.getElementById('searchInput');
const searchBtn = document.getElementById('searchBtn');
const resultsContainer = document.getElementById('resultsContainer');
const resultsCount = document.getElementById('resultsCount');
const pdfModal = document.getElementById('pdfModal');
const pdfViewer = document.getElementById('pdfViewer');
const closeModal = document.getElementById('closeModal');
const modalTitle = document.getElementById('modalTitle');
const chatToggle = document.getElementById('chatToggle');
const chatContainer = document.getElementById('chatContainer');
const chatClose = document.getElementById('chatClose');
const chatMessages = document.getElementById('chatMessages');
const chatInput = document.getElementById('chatInput');
const chatSend = document.getElementById('chatSend');
const closeExtraction = document.getElementById('closeExtraction');
const extractionModal = document.getElementById('extractionModal');
const extractionDetails = document.getElementById('extractionDetails');

// Écouteurs d'événements
document.addEventListener('DOMContentLoaded', () => {
  // Zone de dépôt de fichiers
  dropZone.addEventListener('click', () => fileInput.click());
  
  dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('highlight');
  });
  
  dropZone.addEventListener('dragleave', () => {
    dropZone.classList.remove('highlight');
  });
  
  dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('highlight');
    
    if (e.dataTransfer.files.length) {
      fileInput.files = e.dataTransfer.files;
      updateUploadStatus(`Prêt à téléverser ${e.dataTransfer.files.length} fichier(s)`);
    }
  });
  
  fileInput.addEventListener('change', () => {
    if (fileInput.files.length) {
      updateUploadStatus(`Prêt à téléverser ${fileInput.files.length} fichier(s)`);
    }
  });
  
  // Bouton de téléversement
  uploadBtn.addEventListener('click', uploadFiles);
  
  // Bouton de recherche
  searchBtn.addEventListener('click', performSearch);
  searchInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') performSearch();
  });
  
  // Modal PDF
  closeModal.addEventListener('click', () => {
    pdfModal.style.display = 'none';
    pdfViewer.src = '';
  });
  
  // Chatbot
  chatToggle.addEventListener('click', toggleChat);
  chatClose.addEventListener('click', toggleChat);
  chatSend.addEventListener('click', sendChatMessage);
  chatInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') sendChatMessage();
  });
  
  // Modal d'extraction
  closeExtraction.addEventListener('click', () => {
    extractionModal.style.display = 'none';
  });
});

// Fonctions
function updateUploadStatus(message, type = 'info') {
  uploadStatus.textContent = message;
  uploadStatus.className = 'status';
  
  if (type === 'success') {
    uploadStatus.classList.add('success');
  } else if (type === 'error') {
    uploadStatus.classList.add('error');
  } else if (type === 'warning') {
    uploadStatus.classList.add('warning');
  }
}

async function uploadFiles() {
  if (!fileInput.files.length) {
    updateUploadStatus('Veuillez sélectionner au moins un fichier', 'error');
    return;
  }

  updateUploadStatus('Téléversement en cours...', 'info');

  const formData = new FormData();
  for (const file of fileInput.files) {
    formData.append('file', file);
  }

  try {
    const response = await fetch('http://localhost:8000/upload/', {
      method: 'POST',
      body: formData
    });

    const data = await response.json();

    if (response.ok) {
      updateUploadStatus(`✅ Upload successful:${data.filename}`, 'success');
      fileInput.value = '';
    } else {
      updateUploadStatus(`Erreur: ${data.detail || 'Échec du téléversement'}`, 'error');
    }
  } catch (error) {
    updateUploadStatus('Erreur de connexion au serveur', 'error');
    console.error('Erreur:', error);
  }
}

async function performSearch() {
  const query = searchInput.value.trim();

  if (!query) {
    showNoResults('Veuillez entrer un terme de recherche');
    return;
  }

  // Afficher un indicateur de chargement
  resultsContainer.innerHTML = `
    <div class="no-results">
      <i class="fas fa-spinner fa-spin"></i>
      <p>Recherche en cours...</p>
    </div>
  `;

  try {
    const response = await fetch(`http://localhost:8000/search/?term=${encodeURIComponent(query)}&partial_match=true`);
    const data = await response.json();

    if (response.ok) {
      displayResults(data.results || {});
    } else {
      showNoResults(data.detail || 'Aucun résultat trouvé');
    }
  } catch (error) {
    console.error('Erreur:', error);
    showNoResults('Erreur de connexion au serveur');
  }
}

function displayResults(results) {
  const filenames = Object.keys(results);
  
  if (filenames.length === 0) {
    showNoResults('Aucun document correspondant à votre recherche');
    return;
  }
  
  resultsCount.textContent = `${filenames.length} document(s) found`;
  
  let html = '';
  
  filenames.forEach(filename => {
    const result = results[filename];
    html += `
      <div class="result-item">
        <div class="result-title">${filename}</div>
        <div class="result-meta">
          <span><i class="fas fa-search"></i> ${result.matches.length} match(es) found</span>
        </div>
        <div class="result-snippet">
          ${result.sample_lines.slice(0, 3).map(line => `<p>${line}</p>`).join('')}
        </div>
        <div class="result-actions">
          <button class="action-btn view-btn" onclick="viewPdf('${filename}')">
            <i class="far fa-eye"></i> Visualiser
          </button>
          <button class="action-btn extract-btn" onclick="extractFromPdf('${filename}')">
            <i class="fas fa-file-alt"></i> Extraction
          </button>
        </div>
      </div>
    `;
  });
  
  resultsContainer.innerHTML = html;
}

function showNoResults(message) {
  resultsCount.textContent = '0 document(s) trouvé(s)';
  resultsContainer.innerHTML = `
    <div class="no-results">
      <i class="fas fa-file-search"></i>
      <p>${message}</p>
    </div>
  `;
}

function viewPdf(filename) {
  pdfModal.style.display = 'flex';
  modalTitle.textContent = filename;
  pdfViewer.src = `http://localhost:8000/download/${encodeURIComponent(filename)}`;

  // Détecte erreur de chargement
  pdfViewer.onerror = () => {
    pdfViewer.src = '';
    pdfModal.style.display = 'none';
    alert("❌ Impossible d'afficher ce PDF. Il peut être corrompu ou inaccessible.");
  };
}

function downloadPdf(filename) {
  window.open(`http://localhost:8001/download/${encodeURIComponent(filename)}`, '_blank');
}

function toggleChat() {
  chatVisible = !chatVisible;
  
  if (chatVisible) {
    chatContainer.classList.add('visible');
  } else {
    chatContainer.classList.remove('visible');
  }
}

async function sendChatMessage() {
  const message = chatInput.value.trim();
  
  if (!message) return;

  addChatMessage(message, 'user');
  chatInput.value = '';

  const typingId = showTypingIndicator();

  try {
    const response = await fetch('http://localhost:8000/ask', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ 
        question: message,
        model: "mistral"
      })
    });

    const data = await response.json();
    removeTypingIndicator(typingId);

    if (response.ok) {
      let answer = data.answer || "Je n'ai pas trouvé de réponse pertinente.";
      addChatMessage(answer, 'bot');
    } else {
      addChatMessage("Désolé, je n'ai pas pu traiter votre demande.", 'bot');
    }

  } catch (error) {
    console.error('Erreur:', error);
    removeTypingIndicator(typingId);
    addChatMessage("Erreur de connexion au serveur.", 'bot');
  }
}

function addChatMessage(content, sender) {
  const messageDiv = document.createElement('div');
  messageDiv.className = `message message-${sender}`;
  
  const now = new Date();
  const timeString = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  
  messageDiv.innerHTML = `
    <div class="message-content">${content}</div>
    <div class="message-time">${timeString}</div>
  `;
  
  chatMessages.appendChild(messageDiv);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function showTypingIndicator() {
  const typingId = 'typing-' + Date.now();
  
  const typingDiv = document.createElement('div');
  typingDiv.className = 'message message-bot';
  typingDiv.id = typingId;
  
  typingDiv.innerHTML = `
    <div class="typing-indicator">
      <div class="typing-dot"></div>
      <div class="typing-dot"></div>
      <div class="typing-dot"></div>
    </div>
  `;
  
  chatMessages.appendChild(typingDiv);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  
  return typingId;
}

function removeTypingIndicator(id) {
  const element = document.getElementById(id);
  if (element) {
    element.remove();
  }
}

async function extractFromPdf(filename) {
  try {
    const response = await fetch(`http://localhost:8000/extract/${encodeURIComponent(filename)}`);
    const data = await response.json();

    if (response.ok) {
      const motsCles = Array.isArray(data.mots_cles) ? data.mots_cles : [];

      const html = `
        <div style="font-family: Arial, sans-serif; max-width: 800px; margin: auto; padding: 20px;">
          <h2 style="border-bottom: 3px solid #4CAF50; color: #333;">📄 Document : ${data.titre || "Non spécifié"}</h2>

          <section style="margin-top: 20px;">
            <h3 style="color: #2F4F4F;">🕒 Detected date</h3>
            <p style="font-size: 1.1em;">${data.date || "Non détectée"}</p>
          </section>



          <section style="margin-top: 20px;">
            <h3 style="color: #2F4F4F;">🚚 Mode of transport</h3>
            <p style="font-size: 1.1em;">${data.mode_transport || "Non spécifié"}</p>
          </section>

          <section style="margin-top: 20px;">
            <h3 style="color: #2F4F4F;">📝 Extract from document</h3>
            <pre style="background: #f4f4f4; border-left: 4px solid #4CAF50; padding: 15px; white-space: pre-wrap; font-family: 'Courier New', monospace; max-height: 200px; overflow-y: auto;">
${data.extrait || "Aucun extrait disponible."}
            </pre>
          </section>
        </div>
      `;

      extractionDetails.innerHTML = html;
      extractionModal.style.display = 'flex';

    } else {
      alert(`❌ Erreur : ${data.detail}`);
    }

  } catch (error) {
    console.error('Erreur:', error);
    alert("❌ Erreur de connexion au serveur.");
  }
}