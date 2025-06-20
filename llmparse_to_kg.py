import os
import faiss
import numpy as np
import glob
from pypdf import PdfReader
from llama_cloud_services import LlamaParse
from llama_index.core.schema import Document
from llama_index.graph_stores.neo4j import Neo4jPGStore
from llama_index.core.indices.property_graph import ImplicitPathExtractor, SimpleLLMPathExtractor
from llama_index.core import PropertyGraphIndex, VectorStoreIndex, Settings
from sentence_transformers import SentenceTransformer
from llama_index.core.query_engine import RetrieverQueryEngine
from dotenv import load_dotenv
import nest_asyncio
from llama_index.llms.openai import OpenAI
from llama_index.embeddings.openai import OpenAIEmbedding
nest_asyncio.apply()

# Load environment variables
load_dotenv()

# Neo4j Connection Details
NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")



# Initialize SentenceTransformer for embedding generation
# embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

import os
import faiss
import numpy as np
import pickle
import glob
import nest_asyncio
from pypdf import PdfReader
from llama_cloud_services import LlamaParse
from llama_index.core.schema import Document
from llama_index.graph_stores.neo4j import Neo4jPGStore
from llama_index.core.indices.property_graph import ImplicitPathExtractor, SimpleLLMPathExtractor
from llama_index.core import PropertyGraphIndex, VectorStoreIndex
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

# Enable nested asyncio loops
nest_asyncio.apply()

# Load environment variables
load_dotenv()

# Neo4j Connection Details
NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")

# Initialize SentenceTransformer for embedding generation
llm = OpenAI(model="gpt-4o")
embed_model = OpenAIEmbedding(model="text-embedding-3-small")

Settings.llm = llm
Settings.embed_model = embed_model

class FinancialKGProcessor:
    def __init__(self, pdf_path, kg_id):
        self.pdf_path = pdf_path
        self.kg_id = kg_id  # Knowledge Graph ID (1, 2, or 3)
        self.graph_store = Neo4jPGStore(username=NEO4J_USER, password=NEO4J_PASSWORD, url=NEO4J_URI)
        self.vector_index = None  # VectorStoreIndex for retrieval
        self.faiss_index = None
        self.embedding_dim = 1536  # OpenAI embedding dimension (adjust if needed)
        self.index_file = f"FinanceKG{self.kg_id}.faiss"

    async def parse_pdf(self):
        """Extracts structured knowledge from a PDF using LlamaParse."""
        parser = LlamaParse(result_type="markdown")
        return await parser.aload_data([self.pdf_path])

    def split_documents(self, docs):
        """Splits documents into smaller sections for better KG creation."""
        sub_docs = []
        for doc in docs:
            doc_chunks = doc.text.split("\n---\n")
            for i, doc_chunk in enumerate(doc_chunks):
                sub_doc = Document(text=doc_chunk, metadata={"page_number": i + 1, "kg_id": self.kg_id})
                sub_docs.append(sub_doc)
        return sub_docs

    def create_knowledge_graph(self, sub_docs):
        """Creates a knowledge graph in Neo4j using PropertyGraphIndex."""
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
        return index

    def create_vector_index(self, sub_docs):
        """Creates a VectorStoreIndex for similarity-based retrieval."""
        self.vector_index = VectorStoreIndex.from_documents(sub_docs, embed_model=embed_model)
        return self.vector_index
    
    def create_faiss_index(self, sub_docs):
        """Creates a FAISS index from document embeddings."""
        embeddings = np.array([embed_model.get_text_embedding(doc.text) for doc in sub_docs]).astype("float32")
        self.faiss_index = faiss.IndexFlatL2(self.embedding_dim)
        self.faiss_index.add(embeddings)

        # Save FAISS index
        faiss.write_index(self.faiss_index, self.index_file)

        # Store metadata
        with open(f"FinanceKG{self.kg_id}_metadata.pkl", "wb") as f:
            pickle.dump(sub_docs, f)

    async def process_document(self):
        """Full pipeline: parse, structure, insert into Neo4j, and create VectorStoreIndex."""
        docs = await self.parse_pdf()
        sub_docs = self.split_documents(docs)
        self.create_knowledge_graph(sub_docs)
        self.create_vector_index(sub_docs)
        self.create_faiss_index(sub_docs)

        # Save vector index
        # with open(f"FinanceKG{self.kg_id}_vector_index.pkl", "wb") as f:
        #     pickle.dump(self.vector_index, f)

# Process financial documents into separate knowledge graphs
async def process_all():
    await FinancialKGProcessor("official_data/2023 Abbott Annual Report.pdf", 1).process_document()
    await FinancialKGProcessor("official_data/2023-annual-report.pdf", 2).process_document()
    # await FinancialKGProcessor("data/finance_3.pdf", 3).process_document()

import asyncio
asyncio.run(process_all())
