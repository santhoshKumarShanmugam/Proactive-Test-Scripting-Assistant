import pandas as pd
from langchain_huggingface import HuggingFaceEmbeddings
from langchain.text_splitter import CharacterTextSplitter
from langchain_community.document_loaders.csv_loader import CSVLoader
from langchain.docstore.document import Document
from langchain_community.vectorstores import FAISS
import os
import hashlib
import json

import torch

# Get the absolute path of the current script
script_dir = os.path.dirname(os.path.abspath(__file__))

# Change current working directory to script location
os.chdir(script_dir)

class Vectorization:
    def __init__(
        self,
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        model_kwargs=None,
        encode_kwargs=None,
        chunk_size=100,
        chunk_overlap=0
    ):
        self.model_name = model_name
        self.model_kwargs =  {'device': 'cpu'}
        self.encode_kwargs = encode_kwargs or {'normalize_embeddings': False}
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.embeddings = HuggingFaceEmbeddings(
            model_name=self.model_name,
            model_kwargs=self.model_kwargs,
            encode_kwargs=self.encode_kwargs
        )
        
        self.vector_store = None
        self.hash_file = os.getcwd() + "/testcase_hashes.json"

    # def load_existing_hashes(self):
    #     """Load existing hashes from file"""
    #     if os.path.exists(self.hash_file):
    #         with open(self.hash_file, 'r') as f:
    #             return json.load(f)
    #     return {}
    def load_existing_hashes(self):
    # """Load existing hashes from file, handle empty or invalid JSON."""
        if os.path.exists(self.hash_file):
            with open(self.hash_file, 'r') as f:
                try:
                    content = f.read().strip()
                    if not content:
                        return {}
                    return json.loads(content)
                except json.JSONDecodeError:
                    # Optionally, log a warning here
                    return {}
        return {}

    def save_hashes(self, hashes):
        """Save hashes to file"""
        with open(self.hash_file, 'w') as f:
            json.dump(hashes, f, indent=2)

    def generate_testcase_hash(self, title, project_id, test_case_id):
        """Generate hash for a test case to detect duplicates"""
        content = f"{title}_{project_id}_{test_case_id}"
        return hashlib.md5(content.encode()).hexdigest()

    def load_data(self, df):
        """Load and deduplicate data based on title within the dataframe"""
        df['Title'] = df['Title'].replace('', pd.NA).dropna()
        df = df.drop_duplicates(subset=['Title'])
        return df

    def filter_new_testcases(self, df):
        """Filter out test cases that already exist in vector DB"""
        existing_hashes = self.load_existing_hashes()
        new_rows = []
        current_hashes = {}
        
        for _, row in df.iterrows():
            test_hash = self.generate_testcase_hash(
                row['Title'], 
                row['ProjectId'], 
                row['TestCaseId']
            )
            
            # If hash doesn't exist in stored hashes, it's a new test case
            if test_hash not in existing_hashes:
                new_rows.append(row)
                current_hashes[test_hash] = {
                    'title': row['Title'],
                    'project_id': row['ProjectId'],
                    'test_case_id': row['TestCaseId']
                }
        
        # Update stored hashes with new ones
        existing_hashes.update(current_hashes)
        self.save_hashes(existing_hashes)
        
        if new_rows:
            return pd.DataFrame(new_rows)
        else:
            return pd.DataFrame()  # Return empty DataFrame if no new test cases

    def to_documents(self, df):
        """Convert DataFrame to Documents with enhanced metadata"""
        return [
            Document(
                page_content=str(row['Title']),
                metadata={
                    "Title": row['Title'],
                    "ProjectId": row['ProjectId'],
                    "TestCaseId": row['TestCaseId'],
                    "TestCaseUrl": row['TestCaseUrl'],
                    "SuiteLink": row.get('SuiteLink')
                }
            )
            for _, row in df.iterrows()
        ]

    def split_documents(self, documents):
        splitter = CharacterTextSplitter(chunk_size=self.chunk_size, chunk_overlap=self.chunk_overlap)
        return splitter.split_documents(documents)

    def build_vector_store(self, documents):
        """Build or append to existing vector store"""
        if len(documents) == 0:
            print("No new documents to add to vector store.")
            return self.vector_store
            
        if os.path.exists(os.getcwd() + "/faiss_index"):
            # Load existing vector store and merge
            existing_store = FAISS.load_local(
                os.getcwd() + "/faiss_index", 
                self.embeddings, 
                allow_dangerous_deserialization=True
            )
            new_store = FAISS.from_documents(documents, self.embeddings)
            existing_store.merge_from(new_store)
            self.vector_store = existing_store
        else:
            # Create new vector store
            self.vector_store = FAISS.from_documents(documents, self.embeddings)
        
        return self.vector_store

    def get_vector(self):
        if os.path.exists(os.getcwd()+"/faiss_index"):
            self.vector_store = FAISS.load_local(os.getcwd()+"/faiss_index", self.embeddings, allow_dangerous_deserialization=True)
            return "Success"
        else:
            return "Failed"

    def get_retriever(self):
        status = self.get_vector()
        if status == "Success":
            if self.vector_store is None:
                raise ValueError("Vector store is not built yet!")
            return self.vector_store.as_retriever(search_type="similarity")
        else:
            return "Failed"

    def similarity_search(self, query, project_id, k=3, similarity_threshold=0.40, filter_contains=False):
        """Search with similarity threshold and return enhanced results"""
        retriever = self.get_retriever()
        if retriever == "Failed":
            return "Failed"
        else:
            if filter_contains:
                # Use metadata filtering for contains search
                try:
                    # Get all documents first
                    results_with_scores = self.vector_store.similarity_search_with_score(query, k=k*2,filter={"ProjectId": project_id})
                    [print(doc) for doc, score in results_with_scores]
                    # Filter by title contains and similarity threshold
                    filtered_results = []
                    for doc, score in results_with_scores:
                        # Check if query is contained in title (case insensitive)
                        if query.lower() in doc.metadata.get('Title', '').lower():
                            similarity = 1 / (1 + score)
                            if similarity >= similarity_threshold:
                                # Filter by project_id if provided
                                # if doc.metadata.get('ProjectId') == project_id:
                                    # Add similarity to metadata
                                    doc.metadata['Similarity'] = similarity
                                    filtered_results.append(doc)
                                    if len(filtered_results) >= k:
                                        break
                    
                    return filtered_results
                    
                except Exception as e:
                    print(f"Filter search failed, falling back to regular search: {e}")
                    filter_contains = False
            
            if not filter_contains:
                # Regular similarity search
                results_with_scores = self.vector_store.similarity_search_with_score(query, k=k, filter={"ProjectId": project_id})
                
                # Filter by similarity threshold and return Document objects
                filtered_results = []
                for doc, score in results_with_scores:
                    similarity = 1 / (1 + score)
                    if similarity >= similarity_threshold:
                        # Add similarity to metadata
                        doc.metadata['Similarity'] = similarity
                        filtered_results.append(doc)
                
                return filtered_results