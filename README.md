# ResolveDesk — AI-Powered Customer Support

ResolveDesk is an AI-powered after-sales customer support system for **Kettle & Coil**, a fictional online kitchen appliance store.

It provides a conversational interface for customers to ask product and policy questions, check their orders, and receive support through a controlled AI pipeline.

**Core principle: The model reads; code decides money.**

## 1. Current Project Status

**Completed: M1 — Core Chat and Retrieval**

- Safety Gate for detecting safety-related messages.
- Intent understanding and order ID extraction.
- Customer-specific order lookup.
- Retrieval-Augmented Generation (RAG) with FAISS and BM25 search.
- Answer generation using OpenAI GPT-4o-mini.
- Citation validation.
- Chat API integration.
- JWT-based authentication.
- Customer session management.
- Retrieval evaluation and saved baseline.
- Gemini fallback when the OpenAI chat model fails.
- BM25-only search when query embedding fails.

**In progress: M2 — Policy Engine, Refunds and Repairs** (see section 4)

Vision processing and voice support are planned for later milestones.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Authentication | JWT, Argon2 password hashing |
| Agent framework | OpenAI Agents SDK |
| Primary AI model | OpenAI GPT-4o-mini |
| Fallback AI model | Google Gemini (`gemini-3.5-flash-lite` by default) |
| Embeddings | OpenAI `text-embedding-3-small` |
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
5. **Answer Generation:** Generates an answer using the retrieved information.
6. **Citation Validation:** Checks whether the answer is supported by retrieved sources.
7. **Response:** Returns the verified response through the chat API.

The same core is intended to support future voice interactions.

### Fallback behaviour

| Failure | What happens |
|---|---|
| OpenAI chat model fails | The same agent runs on Gemini |
| Query embedding fails | Search uses BM25 keyword results only |
| Both chat models fail | An `LLMUnavailableError` is raised |

BM25-only search matches keywords, so results may be less relevant than hybrid search.

## 4. M2 — Policy Engine, Refunds and Repairs

M2 adds actions that affect money and orders. The rules below are the M2 design.

### Planned work

- Deterministic Policy Engine for eligibility and refund amounts.
- MCP tools: `request_refund`, `approve_refund`, `reject_refund` and `create_repair_ticket`.
- Manager approval for high-value refunds.
- Restart, retry and double-refund tests.
- 25 additional evaluation cases.

### Business rules

- The customer must explicitly confirm before a refund or repair request is submitted.
- Refunds above **PKR 15,000** need manager approval. The limit applies to the order total, including pending and completed refunds.
- The PKR 300 delivery fee is never refunded.
- The refund amount is the unit price multiplied by the eligible units.
- Each unit is tracked separately, so it cannot be refunded twice.
- For a manufacturing defect reported within 30 days of delivery, the customer may choose a refund or repair. After that, the warranty policy applies.
- Only one repair ticket can be open per order.

### Manager endpoints

| Endpoint | Purpose |
|---|---|
| `GET /manager/refunds?status=pending` | List refunds waiting for approval |
| `POST /manager/refunds/{id}/approve` | Approve a refund |
| `POST /manager/refunds/{id}/reject` | Reject a refund |

## 5. Project Structure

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

## 6. Installation and Setup

### Prerequisites

- Python 3.10 or later
- Git
- OpenAI API key
- Gemini API key (for the fallback)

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
GEMINI_API_KEY=your_gemini_api_key
# Optional: override the fallback model
# GEMINI_MODEL=gemini-3.5-flash-lite
APP_TODAY=2026-12-15
```

Never commit `.env` or expose API keys.

### Start the application

```bash
uvicorn application:app --reload
```

After changing `.env`, stop the server with `Ctrl+C` and start it again.

### Test the fallback

Add `FORCE_FALLBACK=true` to `.env` and restart the server. Chat replies will skip OpenAI and use Gemini. Remove it after testing.

## 7. API Documentation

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

## 8. Retrieval Evaluation

The M1 retrieval evaluation contains 15 test cases covering current return policies, refund rules, product defects, warranty conditions, transit damage, product manuals, safety-related queries and archived policy filtering.

### Saved M1 retrieval baseline

| Metric | Result |
|---|---:|
| Total test cases | 15 |
| Passed | 15 |
| Failed | 0 |
| Pass rate | 100% |
| Recall@5 | 100% |
| MRR | 0.9333 |

**Evaluation status: Passed**

Baseline results are saved in `evals/results/retrieval_baseline.json`.

Run the retrieval evaluation:

```bash
python -m evals.retrival_evals
```

## 9. Security and Data Handling

- Customer identity is obtained from the server-validated JWT.
- Customers cannot access another customer's orders or conversations.
- Passwords are stored as hashes.
- API keys and secrets belong in environment variables.
- JSON storage uses file locking and atomic writes.
- The supplied starter data must remain unchanged.
- Archived policies must not be applied as current policy.

The JSON storage design assumes a single server process.

## 10. Development Roadmap

| Milestone | Work | Status |
|---|---|---|
| M1 | Safety, understanding, retrieval, answers, order lookup and evaluation | Completed |
| M2 | Policy Engine, refunds, repairs, manager approvals and persistence tests | In progress |
| M3 | Vision processing and photo evaluation | Planned |
| M4 | Voice support, speech recognition, text-to-speech and latency evaluation | Planned |
| Final | Full evaluation, documentation, Postman collection and demo | Planned |

## 11. Project Principle

ResolveDesk separates language understanding from business-critical decisions.

The AI model helps understand customer requests and communicate answers. Deterministic backend code validates eligibility, calculates refund amounts, enforces approval limits, and controls sensitive actions.

**The model reads; code decides money.**