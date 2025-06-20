import requests

# Base URL for the API
base_url = "http://localhost:8000"

# Step 1: Scrape GRI resources
response = requests.post(f"{base_url}/scrape", params={"max_downloads": 5})
if response.status_code == 200:
    csv_path = response.json()["csv_path"]
    print(f"Scraped resources to: {csv_path}")
else:
    print("Scraping failed:", response.json())
    exit(1)
print(csv_path)

# Step 2: Update Neo4j database
response = requests.post(f"{base_url}/update-neo4j", 
                         params={"csv_path": csv_path, 
                                 "neo4j_password": "",
                                 "initialize": False})
if response.status_code != 200:
    print("Neo4j update failed:", response.json())
    exit(1)
print("Neo4j database updated successfully")

# Step 3: Build knowledge graphs
response = requests.post(f"{base_url}/build-kg", 
                         params={"csv_path": csv_path, "max_pdfs": 1}, timeout = 1800)
if response.status_code != 200:
    print("Knowledge graph building failed:", response.json())
    exit(1)
print("Knowledge graphs built successfully")

# Step 4: Reload the agent with new knowledge graphs
response = requests.post(f"{base_url}/reload-agent")
if response.status_code != 200:
    print("Agent reload failed:", response.json())
    exit(1)
print("Agent reloaded successfully")

# Now query the system
query = "What are the key GRI sustainability reporting requirements?"
response = requests.get(f"{base_url}/query", params={"user_query": query})
if response.status_code == 200:
    result = response.json()
    print("\nQuery Result:")
    print(result["response"]["best_response"])
else:
    print("Query failed:", response.json())