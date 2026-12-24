# ResolveDesk — AI-Powered Customer Support

ResolveDesk is an AI-powered after-sales customer support system for **Kettle & Coil**, a fictional online kitchen appliance store.

It provides a conversational interface for customers to ask product and policy questions, check their orders, and receive support through a controlled AI pipeline.

**Core principle: The model reads; code decides money.**

## 1. Current Project Status

**Completed: M1 — Core Chat and Retrieval**

- Safety Gate for detecting safety-related messages.
- Rule-based intent understanding.
- Order ID extraction.
- Customer-specific order lookup.
- Retrieval-Augmented Generation (RAG).
- FAISS vector search and BM25 keyword search.
- Answer generation using OpenAI GPT-4o-mini.
- Citation validation.
- Chat API integration.
- JWT-based authentication.
- Customer session management.
- Retrieval evaluation and saved baseline.

Upcoming milestones include the deterministic Policy Engine, refund and repair tools, manager approval, vision processing, and voice support.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Authentication | JWT, Argon2 password hashing |
| AI model | OpenAI GPT-4o-mini |
| Embeddings | OpenAI embeddings |
| Vector search | FAISS |
| Keyword search | BM25 |
| Data storage | JSON files |
| File locking | FileLock |
| API documentation | Swagger / OpenAPI |
| Testing | Pytest |

## 3. Architecture

The application uses a structured pipeline:

1. **Safety Gate:** Checks incoming messages before model processing.
2. **Understand:** Identifies the user's intent and extracts order IDs.
3. **Order Lookup:** Retrieves only orders belonging to the authenticated customer.
4. **Retrieval:** Searches the knowledge base using FAISS and BM25.
5. **Answer Generation:** Generates an answer using relevant retrieved information.
6. **Citation Validation:** Checks whether the generated answer is supported by retrieved sources.
7. **Response:** Returns the verified response through the chat API.

The same core is intended to support future voice interactions.

## 4. Project Structure

```text
Resolve_desk/
│
├── application.py
├── requirements.txt
├── README.md
├── .env
├── .gitignore
│
├── data/
│   ├── customers.json
│   ├── products.json
│   ├── orders.json
│   └── faiss/
│
├── kb/
│   ├── archive_returns_policy_2024.md
│   ├── manual_b500_blender.md
│   ├── manual_c700_coffee_machine.md
│   ├── manual_k200_kettle.md
│   ├── manual_t100_toaster.md
│   ├── refund_policy.md
│   ├── returns_policy_2026.md
│   ├── safety_policy.md
│   ├── transit_damage_policy.md
│   └── warranty_policy.md
│
├── evals/
│   ├── dev_cases.jsonl
│   ├── retrival_evals.py
│   └── results/
│       └── retrieval_baseline.json
│
├── src/
│   ├── auth/
│   ├── core/
│   ├── prompts/
│   ├── rag/
│   ├── routes/
│   ├── safety/
│   ├── services/
│   └── store/
│
├── state/
├── logs/
└── tests/
```

Runtime directories and generated files may vary as development progresses.

## 5. Installation and Setup

### Prerequisites

- Python 3.10 or later
- Git
- OpenAI API key

### Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd Resolve_desk
```

### Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Configure environment variables

Create a `.env` file in the project root:

```env
OPENAI_API_KEY=your_openai_api_key
APP_TODAY=2026-12-15
```

Never commit `.env` or expose API keys.

### Start the application

```bash
uvicorn application:app --reload
```

## 6. API Documentation

Once the server is running:

| Endpoint | Purpose |
|---|---|
| `GET /` | API welcome and status response |
| `GET /docs` | Interactive Swagger documentation |
| Authentication routes | Customer login and JWT generation |
| Chat routes | Customer conversations |
| Session routes | Conversation session management |

Open the following URLs locally:

- Home: http://127.0.0.1:8000/
- Swagger: http://127.0.0.1:8000/docs

Use Swagger to authenticate and test the protected API endpoints.

## 7. Retrieval Evaluation

The M1 retrieval evaluation contains 15 test cases covering:

- Current return policies.
- Refund rules.
- Product defects.
- Warranty conditions.
- Transit damage.
- Product manuals.
- Safety-related queries.
- Archived policy filtering.

### Saved retrieval baseline

| Metric | Result |
|---|---:|
| Total test cases | 15 |
| Passed | 15 |
| Failed | 0 |
| Pass rate | 100% |
| Recall@5 | 100% |
| MRR | 0.9333 |

**Evaluation status: Passed**

Baseline results are saved in:

```text
evals/results/retrieval_baseline.json
```

Run the retrieval evaluation:

```bash
python -m evals.retrival_evals
```

## 8. Security and Data Handling

- Customer identity is obtained from the server-validated JWT.
- Customers cannot access another customer's orders or conversations.
- Passwords are stored as hashes.
- API keys and secrets belong in environment variables.
- JSON storage uses file locking and atomic writes.
- The supplied starter data must remain unchanged.
- Archived policies must not be applied as current policy.

The JSON storage design assumes a single server process.

## 9. Development Roadmap

| Milestone | Planned work |
|---|---|
| M1 | Safety, understanding, retrieval, answers, order lookup and evaluation |
| M2 | Deterministic Policy Engine, refunds, repairs, manager approvals and persistence tests |
| M3 | Vision processing and photo evaluation |
| M4 | Voice support, speech recognition, text-to-speech and latency evaluation |
| Final | Full evaluation, documentation, Postman collection and demo |

## 10. Project Principle

ResolveDesk separates language understanding from business-critical decisions.

The AI model helps understand customer requests and communicate answers. Deterministic backend code validates eligibility, calculates refund amounts, enforces approval limits, and controls sensitive actions.

**The model reads; code decides money.**