import asyncio
import argparse
import logging
import os
import pickle
import faiss
import numpy as np
from datetime import datetime
from neo4j import GraphDatabase
from dotenv import load_dotenv
from llama_cloud_services import LlamaParse
from llama_index.core.schema import Document
from llama_index.graph_stores.neo4j import Neo4jPGStore
from llama_index.core.indices.property_graph import ImplicitPathExtractor, SimpleLLMPathExtractor
from llama_index.core import PropertyGraphIndex, VectorStoreIndex, Settings
from llama_index.llms.openai import OpenAI
from llama_index.embeddings.openai import OpenAIEmbedding
from bm25_creator import BM25Index

# Load environment variables
load_dotenv()

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("gri_kg_builder.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger()

# Neo4j Connection Details
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")

# Initialize LLM and embedding models
llm = OpenAI(model="gpt-4o")
embed_model = OpenAIEmbedding(model="text-embedding-3-small")
Settings.llm = llm
Settings.embed_model = embed_model

class GRIKnowledgeGraphBuilder:
    def __init__(self, pdf_path, resource_title, category="GRIStandards"):
        """
        Initialize the knowledge graph builder for GRI resources.
        
        Args:
            pdf_path (str): Path to the PDF file
            resource_title (str): Title of the resource (used for naming the KG)
            category (str): Category of the resource (default: GRIStandards)
        """
        self.pdf_path = pdf_path
        self.resource_title = resource_title
        self.category = category
        
        # Create a safe identifier for files based on the resource title
        self.kg_id = ''.join(e for e in resource_title if e.isalnum())
        
        # Set up Neo4j graph store
        try:
            # Try with scope parameter (newer versions of LlamaIndex)
            self.graph_store = Neo4jPGStore(
                username=NEO4J_USER, 
                password=NEO4J_PASSWORD, 
                url=NEO4J_URI,
                scope=f"GRI_{self.kg_id}"  # Use scoped graph to separate different resources
            )
        except Exception as e:
            logger.warning(f"Neo4j connection with scope parameter failed: {e}")
            # Fallback to without scope parameter (older versions)
            try:
                self.graph_store = Neo4jPGStore(
                    username=NEO4J_USER, 
                    password=NEO4J_PASSWORD, 
                    url=NEO4J_URI
                )
                logger.info(f"Connected to Neo4j without scope parameter")
            except Exception as e2:
                logger.error(f"Neo4j connection failed: {e2}")
                raise
        self.output_dir = "kg_indices"
        # Initialize indices
        self.vector_index = None
        self.faiss_index = None
        self.bm25_index = None
        self.bm25_index_file = os.path.join(self.output_dir, f"GRI_{self.kg_id}_bm25_index.pkl")
        self.embedding_dim = 1536  # OpenAI embedding dimension
        
        # Set file paths for storing indices
        
        os.makedirs(self.output_dir, exist_ok=True)
        self.index_file = os.path.join(self.output_dir, f"GRI_{self.kg_id}.faiss")
        self.vector_index_file = os.path.join(self.output_dir, f"GRI_{self.kg_id}_vector_index.pkl")
        self.metadata_file = os.path.join(self.output_dir, f"GRI_{self.kg_id}_metadata.pkl")
        
    def parse_pdf_with_new_loop(self):
        """Non-async wrapper for parse_pdf to handle event loop properly"""
        try:
            logger.info(f"Parsing PDF: {self.pdf_path}")
            # Create a new event loop for LlamaParse
            import asyncio
            
            async def _parse_pdf():
                parser = LlamaParse(result_type="markdown")
                return await parser.aload_data([self.pdf_path])
            
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(_parse_pdf())
                logger.info(f"Successfully parsed PDF into {len(result)} documents")
                return result
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Error parsing PDF: {e}")
            raise

    async def parse_pdf(self):
        """Extracts structured knowledge from a PDF using LlamaParse."""
        logger.info(f"Parsing PDF: {self.pdf_path}")
        try:
            parser = LlamaParse(result_type="markdown")
            docs = await parser.aload_data([self.pdf_path])
            logger.info(f"Successfully parsed PDF into {len(docs)} documents")
            return docs
        except Exception as e:
            logger.error(f"Error parsing PDF: {e}")
            raise

    def split_documents(self, docs):
        """Splits documents into smaller sections for better KG creation."""
        logger.info("Splitting documents into smaller sections")
        sub_docs = []
        for doc in docs:
            doc_chunks = doc.text.split("\n---\n")
            for i, doc_chunk in enumerate(doc_chunks):
                sub_doc = Document(
                    text=doc_chunk, 
                    metadata={
                        "page_number": i + 1, 
                        "resource_title": self.resource_title,
                        "category": self.category,
                        "filename": os.path.basename(self.pdf_path)
                    }
                )
                sub_docs.append(sub_doc)
        
        logger.info(f"Created {len(sub_docs)} document chunks")
        return sub_docs

    def create_knowledge_graph(self, sub_docs):
        """Creates a knowledge graph in Neo4j using PropertyGraphIndex."""
        logger.info(f"Creating knowledge graph for {self.resource_title}")
        try:
            # Add resource metadata as a property to each document
            for doc in sub_docs:
                doc.metadata["resource_id"] = self.kg_id
                doc.metadata["resource_title"] = self.resource_title
            
            # Try to create the knowledge graph
            try:
                index = PropertyGraphIndex.from_documents(
                    sub_docs,
                    embed_model=embed_model,
                    kg_extractors=[
                        ImplicitPathExtractor(),
                        SimpleLLMPathExtractor(),
                    ],
                    property_graph_store=self.graph_store,
                    show_progress=True,
                )
                logger.info(f"Successfully created knowledge graph in Neo4j")
                return index
            except Exception as e:
                # If we get parameter error, try with different parameter names
                if "unexpected keyword argument" in str(e).lower() or "unexpected config" in str(e).lower():
                    logger.warning(f"Error with standard parameters: {e}. Trying alternative parameters.")
                    # Try with different parameter variations based on LlamaIndex version
                    try:
                        index = PropertyGraphIndex.from_documents(
                            sub_docs,
                            embed_model=embed_model,
                            extractors=[  # Some versions use 'extractors' instead of 'kg_extractors'
                                ImplicitPathExtractor(),
                                SimpleLLMPathExtractor(),
                            ],
                            graph_store=self.graph_store,  # Some versions use 'graph_store' instead of 'property_graph_store'
                            show_progress=True,
                        )
                        logger.info(f"Successfully created knowledge graph with alternative parameters")
                        return index
                    except Exception as e2:
                        logger.error(f"Alternative parameters also failed: {e2}")
                        raise
                else:
                    raise
                    
        except Exception as e:
            logger.error(f"Error creating knowledge graph: {e}")
            raise

    def create_vector_index(self, sub_docs):
        """Creates a VectorStoreIndex for similarity-based retrieval."""
        logger.info("Creating vector index")
        try:
            self.vector_index = VectorStoreIndex.from_documents(sub_docs, embed_model=embed_model)
            
            # Save vector index
            with open(self.vector_index_file, "wb") as f:
                pickle.dump(self.vector_index, f)
                
            logger.info(f"Vector index saved to {self.vector_index_file}")
            return self.vector_index
        except Exception as e:
            logger.error(f"Error creating vector index: {e}")
            raise

    def create_faiss_index(self, sub_docs):
        """Creates a FAISS index from document embeddings."""
        logger.info("Creating FAISS index")
        try:
            # Generate embeddings for all documents
            embeddings = []
            for doc in sub_docs:
                embedding = embed_model.get_text_embedding(doc.text)
                embeddings.append(embedding)
            
            embeddings_array = np.array(embeddings).astype("float32")
            
            # Create and save FAISS index
            self.faiss_index = faiss.IndexFlatL2(self.embedding_dim)
            self.faiss_index.add(embeddings_array)
            faiss.write_index(self.faiss_index, self.index_file)
            
            # Store metadata
            with open(self.metadata_file, "wb") as f:
                pickle.dump(sub_docs, f)
                
            logger.info(f"FAISS index saved to {self.index_file}")
            logger.info(f"Metadata saved to {self.metadata_file}")
        except Exception as e:
            logger.error(f"Error creating FAISS index: {e}")
            raise
    

    def create_bm25_index(self, sub_docs):
        """Creates a BM25 index for exact term matching."""
        logger.info("Creating BM25 index")
        try:
            # Initialize the BM25 index
            self.bm25_index = BM25Index()
            
            # Add each document to the index
            for i, doc in enumerate(sub_docs):
                self.bm25_index.add_document(i, doc.text)
            
            # Build the index
            self.bm25_index.build_index()
            
            # Save the index
            self.bm25_index.save(self.bm25_index_file)
            
            logger.info(f"BM25 index saved to {self.bm25_index_file}")
        except Exception as e:
            logger.error(f"Error creating BM25 index: {e}")
            raise


    def process_document(self):
        """Full pipeline: parse, structure, insert into Neo4j, and create indices."""
        logger.info(f"Starting knowledge graph creation process for {self.resource_title}")
        try:
            # Parse the PDF using the non-async wrapper
            docs = self.parse_pdf_with_new_loop()
            
            # Split into smaller chunks
            sub_docs = self.split_documents(docs)
            
            # Create knowledge graph in Neo4j
            self.create_knowledge_graph(sub_docs)
            
            # Create vector index
            self.create_vector_index(sub_docs)
            
            # Create FAISS index
            self.create_faiss_index(sub_docs)

            self.create_bm25_index(sub_docs)
            
            logger.info(f"Successfully created knowledge graph and indices for {self.resource_title}")
            
            # Register the knowledge graph in a master list
            self.register_knowledge_graph()
            
            return True
        except Exception as e:
            logger.error(f"Error processing document: {e}")
            return False
    
    def register_knowledge_graph(self):
        """Register this knowledge graph in a master list for future querying."""
        master_list_file = "gri_knowledge_graphs.pkl"
        
        # Create entry for this knowledge graph
        kg_entry = {
            "title": self.resource_title,
            "category": self.category,
            "pdf_path": self.pdf_path,
            "vector_index_file": self.vector_index_file,
            "faiss_index_file": self.index_file,
            "metadata_file": self.metadata_file,
            "bm25_index_file": self.bm25_index_file,
            "created_at": datetime.now().isoformat(),
            "kg_id": self.kg_id
        }
        
        # Load existing list or create new one
        try:
            if os.path.exists(master_list_file):
                with open(master_list_file, "rb") as f:
                    kg_list = pickle.load(f)
            else:
                kg_list = []
                
            # Add or update this KG entry
            for i, entry in enumerate(kg_list):
                if entry["kg_id"] == self.kg_id:
                    kg_list[i] = kg_entry
                    logger.info(f"Updated existing knowledge graph entry for {self.resource_title}")
                    break
            else:
                kg_list.append(kg_entry)
                logger.info(f"Added new knowledge graph entry for {self.resource_title}")
            
            # Save updated list
            with open(master_list_file, "wb") as f:
                pickle.dump(kg_list, f)
                
            logger.info(f"Master knowledge graph list updated with {self.resource_title}")
        except Exception as e:
            logger.error(f"Error registering knowledge graph: {e}")


class GRIKnowledgeGraphManager:
    def __init__(self):
        """Initialize the knowledge graph manager."""
        self.driver = GraphDatabase.driver(
            NEO4J_URI, 
            auth=(NEO4J_USER, NEO4J_PASSWORD)
        )
        self.master_list_file = "gri_knowledge_graphs.pkl"
    
    def close(self):
        """Close the Neo4j connection."""
        self.driver.close()
        
    def delete_knowledge_graph(self, resource_title):
        """
        Delete a knowledge graph and its associated indices when a resource is removed.
        
        Args:
            resource_title (str): Title of the resource to be deleted
        """
        logger.info(f"Deleting knowledge graph for resource: {resource_title}")
        
        try:
            # Create a safe identifier based on the resource title
            kg_id = ''.join(e for e in resource_title if e.isalnum())
            
            # 1. Delete the Neo4j graph data
            with self.driver.session() as session:
                # Try different approaches based on how the graph is structured
                try:
                    # First attempt: delete by resource_id property
                    query = """
                    MATCH (n)
                    WHERE n.resource_id = $resource_id
                    DETACH DELETE n
                    """
                    session.run(query, {"resource_id": kg_id})
                    logger.info(f"Deleted Neo4j nodes with resource_id = {kg_id}")
                except Exception as e1:
                    logger.warning(f"First deletion approach failed: {e1}")
                    try:
                        # Second attempt: delete by resource_title property
                        query = """
                        MATCH (n)
                        WHERE n.resource_title = $resource_title
                        DETACH DELETE n
                        """
                        session.run(query, {"resource_title": resource_title})
                        logger.info(f"Deleted Neo4j nodes with resource_title = {resource_title}")
                    except Exception as e2:
                        logger.warning(f"Second deletion approach failed: {e2}")
                        # If all else fails, log the issue but continue with file deletion
                        logger.error("Could not delete Neo4j data, but will continue with file cleanup")
            
            # 2. Delete the index files
            output_dir = "kg_indices"
            files_to_delete = [
                os.path.join(output_dir, f"GRI_{kg_id}.faiss"),
                os.path.join(output_dir, f"GRI_{kg_id}_vector_index.pkl"),
                os.path.join(output_dir, f"GRI_{kg_id}_metadata.pkl")
            ]
            
            for file_path in files_to_delete:
                if os.path.exists(file_path):
                    os.remove(file_path)
                    logger.info(f"Deleted index file: {file_path}")
            
            # 3. Remove from master list
            if os.path.exists(self.master_list_file):
                with open(self.master_list_file, "rb") as f:
                    kg_list = pickle.load(f)
                
                # Filter out the deleted KG
                kg_list = [kg for kg in kg_list if kg["kg_id"] != kg_id]
                
                # Save updated list
                with open(self.master_list_file, "wb") as f:
                    pickle.dump(kg_list, f)
                
                logger.info(f"Removed {resource_title} from master knowledge graph list")
            
            return True
            
        except Exception as e:
            logger.error(f"Error deleting knowledge graph for {resource_title}: {e}")
            return False
    
    def process_csv_updates(self, csv_path, max_pdfs=None, sync_with_neo4j=True):
        """
        Process GRI resource updates from a CSV file.
        
        Args:
            csv_path (str): Path to the CSV file containing GRI resources
            max_pdfs (int, optional): Maximum number of PDFs to process
            sync_with_neo4j (bool): Whether to sync KGs with Neo4j resource tracking
        """
        import pandas as pd
        
        logger.info(f"Processing updates from CSV: {csv_path}")
        
        try:
            # Read CSV file
            df = pd.read_csv(csv_path, keep_default_na=False)
            df = df.fillna('')
            
            # Extract relevant columns
            if 'File resource' not in df.columns:
                logger.error(f"CSV does not contain 'File resource' column")
                return False
                
            # Get current titles from the CSV
            current_titles = set(df['File resource'].tolist())
            
            # If syncing with Neo4j, handle deleted resources
            if sync_with_neo4j and os.path.exists(self.master_list_file):
                # Load existing knowledge graph list
                with open(self.master_list_file, "rb") as f:
                    kg_list = pickle.load(f)
                
                # Find knowledge graphs for resources that are no longer in the CSV
                deleted_kgs = [kg for kg in kg_list if kg["title"] not in current_titles]
                
                # Delete each removed knowledge graph
                for kg in deleted_kgs:
                    logger.info(f"Resource no longer in CSV: {kg['title']}")
                    self.delete_knowledge_graph(kg["title"])
                    
                logger.info(f"Removed {len(deleted_kgs)} knowledge graphs for deleted resources")
            
            # Filter to only process PDFs with actual download paths
            df_with_downloads = df[df['Downloaded_File_Path'].str.strip() != '']
            
            if max_pdfs:
                df_with_downloads = df_with_downloads.head(max_pdfs)
                
            logger.info(f"Found {len(df_with_downloads)} resources with downloaded PDFs")
            
            # Process each PDF sequentially (instead of async) to avoid event loop issues
            results = []
            for _, row in df_with_downloads.iterrows():
                title = row.get('File resource', '')
                file_path = row.get('Downloaded_File_Path', '')
                category = row.get('Category', 'GRIStandards')
                
                # Check if file exists
                if os.path.exists(file_path):
                    logger.info(f"Processing PDF: {title} at {file_path}")
                    
                    # Create a builder for this PDF
                    kg_builder = GRIKnowledgeGraphBuilder(
                        pdf_path=file_path,
                        resource_title=title,
                        category=category
                    )
                    
                    try:
                        # Call the process_document method without awaiting it
                        # It's been modified to handle its own async operations
                        result = kg_builder.process_document()
                        results.append(result)
                        logger.info(f"Completed processing PDF: {title}")
                    except Exception as e:
                        logger.error(f"Error processing PDF {title}: {e}")
                        results.append(False)
                else:
                    logger.warning(f"File not found: {file_path}")
            
            return results
                
        except Exception as e:
            logger.error(f"Error processing CSV updates: {e}")
            return False
        
    def create_knowledge_graph_for_pdf(self, pdf_path, title, category="GRIStandards"):
        """
        Create a knowledge graph for a single PDF file.
        
        Args:
            pdf_path (str): Path to the PDF file
            title (str): Title of the resource
            category (str): Category of the resource
        """
        logger.info(f"Creating knowledge graph for single PDF: {pdf_path}")
        
        try:
            kg_builder = GRIKnowledgeGraphBuilder(
                pdf_path=pdf_path,
                resource_title=title,
                category=category
            )
            
            # Call the non-async version directly
            result = kg_builder.process_document()
            return result
        except Exception as e:
            logger.error(f"Error creating knowledge graph: {e}")
            return False


def main():
    """Main function to run the GRI Knowledge Graph Builder."""
    parser = argparse.ArgumentParser(description='Create Knowledge Graphs from GRI resources')
    parser.add_argument('--csv', help='Path to CSV file with GRI resources')
    parser.add_argument('--pdf', help='Path to a single PDF file to process')
    parser.add_argument('--title', help='Title for the single PDF')
    parser.add_argument('--category', default='GRIStandards', help='Category for the PDF')
    parser.add_argument('--max-pdfs', type=int, help='Maximum number of PDFs to process from CSV')
    parser.add_argument('--delete-resource', help='Delete knowledge graph for a specific resource title')
    parser.add_argument('--no-sync', action='store_true', help='Do not sync knowledge graphs with CSV (keep deleted resources)')
    parser.add_argument('--debug', action='store_true', help='Enable debug mode with more detailed logging')
    
    args = parser.parse_args()
    
    # Set debug mode if requested
    if args.debug:
        logger.setLevel(logging.DEBUG)
        logger.info("Debug mode enabled")
    
    # Initialize the manager
    manager = GRIKnowledgeGraphManager()
    
    try:
        if args.delete_resource:
            logger.info(f"Deleting knowledge graph for resource: {args.delete_resource}")
            result = manager.delete_knowledge_graph(args.delete_resource)
            if result:
                logger.info(f"Successfully deleted knowledge graph for {args.delete_resource}")
            else:
                logger.error(f"Failed to delete knowledge graph for {args.delete_resource}")
                
        elif args.csv:
            logger.info(f"Processing CSV file: {args.csv}")
            result = manager.process_csv_updates(
                csv_path=args.csv, 
                max_pdfs=args.max_pdfs,
                sync_with_neo4j=not args.no_sync
            )
            if result:
                logger.info("Successfully processed CSV updates")
            else:
                logger.error("Failed to process CSV updates")
                
        elif args.pdf and args.title:
            logger.info(f"Processing single PDF: {args.pdf}")
            result = manager.create_knowledge_graph_for_pdf(
                pdf_path=args.pdf,
                title=args.title,
                category=args.category
            )
            if result:
                logger.info(f"Successfully created knowledge graph for {args.pdf}")
            else:
                logger.error(f"Failed to create knowledge graph for {args.pdf}")
                
        else:
            logger.error("No input provided. Use --csv, --pdf and --title, or --delete-resource")
            
    except Exception as e:
        logger.error(f"Error in main function: {e}", exc_info=True)  # Added exc_info for full traceback
    finally:
        manager.close()


if __name__ == "__main__":
    main()