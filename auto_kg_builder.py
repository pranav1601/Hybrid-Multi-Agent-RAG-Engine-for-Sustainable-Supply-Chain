import asyncio
import argparse
import logging
import os
import pickle
import faiss
import numpy as np
import json
import base64
from datetime import datetime
from neo4j import GraphDatabase
from dotenv import load_dotenv
from llama_cloud_services import LlamaParse
from llama_index.core.schema import Document, ImageDocument
from llama_index.graph_stores.neo4j import Neo4jPGStore
from llama_index.core.indices.property_graph import ImplicitPathExtractor, SimpleLLMPathExtractor
from llama_index.core import PropertyGraphIndex, VectorStoreIndex, Settings
from llama_index.llms.openai import OpenAI
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.multi_modal_llms.openai import OpenAIMultiModal
from bm25_creator import BM25Index
import time
import fitz  # PyMuPDF

from llama_index.core import Settings

# set your desired chunk size & overlap
Settings.chunk_size = 4096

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
llm = OpenAI(model="gpt-3.5-turbo")
embed_model = OpenAIEmbedding(model="text-embedding-3-small")
vision_llm = OpenAIMultiModal(model="gpt-4o")
Settings.llm = llm
Settings.embed_model = embed_model


class AttributeRelationshipExtractor:
    """Custom extractor for entity-attribute relationships."""
    
    def extract(self, documents):
        """Extract relationships between entities and their attributes."""
        from llama_index.core.schema import TextNode, NodeRelationship, ObjectType
        
        relationships = []
        for doc in documents:
            # Get attributes from metadata
            attributes = doc.metadata.get("attributes", "").split(",")
            attributes = [attr.strip() for attr in attributes if attr.strip()]
            
            if attributes:
                # Create explicit relationships for each attribute
                for attribute in attributes:
                    source_node = TextNode(
                        text=doc.text,
                        id_=str(hash(doc.text))[:10]
                    )
                    
                    target_node = TextNode(
                        text=f"Attribute: {attribute}",
                        id_=str(hash(f"Attribute: {attribute}"))[:10]
                    )
                    
                    # Create relationship
                    source_node.relationships[NodeRelationship.HAS_ATTRIBUTE] = target_node
                    relationships.append({
                        "source": source_node,
                        "target": target_node,
                        "relationship": "HAS_ATTRIBUTE"
                    })
        
        return relationships

    async def acall(self, documents):
        """Async version of extract method."""
        return self.extract(documents)


class GRIKnowledgeGraphBuilder:
    def __init__(self, pdf_path, resource_title, category="GRIStandards"):
        """Initialize the knowledge graph builder for GRI resources."""
        self.pdf_path = pdf_path
        self.resource_title = resource_title
        self.category = category
        
        # Create a safe identifier for files based on the resource title
        self.kg_id = ''.join(e for e in resource_title if e.isalnum())
        
        # Set up Neo4j graph store
        try:
            self.graph_store = Neo4jPGStore(
                username=NEO4J_USER, 
                password=NEO4J_PASSWORD, 
                url=NEO4J_URI,
                scope=f"GRI_{self.kg_id}"
            )
        except Exception as e:
            logger.warning(f"Neo4j connection with scope parameter failed: {e}")
            # Fallback to without scope parameter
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
        
        # Initialize Neo4j driver
        self.driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    
    def parse_pdf_with_new_loop(self):
        """Non-async wrapper for parse_pdf to handle event loop properly"""
        try:
            logger.info(f"Parsing PDF: {self.pdf_path}")
            
            # Check if there's a running event loop
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # If we're in a running event loop, use run_coroutine_threadsafe
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor() as executor:
                        future = executor.submit(self._parse_in_thread)
                        return future.result()
                else:
                    # No running event loop, create a new one
                    return self._run_in_new_loop()
            except RuntimeError:
                # No event loop exists, create a new one
                return self._run_in_new_loop()
                
        except Exception as e:
            logger.error(f"Error parsing PDF: {e}")
            raise
            
    def _parse_in_thread(self):
        """Run parsing in a separate thread with its own event loop"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(self._parse_pdf())
        finally:
            loop.close()

    def _run_in_new_loop(self):
        """Create a new event loop to run the parsing"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(self._parse_pdf())
        finally:
            loop.close()
            
    async def _parse_pdf(self):
        """Async function to parse the PDF"""
        parser = LlamaParse(result_type="markdown")
        return await parser.aload_data([self.pdf_path])

    def process_visual_pages(self):
        """Simple visual page processing"""
        visual_docs = []
        
        try:
            # Detect pages with visual content
            doc = fitz.open(self.pdf_path)
            visual_pages = set()
            
            for page_index in range(len(doc)):
                page = doc[page_index]
                graph_rects = page.cluster_drawings()
                if graph_rects:
                    visual_pages.add(page_index)
            
            logger.info(f"Found {len(visual_pages)} pages with visual content")
            
            # Analyze each visual page
            for page_num in visual_pages:
                page = doc[page_num]
                # Convert page to image
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                img_data = pix.tobytes("png")
                img_base64 = base64.b64encode(img_data).decode('utf-8')
                
                # Analyze with vision model
                prompt = f"Analyze this page. Extract information from any charts, graphs, or visual elements. Along with the analysis summarize the information in the charts, graphs, or visual elements as well."
                
                from llama_index.core.schema import ImageDocument
                image_doc = ImageDocument(image=img_base64)
                
                response = vision_llm.complete(
                    prompt=prompt,
                    image_documents=[image_doc]
                )
                
                # Create document from analysis
                visual_doc = Document(
                    text=f"Visual Analysis of Page {page_num + 1}: {response.text}",
                    metadata={
                        "page_number": page_num + 1,
                        "resource_title": self.resource_title,
                        "category": self.category,
                        "content_type": "visual_analysis"
                    }
                )
                visual_docs.append(visual_doc)
            
            doc.close()
            logger.info(f"Processed {len(visual_docs)} visual pages")
            
        except Exception as e:
            logger.error(f"Error processing visual pages: {e}")
        
        return visual_docs
    
    def semantic_chunk_documents(self, docs):
        """Split documents into meaningful semantic units that preserve entity-attribute relationships."""
        semantic_chunks = []
        
        for doc in docs:
            chunking_prompt = f"""
            Analyze this document and identify natural breakpoints where the text transitions between:
            1. Different GRI standards or requirements
            2. Different sections of the same standard
            3. Different topics or themes
            
            Return ONLY a valid JSON object without any additional text or explanation. The JSON should have this exact structure:
            {{
                "breakpoints": [
                    {{
                        "position": 500,
                        "topic": "Introduction",
                        "attributes": ["overview", "scope"]
                    }},
                    {{
                        "position": 1200,
                        "topic": "Requirements",
                        "attributes": ["disclosure", "reporting"]
                    }}
                ]
            }}
            
            Each position should be the character index where a new section begins.
            Only return the JSON object, nothing else.
            
            Text (first 3000 characters for analysis): {doc.text[:3000]}
            """
            
            try:
                response = llm.complete(chunking_prompt).text.strip()
                logger.debug(f"Raw chunking response: {response}")
                
                # Try to extract JSON from the response
                try:
                    # First try direct JSON parsing
                    breakpoints_data = json.loads(response)
                except json.JSONDecodeError:
                    # If that fails, try to find JSON in the response
                    import re
                    json_match = re.search(r'\{[\s\S]*\}', response)
                    if json_match:
                        json_str = json_match.group(0)
                        try:
                            breakpoints_data = json.loads(json_str)
                        except json.JSONDecodeError:
                            logger.error(f"Could not parse extracted JSON: {json_str}")
                            breakpoints_data = {"breakpoints": []}
                    else:
                        logger.error(f"No JSON found in response: {response}")
                        breakpoints_data = {"breakpoints": []}
                
                breakpoints = breakpoints_data.get("breakpoints", [])
                
                # Split document at the identified breakpoints
                text = doc.text
                chunk_start = 0
                
                for i, bp in enumerate(breakpoints):
                    chunk_end = bp["position"] if i < len(breakpoints) - 1 else len(text)
                    chunk_text = text[chunk_start:chunk_end].strip()
                    
                    if chunk_text:
                        # Create enhanced metadata for the chunk
                        chunk_metadata = {
                            "page_number": doc.metadata.get("page_number", 0),
                            "chunk_number": i,
                            "resource_title": self.resource_title,
                            "category": self.category,
                            "filename": os.path.basename(self.pdf_path),
                            "topic": bp.get("topic", "Unknown"),
                            "attributes": bp.get("attributes", [])
                        }
                        
                        semantic_chunks.append(Document(
                            text=chunk_text,
                            metadata=chunk_metadata
                        ))
                    
                    chunk_start = chunk_end
                
                # Add remaining text as final chunk
                if chunk_start < len(text):
                    remaining_text = text[chunk_start:].strip()
                    if remaining_text:
                        semantic_chunks.append(Document(
                            text=remaining_text,
                            metadata={
                                "page_number": doc.metadata.get("page_number", 0),
                                "chunk_number": len(breakpoints),
                                "resource_title": self.resource_title,
                                "category": self.category,
                                "filename": os.path.basename(self.pdf_path),
                                "topic": "Various",
                                "attributes": []
                            }
                        ))
                        
            except Exception as e:
                logger.error(f"Error in semantic chunking: {e}")
                # Fallback to paragraph-based chunking
                paragraphs = [p for p in doc.text.split("\n\n") if p.strip()]
                for i, para in enumerate(paragraphs):
                    semantic_chunks.append(Document(
                        text=para,
                        metadata={
                            "page_number": doc.metadata.get("page_number", 0),
                            "chunk_number": i,
                            "resource_title": self.resource_title,
                            "category": self.category,
                            "filename": os.path.basename(self.pdf_path)
                        }
                    ))
        
        return semantic_chunks
    
    def preprocess_text_for_entity_attributes(self, documents):
        """Preprocess documents to identify and tag entity-attribute relationships."""
        processed_docs = []
        
        for doc in documents:
            extraction_prompt = f"""
            Analyze this text about GRI Standards.
            
            1. Identify key entities (standards, concepts, principles)
            2. For each entity, identify any requirements, criteria, or attributes mentioned
            
            Return the entity-attribute relationships in this JSON format:
            {{
                "entities": [
                    {{
                        "name": "Entity name",
                        "type": "standard|concept|principle|requirement",
                        "attributes": [
                            {{"name": "attribute1", "description": "brief description"}}
                        ]
                    }}
                ]
            }}
            
            Text: {doc.text[:3000]}
            """
            
            try:
                extraction_result = llm.complete(extraction_prompt).text.strip()
                logger.debug(f"Raw extraction response: {extraction_result}")
                
                # Try to parse the JSON response
                try:
                    extracted_data = json.loads(extraction_result)
                except json.JSONDecodeError:
                    # Try to find JSON in the response
                    import re
                    json_match = re.search(r'\{[\s\S]*\}', extraction_result)
                    if json_match:
                        json_str = json_match.group(0)
                        try:
                            extracted_data = json.loads(json_str)
                        except json.JSONDecodeError:
                            logger.error(f"Could not parse extracted JSON: {json_str}")
                            extracted_data = {"entities": []}
                    else:
                        logger.error(f"No JSON found in extraction response: {extraction_result}")
                        extracted_data = {"entities": []}
                
                # Store the structured extraction in metadata
                doc.metadata["entity_attribute_extraction"] = extracted_data
                
                # Create attribute list for document metadata
                all_attributes = []
                for entity in extracted_data.get("entities", []):
                    for attr in entity.get("attributes", []):
                        all_attributes.append(attr["name"])
                
                doc.metadata["attributes"] = ", ".join(all_attributes)
                
                processed_docs.append(doc)
                
            except Exception as e:
                logger.error(f"Error in entity-attribute preprocessing: {e}")
                processed_docs.append(doc)  # Use original if processing fails
        
        return processed_docs
    
    def create_enhanced_text_schema(self, docs):
        """Create a Neo4j schema that better represents text segments with entity-attribute relationships."""
        with self.driver.session() as session:
            for doc in docs:
                # Create document node
                doc_id = str(hash(doc.text))[:10]
                session.run(
                    """
                    CREATE (d:Document {
                        id: $id, 
                        text: $text, 
                        resource_title: $title,
                        resource_id: $resource_id,
                        topic: $topic
                    })
                    """,
                    {
                        "id": doc_id,
                        "text": doc.text[:1000],  # Limit size
                        "title": self.resource_title,
                        "resource_id": self.kg_id,
                        "topic": doc.metadata.get("topic", "Unknown")
                    }
                )
                
                # Extract entity-attribute data from metadata
                extraction_data = doc.metadata.get("entity_attribute_extraction", {})
                
                # Process entities and attributes
                for entity_data in extraction_data.get("entities", []):
                    entity_name = entity_data["name"]
                    entity_type = entity_data.get("type", "concept")
                    
                    # Create entity node
                    session.run(
                        """
                        MATCH (d:Document {id: $doc_id})
                        MERGE (e:Entity {name: $name})
                        ON CREATE SET e.type = $type
                        CREATE (d)-[:CONTAINS]->(e)
                        """,
                        {
                            "doc_id": doc_id,
                            "name": entity_name,
                            "type": entity_type
                        }
                    )
                    
                    # Process attributes
                    for attr in entity_data.get("attributes", []):
                        attr_name = attr["name"]
                        attr_desc = attr.get("description", "")
                        
                        # Create attribute node and relationships
                        session.run(
                            """
                            MATCH (e:Entity {name: $entity_name})
                            MERGE (a:Attribute {name: $attr_name})
                            ON CREATE SET a.description = $desc
                            CREATE (e)-[:HAS_ATTRIBUTE]->(a)
                            WITH e, a
                            CREATE (t:TextSegment {
                                content: $content,
                                entity_name: $entity_name,
                                attribute_name: $attr_name
                            })
                            CREATE (a)-[:HAS_TEXT]->(t)
                            """,
                            {
                                "entity_name": entity_name,
                                "attr_name": attr_name,
                                "desc": attr_desc,
                                "content": f"The '{attr_name}' of '{entity_name}': {attr_desc}"
                            }
                        )
    
    def create_knowledge_graph(self, sub_docs):
        """Creates a knowledge graph in Neo4j using PropertyGraphIndex with enhanced attributes."""
        logger.info(f"Creating knowledge graph for {self.resource_title}")

        try:
            # First create the enhanced Neo4j schema
            self.create_enhanced_text_schema(sub_docs)
            
            # Add resource metadata as a property to each document
            for doc in sub_docs:
                doc.metadata["resource_id"] = self.kg_id
                doc.metadata["resource_title"] = self.resource_title
            
            # Create the knowledge graph with enhanced extractors
            try:
                index = PropertyGraphIndex.from_documents(
                    sub_docs,
                    embed_model=embed_model,
                    kg_extractors=[
                        ImplicitPathExtractor(),
                        SimpleLLMPathExtractor(),
                        AttributeRelationshipExtractor(),  # Add custom extractor
                    ],
                    property_graph_store=self.graph_store,
                    show_progress=True,
                )
                logger.info(f"Successfully created knowledge graph in Neo4j")
                return index
            except Exception as e:
                # Handle potential version-specific parameter issues
                if "unexpected keyword argument" in str(e).lower() or "unexpected config" in str(e).lower():
                    logger.warning(f"Error with standard parameters: {e}. Trying alternative parameters.")
                    try:
                        index = PropertyGraphIndex.from_documents(
                            sub_docs,
                            embed_model=embed_model,
                            extractors=[  # Some versions use 'extractors' instead of 'kg_extractors'
                                ImplicitPathExtractor(),
                                SimpleLLMPathExtractor(),
                                AttributeRelationshipExtractor(),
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
        """Full pipeline with enhanced entity-attribute processing and visual analysis."""
        logger.info(f"Starting knowledge graph creation process for {self.resource_title}")
        try:
            # Parse the PDF using the non-async wrapper
            docs = self.parse_pdf_with_new_loop()
            
            # Process visual pages
            visual_docs = self.process_visual_pages()
            
            # Split into semantic chunks
            semantic_chunks = self.semantic_chunk_documents(docs)
            
            # Combine text and visual documents
            all_docs = semantic_chunks + visual_docs
            logger.info(f"Total documents: {len(all_docs)} (Text: {len(semantic_chunks)}, Visual: {len(visual_docs)})")
            
            # Preprocess for entity-attribute relationships
            processed_docs = self.preprocess_text_for_entity_attributes(all_docs)
            
            # Create knowledge graph in Neo4j
            self.create_knowledge_graph(processed_docs)
            
            # Create vector index
            self.create_vector_index(processed_docs)
            
            # Create FAISS index
            self.create_faiss_index(processed_docs)
            
            # Create BM25 index
            self.create_bm25_index(processed_docs)
            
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
        """Delete a knowledge graph and its associated indices when a resource is removed."""
        logger.info(f"Deleting knowledge graph for resource: {resource_title}")
        
        try:
            # Create a safe identifier based on the resource title
            kg_id = ''.join(e for e in resource_title if e.isalnum())
            
            # 1. Delete the Neo4j graph data
            with self.driver.session() as session:
                # Delete by resource_id
                query = """
                MATCH (n)
                WHERE n.resource_id = $resource_id
                DETACH DELETE n
                """
                session.run(query, {"resource_id": kg_id})
                logger.info(f"Deleted Neo4j nodes with resource_id = {kg_id}")
                
                # Also delete any entities/attributes/text segments related to this resource
                query = """
                MATCH (d:Document {resource_id: $resource_id})-[r*0..]-(connected)
                DETACH DELETE d, connected
                """
                session.run(query, {"resource_id": kg_id})
            
            # 2. Delete the index files
            output_dir = "kg_indices"
            files_to_delete = [
                os.path.join(output_dir, f"GRI_{kg_id}.faiss"),
                os.path.join(output_dir, f"GRI_{kg_id}_vector_index.pkl"),
                os.path.join(output_dir, f"GRI_{kg_id}_metadata.pkl"),
                os.path.join(output_dir, f"GRI_{kg_id}_bm25_index.pkl")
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
        """Process GRI resource updates from a CSV file."""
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
            
            # Process each PDF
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
        """Create a knowledge graph for a single PDF file."""
        logger.info(f"Creating knowledge graph for single PDF: {pdf_path}")
        time.sleep(2)
        try:
            kg_builder = GRIKnowledgeGraphBuilder(
                pdf_path=pdf_path,
                resource_title=title,
                category=category
            )
            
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