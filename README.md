# MSK Query AI

An AI agent for clinicians. Pick a patient, ask about their medical PDFs, and get an answer with the document, page and quote. It also keeps your own notes. It runs on local models.

## Demos

| Demo | Link |
| --- | --- |
| Clinic app, with synthetic patients | [Watch the MSK Query AI demo](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/raw/refs/heads/main/docs/demo/MSK%20QUERY%20AI%20demo.mp4)
| Search comparison page | Coming soon (runs locally: `uv run streamlit run app/rag_evals/ui.py`) |

## Why you can trust an answer

- Answers cite their notes and PDF pages, and the quotes the search returns are checked word for word.
- When the records don't hold the answer, it says so.
- The emergency check runs before any model.
- The agent saves and changes nothing without your Confirm.

## How it works

A PDF is uploaded:

```mermaid
flowchart LR
    A[Pick PDFs] --> B{Safe to save?}
    B -->|no| X[Refused]
    B -->|yes| C[Worker reads]
    C --> R{Has text?}
    R -->|no| Z[Not saved]
    R -->|yes| D[Cut by page]
    D --> E[Read metadata]
    E --> F[Embed pieces]
    F --> G[(Saved)]
    classDef ask fill:#fff8e6,stroke:#c99a2e,color:#17181a
    classDef stop fill:#fdecec,stroke:#c2504a,color:#17181a
    classDef good fill:#e8f7f5,stroke:#0b6b62,color:#17181a
    class B,R ask
    class X,Z stop
    class G good
```

A question is asked:

```mermaid
flowchart LR
    Q[Question] --> S{Safe to ask?}
    S -->|crisis| HM[Help message]
    S -->|no| X[Refused]
    S -->|yes| A[Agent]
    A --> H[Search PDFs]
    H --> M[Model writes]
    M --> D{Found it?}
    D -.->|no, once| H
    D -->|still no| N[Not found]
    D -->|yes| C{Checks pass?}
    C -->|yes| OK[Cited answer]
    C -->|no| NO[Refused]
    classDef ask fill:#fff8e6,stroke:#c99a2e,color:#17181a
    classDef stop fill:#fdecec,stroke:#c2504a,color:#17181a
    classDef good fill:#e8f7f5,stroke:#0b6b62,color:#17181a
    class S,D,C ask
    class HM,X,N,NO stop
    class OK good
```

The full steps are in the [clinic design](docs/clinic/README.md#upload).

## Architecture

```mermaid
flowchart TB
    CD["Claude Desktop"]
    UI["Web app"]
    API["TS API"]

    subgraph P4["P4 Agent"]
        direction LR
        P4U["Urgent check"] --> P4R["Router"] --> P4L["Tool loop"] --> P4C["Answer check"]
    end

    subgraph J["Notes pages"]
        direction LR
        JO["Your progress"]
        JN["New entry"]
        JS["Filter search"]
        JT["Timeline"]
        JD["PDFs"]
        JR["Doctor summary"]
    end

    subgraph P3["P3 RAG Evals"]
        direction LR
        P3F["Fuse 70/30"] --> P3R["MiniLM rerank"]
        P3E["Golden evals"]
        P3L["Query log"]
    end

    subgraph P2["P2 Ask Notes"]
        direction LR
        P2C["Chunk notes"] --> P2A["Cited answer"] --> P2Q["Quote check"]
    end

    subgraph P1["P1 Fields"]
        direction LR
        P1E["Extract fields"]
        P1F["Filters"]
    end

    subgraph OL["Ollama"]
        direction LR
        OQ["qwen3.5:4b"]
        OE["nomic-embed"]
    end

    DB["Postgres"]

    CD -->|MCP| P4
    UI --> API
    API --> P4
    API --> J
    P4 -->|tools| P2
    P4 -->|query log| P3
    P3 -->|best search| P2
    P1 -->|fields| P2
    P4 --> OL
    P2 --> OL
    P2 --> DB
    J --> DB
```

- **[Agent](docs/agent/README.md)**: checks for an emergency, lets the model pick tools, then checks the answer in plain code.
- **[Search](docs/rag-evals/README.md)**: keywords and meaning fused 70/30, then a reranker keeps the best 5 of 20.
- **Stored in** [Postgres + pgvector](docs/ask-notes/postgres-pgvector.md). Each user sees only their own data, a clinician only their patients'.
- **Also**: a [TypeScript API](docs/redesign/api-reference.md) as the only public entry, and an [MCP server](docs/agent/mcp-server.md) for Claude Desktop.

## Results

These come from the notes and PDF search tests, not from the clinic app, whose questions score lower ([clinic baseline](docs/clinic/baseline.md)).

| What was measured | Result |
| --- | --- |
| Right note in the top 5 (80 golden questions) | 99%, against 91% for plain hybrid search |
| Right page in the top 5 (40-question PDF golden set) | 94% |
| Answers citing the right document and page | 28 of 32 |
| Questions with no answer, correctly refused | 8 of 8 |
| Prompt injection attacks | 12 of 12 passed |

More: [search](docs/rag-evals/results.md), [agent](docs/agent/slo-performance.md).

## Run it

Needs Python 3.12+, uv, Node.js 22+, Docker and Ollama. First set it up with the [setup guide](docs/setup.md), then start each in its own terminal and open http://localhost:5173:

```bash
docker compose up -d --wait
uv run --env-file .env fastapi dev app/api.py
cd api && npm run dev
cd web && npm run dev
uv run --env-file .env python -m app.ask_notes.worker
```

## Built in steps

| Step | What it added |
| --- | --- |
| [1. Semantic search](docs/semantic-search/README.md) | Fields from messy notes, search by meaning |
| [2. Ask my notes](docs/ask-notes/README.md) | Answers with checked citations |
| [3. RAG evals](docs/rag-evals/README.md) | Better search, measured |
| [4. Agent](docs/agent/README.md) | Tools, memory, confirmed writes |
| [4.1 Redesign](docs/redesign/benchmark.md) | Measured design choice, new web app |
| 4.2 [PDFs and production](docs/redesign/pdf-ingestion-spec.md) | Medical PDFs, accounts, limits (in progress) |
| [Clinic demo](docs/clinic/README.md) | Patients and roles (partly built) |

## Tech stack

Python (FastAPI, Pydantic, uv, pytest, mypy, Ruff, Streamlit, pandas, matplotlib) · TypeScript (Express, Zod, React, Vite, Vitest, Playwright) · Postgres 17 + pgvector (psycopg 3) · pdfplumber (PDF text) · PDF.js (PDF pages in the browser) · Ollama (`qwen3.5:4b`, `nomic-embed-text`, optional `llama-guard3:8b`) · sentence-transformers + PyTorch (MiniLM reranker) · MCP Python SDK (`mcp`) · Docker Compose · GitHub Actions
