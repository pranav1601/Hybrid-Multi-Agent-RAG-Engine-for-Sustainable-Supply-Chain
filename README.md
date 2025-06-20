# GRI Knowledge Graph System Documentation

## Table of Contents
1. [Overview](#overview)
2. [System Architecture](#system-architecture)
3. [Installation Guide](#installation-guide)
4. [Component Details](#component-details)
5. [Usage Guide](#usage-guide)
6. [API Reference](#api-reference)
7. [Workflow Examples](#workflow-examples)
8. [Troubleshooting](#troubleshooting)
9. [Technical Details](#technical-details)

## Overview

The GRI Knowledge Graph System is an end-to-end pipeline for automatically scraping, processing, and querying Global Reporting Initiative (GRI) sustainability reporting standards. It combines knowledge graph technology with advanced information retrieval techniques to provide intelligent access to sustainability reporting documentation.

### Key Features
- **Automated Web Scraping**: Downloads GRI resources from official website
- **Change Detection**: Identifies new and updated documents
- **Knowledge Graph Generation**: Creates searchable knowledge graphs from PDFs
- **Hybrid Search**: Combines vector search, FAISS, BM25, and graph traversal
- **REST API**: FastAPI-based service for programmatic access
- **Workflow Automation**: Complete pipeline orchestration

## System Architecture

```
[GRI Website] 
     ↓
[Selenium Scraper (gri3.py)]
     ↓
[CSV with Resource Metadata]
     ↓
[Data Checker (griDatachecker.py)] → [Neo4j Database]
     ↓
[PDF Files] → [LlamaParse] → [Document Chunks]
     ↓
[Knowledge Graph Builder (auto_kg_builder.py)]
     ↓
[Vector Index] [FAISS Index] [BM25 Index] [Neo4j Graph]
     ↓
[Financial Agent (financial_agent.py)]
     ↓
[FastAPI Service (main.py)]
```

![system architecture flow](/flowcharts/system_architecture.png)

![data flow](/flowcharts/data_flow.png)

## Installation Guide


Follow the steps below to install and run the project using Docker and Docker Compose.

---

#### Clone the Repository

`
git clone https://github.com/your-username/llm-kg-builder.git
cd llm-kg-builder
`

---

#### .env File

Edit `.env` with your credentials:
```env
OPENAI_API_KEY=your_openai_api_key
LLAMA_CLOUD_API_KEY=your_llama_cloud_api_key
NEO4J_URIbolt://neo4j:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_neo4j_password
```

---

#### Build and Run the Containers

```bash
docker-compose up --build
```

This will:

* Build the FastAPI app container
* Start a Neo4j instance with APOC plugin support
* Mount local directories for logs, indices, and downloads

---

#### Access the Services

* **Neo4j Browser**: [http://localhost:7474](http://localhost:7474)

  * Username: `neo4j`
  * Password: password you have give in .env

* **FastAPI Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)

  * Upload files, trigger parsing, and query the knowledge graph

---

#### To Stop the Containers

```bash
docker-compose down
```



## Component Details

| File | Description |
|------|-------------|
| `main.py` | Entrypoint for the FastAPI app that exposes routes for uploading files, triggering parsing, and querying the KG. |
| `initialize_script.py` | Sets up initial environment structure, prepares directories, and potentially initializes Neo4j schemas or system state. |
| `integration_script.py` | High-level integration runner that orchestrates the full pipeline: parse document → extract triples → load to Neo4j. |
| `integration_workflow.py` | Modular workflow version of `integration_script.py`, meant to be more reusable and composable. |
| `llmparse_to_kg.py` | Converts LLM-parsed content into structured triples (subject, predicate, object) for Knowledge Graph loading. |
| `pdf_image_kg_builder.py` | Specialized script for parsing PDF documents that contain visual data or embedded images, converting them into KGs. |
| `auto_kg_builder.py` | Automates document parsing and KG creation by chaining the PDF reader, LLM extractor, and graph builder. |
| `load_kg.py` | Loads extracted triples into the Neo4j graph database using the Neo4j Python driver and Cypher queries. |
| `bm25_creator.py` | Builds a BM25-based retrieval index for document/query matching using extracted knowledge from documents. |
| `financial_agent.py` | A querying agent (possibly LLM-driven) for interacting with the financial-specific KG using natural language questions. |
| `gri3.py` | Domain-specific KG builder tailored to GRI (Global Reporting Initiative) data sources or structure. |
| `griDataChecker.py` | Validates or inspects GRI-related documents or graph data, ensuring compliance or structural integrity. |
| `Dockerfile` | Defines the build process for your application container including dependencies and startup commands. |
| `docker-compose.yml` | Manages both the FastAPI app and the Neo4j database as services with proper networking and volume mappings. |
| `requirements.txt` | Lists all required Python dependencies for the project including LlamaIndex, Neo4j driver, FastAPI, and retrieval tools. |
