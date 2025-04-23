import pickle
import logging
import os
import faiss
import numpy as np
from neo4j import GraphDatabase
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
from llama_index.core.query_engine import RetrieverQueryEngine
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.llms.openai import OpenAI
from bm25_creator import BM25Index
from dotenv import load_dotenv

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("financial_agent.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger()

# Load environment variables
load_dotenv()

# Neo4j Credentials
NEO4J_URI = "bolt://localhost:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "impactedge"

def load_vector_index(filename):
    """Loads a stored vector index from a pickle file."""
    try:
        with open(filename, "rb") as f:
            index = pickle.load(f)
        logger.info(f"Loaded vector index from {filename}")
        return index
    except Exception as e:
        logger.error(f"Error loading vector index from {filename}: {e}")
        return None

def load_faiss_index(faiss_file, metadata_file):
    """Loads FAISS index and corresponding metadata."""
    try:
        if os.path.exists(faiss_file) and os.path.exists(metadata_file):
            faiss_index = faiss.read_index(faiss_file)
            with open(metadata_file, "rb") as f:
                metadata = pickle.load(f)  # Load stored document metadata
            logger.info(f"Loaded FAISS index from {faiss_file}")
            return (faiss_index, metadata)  # Return as tuple to match load_kg.py structure
        else:
            logger.warning(f"FAISS index {faiss_file} or metadata {metadata_file} not found")
            return None
    except Exception as e:
        logger.error(f"Error loading FAISS index: {e}")
        return None

def load_bm25_index(filename):
    """Loads a stored BM25 index from a pickle file."""
    try:
        if os.path.exists(filename):
            bm25_index = BM25Index.load(filename)
            logger.info(f"Loaded BM25 index from {filename}")
            return bm25_index
        else:
            logger.warning(f"BM25 index {filename} not found")
            return None
    except Exception as e:
        logger.error(f"Error loading BM25 index from {filename}: {e}")
        return None

knowledge_graphs = {}

# Try to load additional knowledge graphs
try:
    from load_kg import load_all_knowledge_graphs
    # Merge with existing knowledge graphs
    new_kgs = load_all_knowledge_graphs()
    if new_kgs:
        # Convert any integer keys to strings for consistency
        new_kgs_str_keys = {str(k): v for k, v in new_kgs.items()}
        knowledge_graphs.update(new_kgs_str_keys)
        logger.info(f"Updated knowledge graphs dictionary with {len(new_kgs)} new KGs")
    else:
        logger.warning("No additional knowledge graphs loaded from load_kg.py")
except Exception as e:
    logger.error(f"Could not load additional knowledge graphs: {e}")

class FinancialAgent:
    def __init__(self, knowledge_graphs):
        self.driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        self.knowledge_graphs = knowledge_graphs
        self.embed_model = OpenAIEmbedding(model="text-embedding-3-small")
        self.llm = OpenAI(model="gpt-4o")
        
        # Log the loaded knowledge graphs
        logger.info(f"Initialized FinancialAgent with {len(knowledge_graphs)} knowledge graphs")
        for kg_id, kg_data in knowledge_graphs.items():
            has_vector = kg_data.get("vector_index") is not None
            has_faiss = kg_data.get("faiss_index") is not None
            has_bm25 = kg_data.get("bm25_index") is not None 
            logger.info(f"KG {kg_id}: Vector Index: {has_vector}, FAISS Index: {has_faiss}, BM25 Index: {has_bm25}, Title: {kg_data.get('title', 'Unknown')}")

    def get_query_embedding(self, query):
        """Generates an embedding for the user query."""
        try:
            embedding = self.embed_model.get_text_embedding(query)
            return np.array([embedding]).astype("float32")
        except Exception as e:
            logger.error(f"Error generating query embedding: {e}")
            # Return zeros as fallback
            return np.zeros((1, 1536)).astype("float32")  # Assuming 1536-dim embeddings

    def find_relevant_kg(self, user_query):
        """Finds the most relevant knowledge graph using FAISS or VectorStoreIndex."""
        best_match = None
        best_score = float("-inf")
        query_embedding = self.get_query_embedding(user_query)
        
        logger.info(f"Finding relevant KG for query: {user_query}")
        
        for kg_id, kg_data in self.knowledge_graphs.items():
            try:
                scores = []
                    
                # Try FAISS first if available
                faiss_tuple = kg_data.get("faiss_index")
                if faiss_tuple and isinstance(faiss_tuple, tuple) and len(faiss_tuple) == 2:
                    faiss_index, metadata = faiss_tuple
                    distances, indices = faiss_index.search(query_embedding, 1)  # Find the closest match
                    score = -distances[0][0]  # Convert L2 distance to a similarity score
                    scores.append(score)
                    logger.info(f"KG {kg_id} - FAISS Score: {score}")
                
                # Try vector index if available
                if kg_data.get("vector_index"):
                    retriever = kg_data["vector_index"].as_retriever(similarity_top_k=1)
                    query_engine = RetrieverQueryEngine(retriever)
                    response = query_engine.query(user_query)
                    score = response.source_nodes[0].score if response.source_nodes else 0
                    scores.append(score)
                    logger.info(f"KG {kg_id} - VectorStoreIndex Score: {score}")
                
                # Try BM25 index if available
                if kg_data.get("bm25_index"):
                    bm25_results = kg_data["bm25_index"].search(user_query, k=1)
                    score = bm25_results[0][1] if bm25_results else 0
                    # Normalize BM25 score to be similar to vector scores (which are typically between 0 and 1)
                    # This ensures fair comparison between different scoring mechanisms
                    normalized_score = score / 10 if score > 0 else 0  # Assuming most BM25 scores are under 10
                    scores.append(normalized_score)
                    logger.info(f"KG {kg_id} - BM25 Score: {score} (Normalized: {normalized_score})")
                
                # Calculate the combined score (average of available scores)
                if scores:
                    combined_score = sum(scores) / len(scores)
                    logger.info(f"KG {kg_id} - Combined Score: {combined_score}")
                    
                    if combined_score > best_score:
                        best_match = kg_id
                        best_score = combined_score
            except Exception as e:
                logger.error(f"Error evaluating KG {kg_id}: {e}")
        
        # Default to first KG if no match found
        if best_match is None:
            default_kg = next(iter(self.knowledge_graphs.keys()), "1")
            logger.warning(f"No relevant KG found, using default: {default_kg}")
            return default_kg
            
        logger.info(f"Selected KG {best_match} with score {best_score}")
        return best_match

    def query_kg(self, kg_id, user_query):
        """Retrieves the best answer from the selected knowledge graph using FAISS + Neo4j + Retriever + BM25."""
        results = {}
        logger.info(f"Querying KG {kg_id} with: {user_query}")
        
        try:
            # Get knowledge graph data
            kg_data = self.knowledge_graphs.get(kg_id)
            if not kg_data:
                logger.error(f"KG {kg_id} not found in knowledge_graphs")
                return {"error": f"Knowledge graph {kg_id} not found"}
            
            # Get query embedding
            query_embedding = self.get_query_embedding(user_query)
            
            # Get FAISS results if available
            faiss_tuple = kg_data.get("faiss_index")
            if faiss_tuple and isinstance(faiss_tuple, tuple) and len(faiss_tuple) == 2:
                faiss_index, metadata = faiss_tuple
                # Step 1: FAISS retrieves closest document embeddings
                distances, indices = faiss_index.search(query_embedding, 3)  # Get top 3 matches
                faiss_results = [metadata[idx].text for idx in indices[0] if idx < len(metadata)]  # Retrieve actual text
                logger.info(f"FAISS retrieved {len(faiss_results)} relevant results.")
                # Use FAISS results to create a refined query
                refined_query = "\n".join(faiss_results)
                retriever = kg_data["vector_index"].as_retriever(similarity_top_k=3)
                query_engine = RetrieverQueryEngine(retriever)
                faiss_response = query_engine.query(refined_query)
                results['faiss'] = faiss_response.response if faiss_response else "No relevant information found."
            else:
                logger.warning(f"KG {kg_id} has no valid FAISS index")
                results['faiss'] = "No FAISS index available for this knowledge graph."
            
            # Get vector index results if available
            if kg_data.get("vector_index"):
                retriever = kg_data["vector_index"].as_retriever(similarity_top_k=3)
                query_engine = RetrieverQueryEngine(retriever)
                vector_response = query_engine.query(user_query)
                results['vector_index'] = vector_response.response if vector_response else "No relevant information found."
            else:
                logger.warning(f"KG {kg_id} has no vector index")
                results['vector_index'] = "No vector index available for this knowledge graph."
            
            # Get BM25 results if available
            if kg_data.get("bm25_index"):
                bm25_results = kg_data["bm25_index"].search(user_query, k=3)
                bm25_texts = [result[0] for result in bm25_results]
                
                # Use the BM25 results to enhance the query
                if bm25_texts:
                    bm25_context = "\n\n".join(bm25_texts)
                    
                    # If vector index is available, use it to get a response based on BM25 context
                    if kg_data.get("vector_index"):
                        bm25_enhanced_query = f"{user_query}\n\nContext:\n{bm25_context}"
                        retriever = kg_data["vector_index"].as_retriever(similarity_top_k=3)
                        query_engine = RetrieverQueryEngine(retriever)
                        bm25_response = query_engine.query(bm25_enhanced_query)
                        results['bm25'] = bm25_response.response if bm25_response else "No relevant information found."
                    else:
                        # If no vector index, just provide the BM25 results directly
                        results['bm25'] = bm25_context
                else:
                    results['bm25'] = "No relevant information found with BM25."
            else:
                logger.warning(f"KG {kg_id} has no BM25 index")
                results['bm25'] = "No BM25 index available for this knowledge graph."
            
            # Calculate similarity scores
            # FAISS score
            faiss_response_text = results.get('faiss', "")
            faiss_embedding = self.get_query_embedding(faiss_response_text) if faiss_response_text else np.zeros_like(query_embedding)
            faiss_similarity_score = cosine_similarity(query_embedding, faiss_embedding)[0][0]
            results['faiss_similarity_score'] = float(faiss_similarity_score)
            
            # Vector index score
            vector_response_text = results.get('vector_index', "")
            vector_embedding = self.get_query_embedding(vector_response_text) if vector_response_text else np.zeros_like(query_embedding)
            vector_similarity_score = cosine_similarity(query_embedding, vector_embedding)[0][0]
            results['vector_index_similarity_score'] = float(vector_similarity_score)
            
            # BM25 score
            bm25_response_text = results.get('bm25', "")
            bm25_embedding = self.get_query_embedding(bm25_response_text) if bm25_response_text else np.zeros_like(query_embedding)
            bm25_similarity_score = cosine_similarity(query_embedding, bm25_embedding)[0][0]
            results['bm25_similarity_score'] = float(bm25_similarity_score)
            
            # Add graph-based retrieval using Neo4j
            # Extract key entities from the query
            extraction_prompt = f"""
            Analyze this query and extract:
            Query: {user_query}

            Translate the query to English and then perform the below steps.
            
            1. Main entities (concepts, organizations, standards, regulations)
            2. Attributes being asked about (requirements, criteria, processes, etc.)
            
            Make sure to also include any necessary synonyms. also add the stem words. For example if it is requirements, you can add requirement, require and need. Add any more appropriate synonyms and stem words of them.
            Return only in this format:
            Main entities: entity1, entity2, ...
            Attributes: attribute1, attribute2, ...
            """
            
            response = self.llm.complete(extraction_prompt).text.strip()
            
            # Parse the response
            entities = []
            attributes = []
            
            for line in response.split('\n'):
                if line.startswith('Main entities:'):
                    entities = [e.strip() for e in line.replace('Main entities:', '').split(',')]
                elif line.startswith('Attributes:'):
                    attributes = [a.strip() for a in line.replace('Attributes:', '').split(',')]
            # Connect to Neo4j for graph-based retrieval (your existing code)
            print(f"Extracted entities: {entities}")
            print(f"Extracted attributes: {attributes}")

            # Connect to Neo4j for graph-based retrieval 
            with self.driver.session() as session:
                cypher_results = []
                
                # 1. Find nodes matching both entities and attributes
                for entity in entities:
                    if not entity:
                        continue
                        
                    # For each entity, try to find nodes that also match attributes
                    for attribute in attributes:
                        if not attribute:
                            continue
                            
                        # Search for nodes with properties containing both entity and attribute
                        query = """
                        MATCH (n)
                        WHERE (n.filename CONTAINS $entity OR n.resource_title CONTAINS $entity OR n.text CONTAINS $entity)
                        AND (n.filename CONTAINS $attribute OR n.resource_title CONTAINS $attribute OR n.text CONTAINS $attribute)
                        RETURN n, labels(n) as types
                        LIMIT 3
                        """
                        node_results = session.run(query, {"entity": entity, "attribute": attribute})
                        for record in node_results:
                            cypher_results.append({
                                "node": record["n"],
                                "types": record["types"],
                                "matched_entity": entity,
                                "matched_attribute": attribute
                            })
                
                # If we didn't find matches with both entity and attribute, fall back to just entities
                if not cypher_results:
                    for entity in entities:
                        if not entity:
                            continue
                            
                        query = """
                        MATCH (n)
                        WHERE n.filename CONTAINS $entity OR n.resource_title CONTAINS $entity OR n.text CONTAINS $entity
                        RETURN n, labels(n) as types
                        LIMIT 5
                        """
                        node_results = session.run(query, {"entity": entity})
                        for record in node_results:
                            cypher_results.append({
                                "node": record["n"],
                                "types": record["types"],
                                "matched_entity": entity
                            })
                # 2. For each starting node, explore its neighborhood
                neighborhood_results = []
                for result in cypher_results[:3]:  # Limit to top 3 starting points
                    node_id = result["node"].id
                    
                    # Extract 2-hop neighborhood
                    query = """
                    MATCH path = (start)-[r1]-(n1)-[r2]-(n2)
                    WHERE id(start) = $node_id
                    RETURN path
                    LIMIT 10
                    """
                    paths = session.run(query, {"node_id": node_id})
                    
                    # Process and extract text from the paths
                    for record in paths:
                        path = record["path"]
                        # Extract relevant text from nodes in the path
                        path_text = "\n".join([node.get("filename", "") and node.get("resource_title", "") and node.get("text", "") 
                                            for node in path.nodes])
                        neighborhood_results.append(path_text)
                
                # Add graph results to overall results
                results['graph_results'] = "\n\n".join(list(set(neighborhood_results)))
                
                # Calculate similarity score for graph results
                graph_text = results.get('graph_results', "")
                if graph_text:
                    graph_embedding = self.get_query_embedding(graph_text)
                    graph_similarity_score = cosine_similarity(query_embedding, graph_embedding)[0][0]
                    results['graph_similarity_score'] = float(graph_similarity_score)
                else:
                    results['graph_similarity_score'] = 0.0
            
            # Enhanced LLM prompt including all retrieval methods
            llm_prompt = f"""
            You are an AI assistant helping to decide the best response to a user query.
            - **User Query:** {user_query}
            - **BM25 Response:** {results.get('bm25', '')}
            - **FAISS Response:** {results.get('faiss', '')}
            - **VectorStoreIndex Response:** {results.get('vector_index', '')}
            - **Graph Database Response:** {results.get('graph_results', '')}
            
            Based on the responses, decide which response or combination of responses is most relevant and useful to the user.
            
            BM25 Score: {results.get('bm25_similarity_score', 0)}
            FAISS Score: {results.get('faiss_similarity_score', 0)}
            Vector Index Score: {results.get('vector_index_similarity_score', 0)}
            Graph Score: {results.get('graph_similarity_score', 0)}
            
            Create a comprehensive answer using the most relevant information from all sources.
            Give preference to information that appears in multiple retrieval methods, and prioritize factual statements that can be verified. Be as detailed as possible.
            Return in markdown format in way such that it works correctly when I simply copy paste the output. 
            Translate to the language in which {user_query} is.
            """
            
            best_response = self.llm.complete(llm_prompt).text.strip()
            results['best_response'] = best_response
            
            return results
        except Exception as e:
            logger.error(f"Error querying KG {kg_id}: {e}", exc_info=True)
            return {"error": f"Error querying knowledge graph: {str(e)}"}

    def generate_response(self, user_query):
        """Handles a query by finding the best knowledge graph and retrieving a response."""
        try:
            relevant_kg = self.find_relevant_kg(user_query)
            logger.info(f"Selected Knowledge Graph: {relevant_kg}")
            response = self.query_kg(relevant_kg, user_query)
            return response
        except Exception as e:
            logger.error(f"Error generating response: {e}")
            return {"error": f"Failed to generate response: {str(e)}"}

# Create the agent instance
financial_agent = FinancialAgent(knowledge_graphs)