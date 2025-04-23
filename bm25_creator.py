import numpy as np
import math
from typing import Dict, List, Tuple, Set
from collections import Counter
import pickle
import os

class BM25Index:
    """
    BM25 index implementation for document retrieval.
    
    BM25 is a bag-of-words retrieval function that ranks documents based on the
    query terms appearing in each document, regardless of their proximity within the document.
    """
    def __init__(self, k1=1.5, b=0.75):
        """
        Initialize BM25 index.
        
        Args:
            k1: Term frequency saturation parameter (default: 1.5)
            b: Length normalization parameter (default: 0.75)
        """
        self.k1 = k1
        self.b = b
        self.doc_freqs = {}  # df
        self.idf = {}  # idf values
        self.doc_lens = []  # Length of each document
        self.avgdl = 0  # Average document length
        self.total_docs = 0  # Total number of documents
        self.doc_vectors = []  # Term frequencies for each document
        self.documents = []  # Original documents
        self.vocab = set()  # Vocabulary

    def tokenize(self, text: str) -> List[str]:
        """Simple tokenization by splitting on whitespace and removing punctuation."""
        # Lower case and split on whitespace
        tokens = text.lower().split()
        # Remove basic punctuation and normalize
        tokens = [token.strip('.,;:!?()[]{}"\'/\\') for token in tokens]
        # Remove empty tokens
        tokens = [token for token in tokens if token]
        return tokens

    def add_document(self, doc_id: int, doc_text: str) -> None:
        """Add a document to the index."""
        tokens = self.tokenize(doc_text)
        
        # Update document vectors
        term_freqs = Counter(tokens)
        self.doc_vectors.append(term_freqs)
        
        # Update document lengths
        self.doc_lens.append(len(tokens))
        
        # Update document frequencies
        for term in set(tokens):
            self.vocab.add(term)
            if term not in self.doc_freqs:
                self.doc_freqs[term] = 0
            self.doc_freqs[term] += 1
        
        # Store original document
        self.documents.append(doc_text)
        self.total_docs += 1

    def build_index(self) -> None:
        """Build the index after all documents are added."""
        # Calculate average document length
        self.avgdl = sum(self.doc_lens) / self.total_docs if self.total_docs > 0 else 0
        
        # Calculate IDF values
        for term in self.vocab:
            # Add smoothing to avoid division by zero for terms not in any document
            self.idf[term] = math.log(1 + (self.total_docs - self.doc_freqs.get(term, 0) + 0.5) / 
                                      (self.doc_freqs.get(term, 0) + 0.5))

    def get_top_k(self, query: str, k: int = 5) -> List[Tuple[int, float]]:
        """
        Get top k documents relevant to the query.
        
        Args:
            query: Query string
            k: Number of documents to return
        
        Returns:
            List of (doc_id, score) tuples
        """
        if self.total_docs == 0:
            return []
        
        query_terms = self.tokenize(query)
        scores = [0.0] * self.total_docs
        
        for term in query_terms:
            if term not in self.vocab:
                continue
                
            idf_t = self.idf.get(term, 0)
            
            for doc_id, term_freqs in enumerate(self.doc_vectors):
                if term not in term_freqs:
                    continue
                    
                # Get frequency of term in document
                freq = term_freqs[term]
                
                # BM25 scoring formula
                numerator = idf_t * freq * (self.k1 + 1)
                denominator = freq + self.k1 * (1 - self.b + self.b * self.doc_lens[doc_id] / self.avgdl)
                scores[doc_id] += (numerator / denominator) if denominator != 0 else 0
        
        # Sort and get top k
        doc_scores = [(i, score) for i, score in enumerate(scores)]
        doc_scores.sort(key=lambda x: x[1], reverse=True)
        
        return doc_scores[:k]

    def search(self, query: str, k: int = 5) -> List[Tuple[str, float]]:
        """
        Search for documents relevant to the query.
        
        Args:
            query: Query string
            k: Number of documents to return
        
        Returns:
            List of (document, score) tuples
        """
        top_docs = self.get_top_k(query, k)
        return [(self.documents[doc_id], score) for doc_id, score in top_docs]
        
    def save(self, filepath: str) -> None:
        """Save the index to disk."""
        with open(filepath, 'wb') as f:
            pickle.dump({
                'k1': self.k1,
                'b': self.b,
                'doc_freqs': self.doc_freqs,
                'idf': self.idf,
                'doc_lens': self.doc_lens,
                'avgdl': self.avgdl,
                'total_docs': self.total_docs,
                'doc_vectors': self.doc_vectors,
                'documents': self.documents,
                'vocab': self.vocab
            }, f)
    
    @classmethod
    def load(cls, filepath: str):
        """Load the index from disk."""
        with open(filepath, 'rb') as f:
            data = pickle.load(f)
        
        index = cls(k1=data['k1'], b=data['b'])
        index.doc_freqs = data['doc_freqs']
        index.idf = data['idf']
        index.doc_lens = data['doc_lens']
        index.avgdl = data['avgdl']
        index.total_docs = data['total_docs']
        index.doc_vectors = data['doc_vectors']
        index.documents = data['documents']
        index.vocab = data['vocab']
        
        return index