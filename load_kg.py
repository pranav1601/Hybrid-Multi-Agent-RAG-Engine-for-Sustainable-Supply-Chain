import os
import pickle
import glob
import faiss  # Add missing import
import logging
from datetime import datetime
from bm25_creator import BM25Index

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("kg_loader.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger()

def load_all_knowledge_graphs():
    """
    Load all knowledge graphs from the master list and/or individual files.
    Returns a dictionary of knowledge graphs with consistent structure.
    """
    # Initialize an empty dictionary to store all knowledge graphs
    all_knowledge_graphs = {}
    
    # 1. Load from master list if it exists
    master_list_file = "gri_knowledge_graphs.pkl"
    if os.path.exists(master_list_file):
        try:
            with open(master_list_file, "rb") as f:
                kg_list = pickle.load(f)
            
            logger.info(f"Found {len(kg_list)} knowledge graphs in master list")
            
            # Process each KG in the master list
            for kg in kg_list:
                kg_id = kg.get('kg_id')
                if not kg_id:
                    logger.warning(f"KG missing ID: {kg.get('title', 'unknown')}")
                    continue
                    
                # Only add if the necessary files exist
                vector_index_file = kg.get('vector_index_file', '')
                faiss_index_file = kg.get('faiss_index_file', '')
                metadata_file = kg.get('metadata_file', '')
                bm25_index_file = kg.get('bm25_index_file', '')
                
                if not os.path.exists(vector_index_file):
                    logger.warning(f"Vector index file not found for {kg_id}: {vector_index_file}")
                    continue
                    
                if not os.path.exists(faiss_index_file):
                    logger.warning(f"FAISS index file not found for {kg_id}: {faiss_index_file}")
                    continue
                    
                if not os.path.exists(metadata_file):
                    logger.warning(f"Metadata file not found for {kg_id}: {metadata_file}")
                    continue
                
                try:
                    # Load vector index
                    with open(vector_index_file, 'rb') as f:
                        vector_index = pickle.load(f)
                    
                    # Load FAISS index and metadata
                    faiss_index = faiss.read_index(faiss_index_file)
                    with open(metadata_file, 'rb') as f:
                        metadata = pickle.load(f)
                    
                    bm25_index = None
                    if bm25_index_file and os.path.exists(bm25_index_file):
                        try:
                            bm25_index = BM25Index.load(bm25_index_file)
                            logger.info(f"Loaded BM25 index for {kg_id}")
                        except Exception as e:
                            logger.error(f"Error loading BM25 index for {kg_id}: {e}")
                    
                    # Add to dictionary with consistent structure
                    all_knowledge_graphs[kg_id] = {
                        "vector_index": vector_index,
                        "faiss_index": (faiss_index, metadata),
                        "bm25_index": bm25_index,
                        "title": kg.get('title', ''),
                        "category": kg.get('category', '')
                    }
                    logger.info(f"Loaded KG: {kg.get('title')} (ID: {kg_id})")
                except Exception as e:
                    logger.error(f"Error loading KG {kg_id}: {e}")
        except Exception as e:
            logger.error(f"Error loading master list: {e}")
    
    # 2. Also scan the kg_indices directory for any files not in the master list
    indices_dir = "kg_indices"
    if os.path.exists(indices_dir):
        # Look for all FAISS index files
        faiss_files = glob.glob(os.path.join(indices_dir, "*.faiss"))
        for faiss_file in faiss_files:
            # Extract KG ID from filename
            basename = os.path.basename(faiss_file)
            kg_id = basename.split('.')[0]
            
            # Check if we already loaded this from the master list
            if kg_id in all_knowledge_graphs:
                continue
                
            # Check if corresponding files exist
            vector_file = os.path.join(indices_dir, f"{kg_id}_vector_index.pkl")
            metadata_file = os.path.join(indices_dir, f"{kg_id}_metadata.pkl")
            bm25_file = os.path.join(indices_dir, f"{kg_id}_bm25_index.pkl")
            
            if not os.path.exists(vector_file):
                logger.warning(f"Vector index file not found for {kg_id}: {vector_file}")
                continue
                
            if not os.path.exists(metadata_file):
                logger.warning(f"Metadata file not found for {kg_id}: {metadata_file}")
                continue
            
            try:
                # Load vector index
                with open(vector_file, 'rb') as f:
                    vector_index = pickle.load(f)
                
                # Load FAISS index and metadata
                faiss_index = faiss.read_index(faiss_file)
                with open(metadata_file, 'rb') as f:
                    metadata = pickle.load(f)
                
                bm25_index = None
                if os.path.exists(bm25_file):
                    try:
                        bm25_index = BM25Index.load(bm25_file)
                        logger.info(f"Loaded BM25 index for {kg_id} from individual file")
                    except Exception as e:
                        logger.error(f"Error loading BM25 index from file for {kg_id}: {e}")
                
                # Add to dictionary with consistent structure
                all_knowledge_graphs[kg_id] = {
                    "vector_index": vector_index,
                    "faiss_index": (faiss_index, metadata),
                    "bm25_index": bm25_index,
                    "title": kg_id.replace("GRI_", ""),  # Try to extract a meaningful title
                    "category": "Unknown"  # Default category
                }
                logger.info(f"Loaded KG: {kg_id} from individual files")
            except Exception as e:
                logger.error(f"Error loading KG {kg_id} from files: {e}")
    
    logger.info(f"Total knowledge graphs loaded: {len(all_knowledge_graphs)}")
    return all_knowledge_graphs