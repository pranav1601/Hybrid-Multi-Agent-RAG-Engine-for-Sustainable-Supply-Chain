# Hybrid Multi-Agent RAG Engine for Sustainable Supply Chains

Athene helps users query Global Reporting Initiative (GRI) publications in natural language. Its current implementation uses one query agent, `FinancialAgent`. For each question, the agent selects a document knowledge graph, retrieves evidence using the available BM25, FAISS, LlamaIndex vector and Neo4j graph searches, and asks an LLM to synthesize an answer.

## Run locally with Docker Compose

From the repository root, configure the app’s `.env` with `OPENAI_API_KEY` for embeddings and answer generation and `LLAMA_CLOUD_API_KEY` for PDF parsing. Set `NEO4J_URI=bolt://neo4j:7687` and `NEO4J_USER=neo4j`. Set `NEO4J_PASSWORD` to a private password. Compose uses it to initialize a fresh Neo4j database. For an existing database, use its current password or change it in Neo4j first.

Git ignores the local `.env` file. Docker excludes it and Git history from the build context. Compose supplies the app’s credentials at runtime.

```sh
docker compose up --build
```

Open the [FastAPI interactive docs](http://localhost:8000/docs) to run the steps below. The [Neo4j Browser](http://localhost:7474) lets you inspect the graph. To stop the services, run `docker compose down`.

## Index publications and ask a question

The API accepts these inputs as query parameters. Paths refer to the app container’s filesystem.

| Step | Request | Inputs and result |
| --- | --- | --- |
| 1 | `POST /scrape` | Set `max_downloads` (default 5). The Selenium scraper downloads GRI resources and returns a metadata file path in `csv_path`. |
| 2 | `POST /update-neo4j` | Supply that `csv_path` and `neo4j_password`. Use `initialize=true` on the first import. Subsequent runs check for new and updated resources. |
| 3 | `POST /build-kg` | Supply the same `csv_path` and optionally `max_pdfs` (default 5). Inspect `results` for document processing outcomes. |
| 4 | `POST /reload-agent` | Load the built indices into the running query agent. |
| 5 | `GET /list_kgs` | Check which document graphs the agent loaded and whether vector and FAISS indices are available. |
| 6 | `GET /query` | Supply a question in `user_query`. The synthesized answer is in `response.best_response`. |

For example, after indexing a publication on supplier assessment, run

```sh
curl --get http://localhost:8000/query \
  --data-urlencode 'user_query=What supplier assessment disclosures does this standard describe?'
```

## Where to find the implementation

| File | Role |
| --- | --- |
| [gri3.py](gri3.py) | Scrapes GRI resource metadata and downloads documents. |
| [griDataChecker.py](griDataChecker.py) | Compares resource metadata with Neo4j records. |
| [auto_kg_builder.py](auto_kg_builder.py) | Processes PDFs and manages document graphs and retrieval indices. |
| [load_kg.py](load_kg.py) | Loads stored knowledge graphs and associated indices. |
| [financial_agent.py](financial_agent.py) | Selects a graph, retrieves evidence and generates the answer. |
| [main.py](main.py) | Exposes ingestion, reload and query operations through FastAPI. |
| [integration_workflow.py](integration_workflow.py) | Runs scraping, metadata updates and graph building from the command line. |
