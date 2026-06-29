import json
import re
import requests
import pandas as pd
import base64
import concurrent.futures
from update_vectorization import Vectorization
import openpyxl
import os

# Get the absolute path of the current script
script_dir = os.path.dirname(os.path.abspath(__file__))

# Change current working directory to script location
os.chdir(script_dir)

class AzureDevOpsTestcaseFetcher:
    def __init__(self, org, project, test_plan_id, pat, max_workers=20):
        self.org = org
        self.project = project
        self.pat = pat
        self.test_plan_id = test_plan_id
        self.base_url = f'https://dev.azure.com/{self.org}/{self.project}/_apis'
        self.max_workers = max_workers

        auth = base64.b64encode(bytes(':'+self.pat, 'ascii')).decode('ascii')
        self.headers = {'Authorization': f'Basic {auth}', 'Content-Type': 'application/json'}

    def fetch_suite_testcase_links(self):
        continuation_token = None
        hrefs = []
        while True:
            url = f"{self.base_url}/testplan/Plans/{self.test_plan_id}/suites?api-version=7.1"
            if continuation_token:
                url += f"&continuationToken={continuation_token}"
            resp = requests.get(url, headers=self.headers)
            if resp.status_code != 200:
                raise ValueError(f"API request failed with status {resp.status_code}: {resp.text[:500]}")
            try:
                data = resp.json()
            except requests.exceptions.JSONDecodeError:
                raise ValueError(f"Invalid JSON response from API. Status: {resp.status_code}, Body: {resp.text[:500]}")
            if 'value' not in data:
                raise ValueError("No 'value' in suite list response!")
            for suite in data['value']:
                try:
                    hrefs.append(suite['_links']['testCases']['href'])
                except KeyError:
                    print(f"No testCases link for suite: {suite.get('id', '')}")
            continuation_token = resp.headers.get("x-ms-continuationtoken")
            if not continuation_token:
                break
        return hrefs

    @staticmethod
    def extract_testsuite_ids(testcase_links):
        ids = []
        for link in testcase_links:
            matches = re.findall(r'Suites/(\d+)', link)
            ids.extend(matches)
        return ids

    def fetch_testcase_detail_urls(self, suite_id):
        url = f"{self.base_url}/test/Plans/{self.test_plan_id}/suites/{suite_id}/testcases?api-version=7.1"
        resp = requests.get(url, headers=self.headers)
        if resp.status_code != 200:
            print(f"Failed to fetch test cases for suite {suite_id}: {resp.status_code} {resp.text}")
            return []
        data = resp.json()
        case_urls = []
        for entry in data.get('value', []):
            tc_url = entry.get('testCase', {}).get('url')
            tc_id = entry.get('testCase', {}).get('id')
            if tc_url and tc_id:
                case_urls.append({'url': tc_url, 'id': tc_id, 'suite_id': suite_id})        
        return case_urls

    def fetch_title_from_url(self, test_case_info):
        try:
            resp = requests.get(test_case_info['url'], headers=self.headers)
            data = resp.json()
            title = data.get('fields', {}).get('System.Title')
            if title:
                # Build the Azure DevOps UI link for the test suite
                suite_link = (
                    f"https://{self.org}.visualstudio.com/{self.project}/_testPlans/define?planId={self.test_plan_id}&suiteId={test_case_info['suite_id']}"
                )
                return {
                    'Title': title,
                    'TestCaseId': test_case_info['id'],
                    'TestCaseUrl': test_case_info['url'],
                    'ProjectId': self.project,
                    'SuiteLink': suite_link
                }
        except Exception as e:
            print(f"Failed on {test_case_info['url']}: {e}")
        return None

    def fetch_all_titles(self):
        # Step 1: Get test suite testCases links
        suite_links = self.fetch_suite_testcase_links()
        # Step 2: Extract suite IDs
        suite_ids = self.extract_testsuite_ids(suite_links)

        # Step 3: Gather all test case REST URLs from each suite
        detail_infos = []
        for suite_id in suite_ids:
            infos = self.fetch_testcase_detail_urls(suite_id)
            detail_infos.extend(infos)
        print(f"Found {len(detail_infos)} test case URLs.")

        # Step 4: Fetch all titles in parallel
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            results = list(executor.map(self.fetch_title_from_url, detail_infos))
        
        # Filter out None results
        valid_results = [r for r in results if r]
        df = pd.DataFrame(valid_results)
        print(f"Collected {len(valid_results)} non-empty test cases.")
        return df

    def passData_toVectorize(self):
        """Main sync method with deduplication"""
        # Fetch test cases from Azure DevOps
        df = self.fetch_all_titles()
        
        if df.empty:
            print("No test cases found to sync.")
            return "No Data"
         # Initialize vectorizer
        retriever_obj = Vectorization()
         # Check if faiss_index exists, if not, build it
        faiss_index_path = os.path.join(os.getcwd(), "faiss_index")
        if not os.path.exists(faiss_index_path):
            print("FAISS index not found. Building new vector store...")
            docs = retriever_obj.to_documents(df)
            retriever_obj.build_vector_store(docs)
            print("FAISS index created.")
        else:
            print("FAISS index already exists.")
        # Save raw data for reference
        # df.to_excel(f"C://Users//S.Shanmugam3//Downloads//testcases_{self.project}.xlsx", index=False)
        
       
        
        # Load and process data
        df = retriever_obj.load_data(df)
        
        # Filter out already existing test cases using hashing
        new_df = retriever_obj.filter_new_testcases(df)
        
        if new_df.empty:
            print("No new test cases to add. All test cases already exist in vector database.")
            return "No New Data"
        
        print(f"Adding {len(new_df)} new test cases to vector database.")
        
        # Convert to documents
        docs = retriever_obj.to_documents(new_df)
        
        # Split documents if needed
        docs = retriever_obj.split_documents(docs)
        
        # Build/update vector store
        vectorDb = retriever_obj.build_vector_store(docs)
        
        # Save the FAISS index locally
        vectorDb.save_local(os.getcwd() + "/faiss_index")
        
        if os.path.exists(os.getcwd() + "/faiss_index"):
            return "Success"
        else:
            return "Failed"

    # def search_similar_testcases(self, query, k=5, similarity_threshold=0.7):
    #     """Search for similar test cases"""
    #     retriever_obj = Vectorization()
    #     results = retriever_obj.similarity_search(query, k=k, similarity_threshold=similarity_threshold)
        
    #     if results == "Failed":
    #         return "Vector database not found. Please sync test cases first."
        
    #     return results