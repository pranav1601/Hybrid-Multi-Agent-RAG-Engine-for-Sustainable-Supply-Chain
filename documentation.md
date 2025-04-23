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

## Installation Guide

### Prerequisites
- Python 3.8+
- Neo4j Database 4.0+
- Google Chrome (latest version)
- 8GB+ RAM recommended
- 50GB+ disk space for full document processing

### Environment Setup

1. Clone the repository


2. Create virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Configure environment variables:
```bash
cp .env.example .env
```

Edit `.env` with your credentials:
```env
OPENAI_API_KEY=your_openai_api_key
LLAMA_CLOUD_API_KEY=your_llama_cloud_api_key
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_neo4j_password
```

5. Start Neo4j database:
```bash
# Using Docker
docker run -p 7687:7687 -p 7474:7474 \
  -e NEO4J_AUTH=neo4j/your_password \
  neo4j:latest

# Or use Neo4j Desktop
```

## Component Details

### 1. gri3.py - Web Scraper
- **Purpose**: Scrapes GRI resources from the official website
- **Technology**: Selenium WebDriver
- **Output**: CSV file with resource metadata and download paths
- **Key Features**:
  - Filters for GRI Standards in English
  - Handles dynamic content loading
  - Downloads PDFs with configurable limits
  - Manages browser sessions and cookies

### 2. griDatachecker.py - Change Detection
- **Purpose**: Tracks changes in GRI resources
- **Technology**: File hashing, Neo4j database
- **Functions**:
  - Calculates SHA-256 hashes of PDFs
  - Compares with existing records
  - Updates Neo4j database
  - Identifies new/updated/removed resources

### 3. auto_kg_builder.py - Knowledge Graph Builder
- **Purpose**: Creates knowledge graphs from PDFs
- **Technology**: LlamaIndex, Neo4j, FAISS
- **Features**:
  - PDF parsing with LlamaParse
  - Document chunking and metadata extraction
  - Knowledge graph creation
  - Vector, FAISS, and BM25 index generation
  - Resource management and cleanup

### 4. bm25_creator.py - BM25 Index Implementation
- **Purpose**: Implements BM25 ranking algorithm
- **Technology**: NumPy, Python collections
- **Features**:
  - Term frequency calculation
  - Document ranking
  - Index serialization

### 5. financial_agent.py - Query Engine
- **Purpose**: Processes user queries across knowledge graphs
- **Technology**: OpenAI, FAISS, Neo4j
- **Features**:
  - Knowledge graph selection
  - Multi-method retrieval
  - Result synthesis with LLM
  - Similarity scoring

### 6. main.py - FastAPI Service
- **Purpose**: Provides REST API endpoints
- **Endpoints**:
  - `/` - Health check
  - `/query` - Query the knowledge base
  - `/list_kgs` - List available knowledge graphs
  - `/debug` - System diagnostics

### 7. integration_workflow.py - Pipeline Orchestrator
- **Purpose**: Manages end-to-end workflow
- **Features**:
  - Automated pipeline execution
  - Error handling and recovery
  - Configurable execution modes
  - Progress logging

## Usage Guide

### Initial Setup and Data Loading
```bash
# First-time setup with full data load
python integration_workflow.py \
  --neo4j-password your_password \
  --init-neo4j \
  --max-downloads 50
```

### Regular Updates
```bash
# Check for updates and process new documents
python integration_workflow.py \
  --neo4j-password your_password \
  --max-downloads 10
```

### Manual Operations

#### Running Scraper Only
```bash
python gri3.py
```

#### Checking for Updates
```bash
python initialize_script.py \
  --password your_password \
  --csv gri_table_data_*.csv
```

#### Building Knowledge Graphs
```bash
python auto_kg_builder.py \
  --csv gri_resources_*.csv \
  --max-pdfs 10
```

### Starting the API Server
```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

## API Reference

### GET /
Health check endpoint

**Response**:
```json
{
  "message": "Agentic LLM System is running!",
  "status": "healthy",
  "loaded_knowledge_graphs": 10
}
```

### GET /query
Query the knowledge base

**Parameters**:
- `user_query` (string, required): The query text

**Response**:
```json
{
  "response": {
    "best_response": "The comprehensive answer...",
    "faiss": "FAISS-based response...",
    "vector_index": "Vector index response...",
    "bm25": "BM25-based response...",
    "graph_results": "Neo4j graph results...",
    "faiss_similarity_score": 0.85,
    "vector_index_similarity_score": 0.82,
    "bm25_similarity_score": 0.76,
    "graph_similarity_score": 0.79
  }
}
```

### GET /list_kgs
List all available knowledge graphs

**Response**:
```json
{
  "knowledge_graphs": {
    "GRI101FoundationNo1": {
      "title": "GRI 101: Foundation",
      "category": "GRIStandards",
      "has_vector_index": true,
      "has_faiss_index": true
    }
  }
}
```

### GET /debug
System diagnostics and debugging information

**Response**:
```json
{
  "debug_info": {
    "python_version": "3.9.0",
    "cwd": "/path/to/project",
    "kg_master_list_exists": true,
    "knowledge_graphs_count": 10,
    "faiss_available": true,
    "kg_indices_dir_exists": true,
    "kg_indices_files": ["GRI101.faiss", "GRI101_vector_index.pkl"]
  }
}
```

## Workflow Examples

### Example 1: Full Pipeline Execution
```bash
# Complete workflow from scraping to knowledge graph creation
python integration_workflow.py \
  --neo4j-password password123 \
  --max-downloads 20 \
  --max-kg-pdfs 10
```

### Example 2: Update Existing Resources
```bash
# Check for updates and process only changed documents
python integration_workflow.py \
  --neo4j-password password123 \
  --skip-scraping \
  --csv-path latest_gri_table_data.csv
```

### Example 3: Query via Python
```python
import requests

# Query the API
response = requests.get(
    "http://localhost:8000/query",
    params={"user_query": "What are the disclosure requirements for climate change in GRI 305?"}
)

# Extract the best response
answer = response.json()["response"]["best_response"]
print(answer)
```

## Troubleshooting

### Common Issues and Solutions

1. **Neo4j Connection Errors**
   ```
   neo4j.exceptions.ServiceUnavailable: Unable to connect to localhost:7687
   ```
   **Solution**:
   - Ensure Neo4j is running
   - Check port 7687 is accessible
   - Verify credentials in .env

2. **Selenium WebDriver Issues**
   ```
   selenium.common.exceptions.WebDriverException
   ```
   **Solution**:
   - Update Chrome: `sudo apt update && sudo apt upgrade google-chrome-stable`
   - Update chromedriver: `webdriver-manager update`
   - Check Chrome profile path in gri3.py

3. **FAISS Import Errors**
   ```
   ImportError: No module named 'faiss'
   ```
   **Solution**:
   ```bash
   pip install faiss-cpu
   # For GPU support:
   pip install faiss-gpu
   ```

4. **LlamaIndex Version Conflicts**
   ```
   AttributeError: 'PropertyGraphIndex' object has no attribute 'from_documents'
   ```
   **Solution**:
   - Check LlamaIndex version compatibility
   - Update dependencies: `pip install -U llama-index`

5. **PDF Processing Failures**
   ```
   ValueError: PDF file not found
   ```
   **Solution**:
   - Verify file paths in CSV
   - Check read permissions
   - Ensure PDFs downloaded successfully

### Log Files

The system generates several log files for debugging:

- `gri_scraper.log` - Web scraping activities
- `gri_kg_builder.log` - Knowledge graph creation
- `financial_agent.log` - Query processing
- `api.log` - API requests and responses
- `gri_workflow.log` - Overall workflow execution

### Debug Mode

Enable detailed logging:
```bash
python auto_kg_builder.py --debug
```

Check system status:
```bash
curl http://localhost:8000/debug
```


