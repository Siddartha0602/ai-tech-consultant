# AI Tech Consultant

Multi-service workflow for help-center knowledge retrieval, customer inbox reply drafting, and discovery-to-scope estimation with human approval gates.

## Architecture & Ports

| Service | Tech Stack | Port | Responsibility |
| :--- | :--- | :--- | :--- |
| **Task 1: Knowledge Brain** | Python, FastAPI, Uvicorn | `8001` | Sitemap sync, article indexing, Q&A (`/ask`), and escalation handling |
| **Task 2: Inbox Agent & Web Console** | TypeScript, Node.js, `tsx`, HTML/JS | `8002` | Web UI (`/`) and email draft API (`/api/draft`) backed by Task 1 |
| **Task 3: Project Scoper** | Python, FastAPI, `httpx`, Uvicorn | `8003` | Transcript requirement chunking, built-in setting check via Task 1, hour estimation, follow-up versioning, and human approval gate |

## Prerequisites

* Python 3.11+ with `fastapi`, `uvicorn`, and `httpx` installed
* Node.js (v20+ / v24 tested) and `npm`

## Setup & Run (3 Terminals)

### Terminal 1 — Task 1: Knowledge Brain (`:8001`)
```powershell
cd "C:\Users\Siddu Ravali\OneDrive\Desktop\ai-tech-consultant\task1-knowledge-brain"
py -m uvicorn app.main:app --reload --port 8001
