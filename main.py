import logging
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