import logging
import os
import subprocess
from fastapi import FastAPI, HTTPException
from financial_agent import financial_agent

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

@app.post("/scrape")
async def scrape_gri(max_downloads: int = 5):
    """Endpoint to scrape GRI resources"""
    try:
        logger.info(f"Starting GRI scraping with max_downloads={max_downloads}")
        
        # Import and run the scraper
        import gri3
        success = gri3.scrape_gri_resource_table_and_download(max_downloads=max_downloads)
        
        if success:
            # Find the generated CSV file
            import glob
            csv_files = glob.glob("gri_resources_*.csv")
            if csv_files:
                latest_csv = max(csv_files, key=os.path.getctime)
                return {"status": "success", "csv_path": latest_csv}
            else:
                raise HTTPException(status_code=500, detail="Scraping completed but no CSV file found")
        else:
            raise HTTPException(status_code=500, detail="Scraping failed")
            
    except Exception as e:
        logger.error(f"Error in scraping: {e}")
        raise HTTPException(status_code=500, detail=f"Scraping error: {str(e)}")

@app.post("/update-neo4j")
async def update_neo4j(csv_path: str, neo4j_password: str, initialize: bool = False):
    """Endpoint to update Neo4j database"""
    try:
        logger.info(f"Updating Neo4j with CSV: {csv_path}")
        
        if not os.path.exists(csv_path):
            raise HTTPException(status_code=400, detail=f"CSV file not found: {csv_path}")
        
        # Run the GRI data checker
        cmd = [
            "python", "initialize_script.py",
            "--password", neo4j_password,
            "--csv", csv_path
        ]
        
        if initialize:
            cmd.append("--init")
            
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            return {"status": "success", "message": "Neo4j updated successfully"}
        else:
            raise HTTPException(status_code=500, detail=f"Neo4j update failed: {result.stderr}")
            
    except Exception as e:
        logger.error(f"Error updating Neo4j: {e}")
        print(e)
        raise HTTPException(status_code=500, detail=f"Neo4j update error: {str(e)}")

@app.post("/build-kg")
async def build_knowledge_graphs(csv_path: str, max_pdfs: int = 5):
    """Endpoint to build knowledge graphs with better error handling"""
    try:
        logger.info(f"Building knowledge graphs from {csv_path} with max_pdfs={max_pdfs}")
        
        if not os.path.exists(csv_path):
            raise HTTPException(status_code=400, detail=f"CSV file not found: {csv_path}")
        
        # Import and run the KG builder
        from auto_kg_builder import GRIKnowledgeGraphManager
        
        manager = GRIKnowledgeGraphManager()
        try:
            results = manager.process_csv_updates(csv_path, max_pdfs=max_pdfs)
            logger.info(f"KG building completed: {results}")
            return {"success": True, "message": "Knowledge graphs built successfully", "results": results}
        except Exception as kg_error:
            logger.error(f"KG building failed: {kg_error}")
            logger.error(f"KG building traceback:", exc_info=True)
            raise HTTPException(status_code=500, detail=f"KG building failed: {str(kg_error)}")
        finally:
            manager.close()
            
    except HTTPException:
        raise  # Re-raise HTTP exceptions
    except Exception as e:
        logger.error(f"Unexpected error in build-kg endpoint: {e}")
        logger.error(f"Full traceback:", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")

@app.post("/reload-agent")
async def reload_agent():
    """Endpoint to reload the financial agent with new knowledge graphs"""
    try:
        logger.info("Reloading financial agent with new knowledge graphs")
        
        # Reload the knowledge graphs
        from load_kg import load_all_knowledge_graphs
        new_kgs = load_all_knowledge_graphs()
        
        if new_kgs:
            # Update the global financial agent
            global financial_agent
            from financial_agent import FinancialAgent
            financial_agent = FinancialAgent(new_kgs)
            
            return {
                "status": "success", 
                "message": f"Agent reloaded with {len(new_kgs)} knowledge graphs"
            }
        else:
            raise HTTPException(status_code=500, detail="No knowledge graphs found to load")
            
    except Exception as e:
        logger.error(f"Error reloading agent: {e}")
        raise HTTPException(status_code=500, detail=f"Agent reload error: {str(e)}")

@app.get("/test-neo4j")
async def test_neo4j():
    """Test Neo4j connection"""
    try:
        from neo4j import GraphDatabase
        
        # Test connection
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI") or "bolt://neo4j:7687",
            auth=(os.getenv("NEO4J_USER") or "neo4j", os.environ["NEO4J_PASSWORD"])
        )
        
        with driver.session() as session:
            result = session.run("RETURN 'Hello Neo4j!' as message")
            record = result.single()
            message = record["message"] if record else "No response"
        
        driver.close()
        
        return {
            "neo4j_status": "✅ Connected",
            "message": message
        }
    except Exception as e:
        return {
            "neo4j_status": "❌ Error",
            "error": str(e)
        }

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