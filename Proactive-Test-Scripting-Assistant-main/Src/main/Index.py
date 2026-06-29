import base64
import streamlit as st
import pandas as pd
import time
import sys
from update_vectorization import Vectorization
from  update_fetchTestSuite import AzureDevOpsTestcaseFetcher
import json
import os
import requests
os.environ["CUDA_VISIBLE_DEVICES"] = ""



# Custom CSS to change background color
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] {
        background-color: #ffcd00;
       

    }
     
    /* Input and textarea border color */
    textarea, .stTextInput > div > div > input {
        border: 2px solid white !important;      
        color: #333 !important;
        border-radius: 8px !important;
    }
    /* Button color */
    button, .stButton > button {
        background-color: #4CAF50 !important;
        color: white !important;
        border-radius: 8px !important;
        padding: 5px
        
        
    }
    button:hover, .stButton > button:hover {
        background-color: #388e3c !important;
        border: none !important;
    }

    /* Radio button custom color */
    [data-testid="stRadio"] label span {
        color: #4CAF50 !important;
        font-weight: bold;
    }
    /* Radio button circle color */
    [data-testid="stRadio"] input[type="radio"]:checked + div {
        border-color: #4CAF50 !important;
        background: #ffcd00 !important;
    }
   
    /* Selectbox custom color */
    [data-testid="stSelectbox"] .stSelectbox, .stSelectbox > div > div {
        border: 2px solid white !important;
        background-color: #f0f8ff !important;
        color: #333 !important;
        border-radius: 6px !important;
    }
    </style>
    """,
    unsafe_allow_html=True
)



# Get the absolute path of the current script
script_dir = os.path.dirname(os.path.abspath(__file__))
 
# Change current working directory to script location
os.chdir(script_dir)
 
# Load synced projects from JSON file
# def load_synced_projects(json_path=os.path.join(os.getcwd(), "synced_projects.json")):
#     if os.path.exists(json_path):
#         with open(json_path, "r") as f:
#             return json.load(f)
#     return []
def load_synced_projects(json_path="synced_projects.json"):
    if os.path.exists(json_path):
        with open(json_path, "r") as f:
            try:
                content = f.read().strip()
                if not content:
                    return []
                return json.loads(content)
            except json.JSONDecodeError:
                return []
    return []
def run_testcase_search():
    st.title("Proactive Test Scripting Assistant")
    # st.caption("Search Test case By Title")
    # In your run_testcase_search function
     # Initialize session state variables if not present
    if "last_query" not in st.session_state:
        st.session_state.last_query = ""
    if "last_project_id" not in st.session_state:
        st.session_state.last_project_id = ""
    projects = load_synced_projects()
    project_options = [p["project"] for p in projects]
    project_id = st.selectbox("Select Project ID", options=project_options)
    query = st.text_input("Search Test Case", placeholder="Test case Title", key="search_title", autocomplete="on", help="Enter the title of the test case then focus out or press enter or tab key for search results ")
    similarity_threshold = st.slider(
    "Select a range to set similarity percentage (multiples of 5)",
    min_value=5,
    max_value=100,
    step=5,
    value=5
    )
    similarity_threshold=similarity_threshold/100
    @st.dialog("Add Test Case")
    def Add_TestCase():
        st.write("Select project and testplan id to add a new test case")
        dialog_organization = st.selectbox("Organization", options=[p["org"] for p in projects], key="dialog_organization")
        dialog_project_id= st.selectbox("Select Project ID", options=project_options, key="dialog_project_id")
        dialog_test_plan_id = st.selectbox("Test Plan ID", options=[p["test_plan_id"] for p in projects], key="dialog_test_plan_id")
        dialog_test_case_title = st.text_input("Test Case Title", value=query, key="dialog_test_case_title")
        dialog_pat=st.text_input("Personal Access Token (PAT)", type="password", key="dialog_pat")
        if st.button("Add"):
            if dialog_project_id and dialog_test_plan_id and dialog_test_case_title and dialog_pat:
                auth = base64.b64encode(bytes(':'+dialog_pat, 'ascii')).decode('ascii')
                headers = {'Authorization': f'Basic {auth}', 'Content-Type': 'application/json'}
                payload = {
                    "suiteType": "staticTestSuite",
                    "name": "Proactive Assistant Test Suite",
                    "parentSuite": {
                                "id": str(int(dialog_test_plan_id)+1)
                            }
                }
                try:
                    with st.spinner("Adding TestCase..."):
                        # 1. Check if suite already exists (handle pagination)
                        suites = []
                        continuation_token = None
                        suite_id = None
                        while True:
                            url = f"https://dev.azure.com/{dialog_organization}/{dialog_project_id}/_apis/testplan/Plans/{dialog_test_plan_id}/suites?api-version=7.1"
                            if continuation_token:
                                url += f"&continuationToken={continuation_token}"
                            resp = requests.get(url, headers=headers)
                            if resp.status_code == 200:
                                data = resp.json()
                                suites.extend(data.get("value", []))
                                continuation_token = resp.headers.get("x-ms-continuationtoken")#data.get("continuationToken")
                                if not continuation_token:
                                    break
                            else:
                                break
                        for suite in suites:
                            # print(suite.get("name"))
                            if suite.get("name") == "Proactive Assistant Test Suite":
                                suite_id = suite.get("id")
                                st.success(f"Found existing Test Suite ID: {suite_id}")
                                break
                        # 2. If not found, create the suite
                        if not suite_id:
                            create_res = requests.post(
                                f"https://dev.azure.com/{dialog_organization}/{dialog_project_id}/_apis/testplan/Plans/{dialog_test_plan_id}/suites?api-version=7.1",
                                headers=headers,
                                json=payload)
                            if create_res.status_code == 200:
                                suite_id = create_res.json().get("id")
                                st.success(f"Test Suite ID: {suite_id}")
                            # else:
                            #     st.error("Failed to create test suite.")
                            #     st.error(create_res)
                            #     return
                        # 3. Create test case
                        testcase_headers = {'Authorization': f'Basic {auth}', 'Content-Type': 'application/json-patch+json'}
                        testcase_response = requests.post(
                            f"https://dev.azure.com/{dialog_organization}/{dialog_project_id}/_apis/wit/workitems/$Test%20Case?api-version=7.1",
                            headers=testcase_headers,
                            json=[{
                                "op": "add",
                                "path": "/fields/System.Title",
                                "value": dialog_test_case_title
                            }]
                        )
                        if testcase_response.status_code == 200:
                            test_case_id = testcase_response.json().get("id")
                            st.success("Test case created successfully!")
                        else:
                            st.error("Failed to create test case.")
                            return
                        # 4. Add test case to test suite
                        res = requests.post(
                            f"https://dev.azure.com/{dialog_organization}/{dialog_project_id}/_apis/test/Plans/{dialog_test_plan_id}/suites/{suite_id}/testcases/{test_case_id}?api-version=7.1",
                            headers=headers)
                        if res.status_code == 200:
                            st.success(f"Adding Test Case ID {test_case_id} to Suite ID {suite_id}")
                        else:
                            st.error("Failed to add test case to suite.")
                except Exception as e:
                    st.error(f"Error adding test case: {e}")
    if st.button("Add Test Case"):
            Add_TestCase()
 
    # Only run search if query or project_id changed and query is not empty
    if "last_similarity_threshold" not in st.session_state:
        st.session_state.last_similarity_threshold = None # or a default value, e.g., 0.7
    if query and (query != st.session_state.last_query or project_id != st.session_state.last_project_id or similarity_threshold != st.session_state.last_similarity_threshold):
        st.session_state.last_query = query
        st.session_state.last_project_id = project_id
        st.session_state.last_similarity_threshold = similarity_threshold

        with st.spinner('Searching Similar Test Cases...'):
            retrieve_testcase = Vectorization()
            results = retrieve_testcase.similarity_search(query, project_id=st.session_state.last_project_id,k=10, similarity_threshold=st.session_state.last_similarity_threshold,filter_contains=None)
            if results=="Failed":
                st.info("Please sync the ADO test cases to Db.Please visit Sync ADO Page")
            else:
               
                    # Print results
                # for i, doc in enumerate(results):
                #     print(f"Match {i+1}:")
                #     print(f"Title: {doc.metadata.get('Title')}")
                #     print(f"Content: {doc.page_content}")
                #     print("-"*80)
               
                time.sleep(2)  # Replace with actual search code
               
                # Extract multiple columns from results
                extracted_data = []
                for doc in results:
                    extracted_data.append({
                        'TestCase_ID': doc.metadata.get('TestCaseId'),
                        'TestCase_Title': doc.metadata.get('Title'),
                        'Project_ID': doc.metadata.get('ProjectId'),
                        'Test_Suite_Link': doc.metadata.get('SuiteLink'),  # Use SuiteLink here
                        # 'TestCase_URL': doc.metadata.get('TestCaseUrl'),
                        'Similarity_Score': doc.metadata.get('Similarity', 0.0)
                    })
               
                if extracted_data:
                    df = pd.DataFrame(extracted_data)
                    # This removes the old index column
                    df = df.reset_index(drop=True)
                    # Display the dataframe with clickable URLs
                    st.dataframe(
                        df,
                        hide_index=False,
                        use_container_width=False,
                        column_config={
                            "Test_Suite_Link": st.column_config.LinkColumn(
                                "Test Suite Link",
                                help="Click to open test suite in ADO",
                                display_text="Open Suite in ADO"
                            ),
                            "Similarity_Score": st.column_config.NumberColumn(
                                "Similarity Score",
                                help="Similarity score (higher is better)",
                                format="%.2f"
                            )
                        }
                    )
                else:
                   st.info("No matches found.")
 
 
 
def save_synced_project(org, project, test_plan_id, json_path=os.path.join(os.getcwd(), "synced_projects.json")):
    project_entry = {
        "org": org,
        "project": project,
        "test_plan_id": test_plan_id,
       
    }
    if os.path.exists(json_path):
        with open(json_path, "r") as f:
            try:
                content = f.read().strip()
                if not content:
                    projects = []
                else:
                    projects = json.loads(content)
            except json.JSONDecodeError:
                projects = []
    else:
        projects = []
 
    # Avoid duplicates based on project id
    if not any(p["project"] == project for p in projects):
        projects.append(project_entry)
        with open(json_path, "w") as f:
            json.dump(projects, f, indent=2)
   
 
def run_sync_ado_testplan():
    st.title("Sync ADO TestPlan")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        org = st.text_input("Organization", key="org")
    with col2:
        project = st.text_input("Project", key="project")
    with col3:
        TestPlan_Id = st.text_input("TestPlan_Id", key="TestPlan_Id")
    with col4:
        pat = st.text_input("PAT", key="pat", type="password")
   
    sync_btn = st.button("Sync Now")
    if sync_btn and org and project and TestPlan_Id and pat:
        Testcasefetcher_obj=AzureDevOpsTestcaseFetcher(org,project,TestPlan_Id,pat)
       
        with st.spinner("Syncing with Azure DevOps... 🔄"):
            try:
                result=Testcasefetcher_obj.passData_toVectorize()
            except ValueError as e:
                error_msg = str(e)
                if "401" in error_msg:
                    st.error("❌ Authentication failed. Please check your PAT token is valid and not expired.")
                elif "404" in error_msg:
                    st.error("❌ Resource not found. Please verify the Organization, Project name, and TestPlan ID are correct.")
                elif "403" in error_msg:
                    st.error("❌ Access denied. Your PAT token does not have sufficient permissions.")
                else:
                    st.error(f"❌ Sync failed: {error_msg}")
                return
            except Exception as e:
                st.error(f"❌ An unexpected error occurred: {str(e)}")
                return
            # Simulate long-running task
            for icon in ["⏳", "🔄", "💻", "🔃"]:
                st.write(icon)
                time.sleep(0.5)
            time.sleep(1)
        if result=="Failed":
            st.error("Sync is not completed.Please try once again or contact administrator!")
        else:
            st.success("Sync completed successfully!")
            save_synced_project(org, project, TestPlan_Id)
            st.balloons()
 
 
def main():
    st.set_page_config(page_title="Proactive Assistant", layout="wide")
   
    # Custom horizontal menu (top)
    menu = st.radio(
        "",
        options=["Sync ADO TestPlan","TestCase_search"],
        horizontal=True,
        index=0
    )
   
    st.markdown(
        "<style>div[data-testid='stHorizontalBlock'] div[role='radiogroup'] label {font-size: 18px;}</style>",
        unsafe_allow_html=True,
    )
 
    if menu == "TestCase_search":
        run_testcase_search()
    elif menu == "Sync ADO TestPlan":
        run_sync_ado_testplan()
       
 
if __name__ == "__main__":
    main()