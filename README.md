# ⚖️ LegalMind — AI Contract Analyzer

LegalMind is a full-stack AI-powered application that helps users **analyze legal contracts in seconds**.

Upload a contract (PDF) and instantly get:

* ⚠️ Risk detection (HIGH / MEDIUM / LOW)
* 📋 Clause summaries in plain English
* 💬 Ask questions about your contract
* 📊 Visual dashboard for insights

---

## 🚀 Features

### 🔍 Semantic Q&A

Ask natural language questions like:

> “What are the termination conditions?”

The system retrieves relevant clauses and answers using AI.

---

### ⚠️ Risk Detection Engine

Hybrid system:

* Rule-based detection (fast, free)
* LLM-based fallback (accurate)

Detects:

* Unlimited liability
* One-sided clauses
* Indemnification risks
* Missing or blank fields

---

### 📋 Clause Summarization

* Converts legal text → simple English
* Extracts:

  * Summary
  * Responsibility
  * Key insight

---

### 🧠 Semantic Search (Embeddings)

* Uses embeddings for clause similarity
* Stores vectors in ChromaDB
* Enables fast retrieval

---

### 📄 PDF Processing Pipeline

1. Extract text from PDF (PyMuPDF)
2. Clean & preprocess
3. Chunk into clauses
4. Store for analysis

---

### 📊 Interactive Dashboard

* Risk distribution charts
* Clause-level insights
* Clean UI with animations

---

## 🏗️ Tech Stack

### 🔧 Backend

* FastAPI
* LangChain
* ChromaDB
* Groq API (LLaMA 3)
* Google Gemini API
* PyMuPDF

---

### 🎨 Frontend

* Next.js (App Router)
* Tailwind CSS
* Firebase Authentication
* Recharts (charts)

---

## ⚙️ Setup Instructions

### 🔹 Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

uvicorn app.main:app --reload
```

---

### 🔹 Frontend

```bash
cd frontend-next
npm install
npm run dev
```

---

## 🔐 Environment Variables

Create:

### Backend `.env`

```
GROQ_API_KEY=
GEMINI_API_KEY=
JINA_API_KEY=
HF_API_KEY=
```

### Frontend `.env.local`

```
NEXT_PUBLIC_FIREBASE_API_KEY=
NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=
NEXT_PUBLIC_FIREBASE_PROJECT_ID=
```

---

## 📡 API Endpoints

| Endpoint              | Description            |
| --------------------- | ---------------------- |
| `/upload`             | Upload and process PDF |
| `/index`              | Store embeddings       |
| `/ask`                | Ask questions          |
| `/summarize/{doc_id}` | Generate summaries     |
| `/risks/{doc_id}`     | Detect risks           |

---

## 🧩 Project Structure

```
legalmind/
├── backend/
│   ├── app/
│   │   ├── services/
│   │   ├── main.py
│   │   └── models.py
│   ├── requirements.txt
│
├── frontend-next/
│   ├── app/
│   ├── context/
│   ├── lib/
│   ├── public/
│   ├── package.json
│
├── README.md
├── .gitignore
```

---

## 🧠 Key Highlights

* ⚡ Hybrid AI + rule-based system
* 🧠 Semantic clause-level retrieval
* 🔁 LLM fallback system (Groq → Gemini)
* 💻 Optimized for low-resource machines (8GB RAM)
* 🎯 Clean and modern UI

---

## 🚀 Future Improvements

* Multi-document comparison
* Clause negotiation suggestions
* User document history
* Team collaboration

---

## 👨‍💻 Author

**Ayush Gupta**
CSE @ JIIT Noida (2027)

---

## ⭐ Support

If you like this project, give it a ⭐ on GitHub!

---
