import logging
from fastapi import FastAPI, HTTPException
from fastapi import FastAPI, HTTPException
import os
from gri3 import scrape_gri_resource_table_and_download
from griDataChecker import GRIDataChecker
from auto_kg_builder import GRIKnowledgeGraphBuilder, GRIKnowledgeGraphManager
from load_kg import load_all_knowledge_graphs
from financial_agent import FinancialAgent, financial_agent

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("api.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger()

app = FastAPI()

@app.get("/")
async def home():
    # Log loaded knowledge graphs count
    kg_count = len(financial_agent.knowledge_graphs) if hasattr(financial_agent, 'knowledge_graphs') else 0
    return {
        "message": "Agentic LLM System is running!",
        "status": "healthy",
        "loaded_knowledge_graphs": kg_count
    }

@app.get("/list_kgs")
async def list_knowledge_graphs():
    """Endpoint to list all loaded knowledge graphs"""
    if not hasattr(financial_agent, 'knowledge_graphs'):
        raise HTTPException(status_code=500, detail="Financial agent not properly initialized")
        
    kg_info = {}
    for kg_id, kg_data in financial_agent.knowledge_graphs.items():
        has_vector = kg_data.get("vector_index") is not None
        has_faiss = kg_data.get("faiss_index") is not None
        
        kg_info[kg_id] = {
            "title": kg_data.get("title", "Unknown"),
            "category": kg_data.get("category", "Unknown"),
            "has_vector_index": has_vector,
            "has_faiss_index": has_faiss
        }
    
    return {"knowledge_graphs": kg_info}

@app.get("/query")
async def query(user_query: str):
    """Endpoint to query the financial agent"""
    if not user_query:
        raise HTTPException(status_code=400, detail="Query parameter cannot be empty")
        
    try:
        logger.info(f"Received query: {user_query}")
        response = financial_agent.generate_response(user_query)
        
        # Check if there was an error
        if isinstance(response, dict) and "error" in response:
            logger.error(f"Error in response: {response['error']}")
            raise HTTPException(status_code=500, detail=response["error"])
            
        return {"response": response}
    except Exception as e:
        logger.error(f"Error processing query: {e}")
        raise HTTPException(status_code=500, detail=f"Error processing query: {str(e)}")

# Add a debug endpoint
@app.get("/debug")
async def debug():
    """Returns system debug information"""
    import sys
    import os
    
    debug_info = {
        "python_version": sys.version,
        "cwd": os.getcwd(),
        "kg_master_list_exists": os.path.exists("gri_knowledge_graphs.pkl"),
        "knowledge_graphs_count": len(financial_agent.knowledge_graphs) if hasattr(financial_agent, 'knowledge_graphs') else 0,
    }
    
    # Check if we can import faiss
    try:
        import faiss
        debug_info["faiss_available"] = True
    except ImportError:
        debug_info["faiss_available"] = False
    
    # Check for KG files
    kg_indices_dir = "kg_indices"
    if os.path.exists(kg_indices_dir):
        debug_info["kg_indices_dir_exists"] = True
        debug_info["kg_indices_files"] = os.listdir(kg_indices_dir)
    else:
        debug_info["kg_indices_dir_exists"] = False
    
    return {"debug_info": debug_info}

@app.post("/scrape")
async def scrape_resources(max_downloads: int = 5):
    """Scrape GRI resources and return CSV path"""
    try:
        csv_path = scrape_gri_resource_table_and_download(max_downloads)
        if csv_path:
            return {"success": True, "csv_path": csv_path}
        else:
            raise HTTPException(status_code=500, detail="Scraping failed")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/update-neo4j")
async def update_neo4j(csv_path: str, neo4j_password: str, initialize: bool = False):
    """Update Neo4j database with data from CSV"""
    neo4j_uri = "bolt://localhost:7687"
    neo4j_user = "neo4j"
    
    try:
        checker = GRIDataChecker(neo4j_uri, neo4j_user, neo4j_password)
        if initialize:
            checker.load_data(csv_path)
        else:
            stats = checker.check_for_updates(csv_path)
        checker.close()
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/build-kg")
async def build_knowledge_graph(csv_path: str, max_pdfs: int = None):
    """Build knowledge graphs from CSV data"""
    try:
        # Run in a thread to avoid event loop issues
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as executor:
            future = executor.submit(
                _run_kg_builder, csv_path, max_pdfs
            )
            results = future.result()
        
        return {"success": True, "processed": len(results) if results else 0}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def _run_kg_builder(csv_path, max_pdfs):
    """Run KG builder in a separate thread"""
    manager = GRIKnowledgeGraphManager()
    try:
        results = manager.process_csv_updates(csv_path, max_pdfs=max_pdfs)
        return results
    finally:
        manager.close()

@app.post("/build-single-kg")
async def build_single_kg(pdf_path: str, title: str, category: str = "GRIStandards"):
    """Build knowledge graph for a single PDF"""
    try:
        # Run in a thread to avoid event loop issues
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as executor:
            future = executor.submit(
                _run_single_kg_builder, pdf_path, title, category
            )
            result = future.result()
        
        return {"success": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def _run_single_kg_builder(pdf_path, title, category):
    """Run single KG builder in a separate thread"""
    manager = GRIKnowledgeGraphManager()
    try:
        result = manager.create_knowledge_graph_for_pdf(pdf_path, title, category)
        return result
    finally:
        manager.close()

@app.post("/reload-agent")
async def reload_agent():
    """Reload knowledge graphs and reinitialize the agent"""
    try:
        global financial_agent
        knowledge_graphs = load_all_knowledge_graphs()
        financial_agent = FinancialAgent(knowledge_graphs)
        return {"success": True, "loaded_kgs": len(knowledge_graphs)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/delete-kg/{resource_title}")
async def delete_knowledge_graph(resource_title: str):
    """Delete a knowledge graph by resource title"""
    try:
        manager = GRIKnowledgeGraphManager()
        result = manager.delete_knowledge_graph(resource_title)
        manager.close()
        return {"success": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))