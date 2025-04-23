import argparse
import logging
import os
import subprocess
from datetime import datetime

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("gri_workflow.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger()

def run_scraper(max_downloads=5):
    """Run the GRI scraper and return the path to the output CSV"""
    logger.info("Starting GRI scraper")
    
    try:
        # Import the scraper module
        import gri3
        
        # Run the scraper function with the specified max downloads
        success = gri3.scrape_gri_resource_table_and_download(max_downloads=max_downloads)
        
        if not success:
            logger.error("Scraper failed to complete successfully")
            return None
        
        # Find the most recently created resources CSV file
        script_dir = os.path.dirname(os.path.abspath(__file__))
        csv_files = [f for f in os.listdir(script_dir) if f.startswith("gri_resources_") and f.endswith(".csv")]
        
        if not csv_files:
            logger.error("No CSV files found after scraping")
            return None
            
        # Get the most recent CSV file
        latest_csv = max(csv_files, key=lambda f: os.path.getctime(os.path.join(script_dir, f)))
        latest_csv_path = os.path.join(script_dir, latest_csv)
        
        logger.info(f"Scraper completed successfully. Output CSV: {latest_csv_path}")
        return latest_csv_path
        
    except Exception as e:
        logger.error(f"Error running scraper: {e}")
        return None

def run_neo4j_update(csv_path, neo4j_password, initialize=False):
    """Run the GRIDataChecker to update Neo4j database"""
    logger.info(f"Running GRI Data Checker on {csv_path}")
    
    try:
        cmd = [
            "python", "initialize_Script.py",
            "--password", neo4j_password,
            "--csv", csv_path
        ]
        
        if initialize:
            cmd.append("--init")
            
        logger.info(f"Executing command: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            logger.info("Neo4j update completed successfully")
            logger.info(result.stdout)
            return True
        else:
            logger.error(f"Neo4j update failed with exit code {result.returncode}")
            logger.error(result.stderr)
            return False
            
    except Exception as e:
        logger.error(f"Error running Neo4j update: {e}")
        return False

def run_kg_builder(csv_path, max_pdfs=None, no_sync=False):
    """Run the Knowledge Graph Builder on the CSV data"""
    logger.info(f"Building Knowledge Graphs from {csv_path}")
    
    try:
        cmd = [
            "python", "auto_kg_builder.py",
            "--csv", csv_path
        ]
        
        if max_pdfs:
            cmd.extend(["--max-pdfs", str(max_pdfs)])
            
        if no_sync:
            cmd.append("--no-sync")
            
        logger.info(f"Executing command: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            logger.info("Knowledge Graph builder completed successfully")
            logger.info(result.stdout)
            return True
        else:
            logger.error(f"Knowledge Graph builder failed with exit code {result.returncode}")
            logger.error(result.stderr)
            return False
            
    except Exception as e:
        logger.error(f"Error running Knowledge Graph builder: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Complete GRI Workflow: Scrape, Update Neo4j, Build Knowledge Graphs')
    parser.add_argument('--max-downloads', type=int, default=5, help='Maximum number of files to download')
    parser.add_argument('--neo4j-password', required=True, help='Neo4j password')
    parser.add_argument('--skip-scraping', action='store_true', help='Skip scraping and use the most recent CSV')
    parser.add_argument('--csv-path', help='Path to CSV file (only used with --skip-scraping)')
    parser.add_argument('--init-neo4j', action='store_true', help='Initialize Neo4j database (first run)')
    parser.add_argument('--max-kg-pdfs', type=int, help='Maximum number of PDFs to process for knowledge graphs')
    parser.add_argument('--skip-neo4j', action='store_true', help='Skip Neo4j update step')
    parser.add_argument('--skip-kg', action='store_true', help='Skip Knowledge Graph building step')
    parser.add_argument('--no-sync-kg', action='store_true', help='Do not remove KGs for resources deleted from CSV')
    parser.add_argument('--delete-resource', help='Delete knowledge graph for a specific resource title')
    
    args = parser.parse_args()
    
    csv_path = None
    
    # Step 1: Scraping (if not skipped)
    if not args.skip_scraping:
        csv_path = run_scraper(max_downloads=args.max_downloads)
        if not csv_path:
            logger.error("Failed to obtain CSV file from scraper. Workflow halted.")
            return False
    else:
        if args.csv_path and os.path.exists(args.csv_path):
            csv_path = args.csv_path
            logger.info(f"Skipping scraping, using provided CSV: {csv_path}")
        else:
            # Find the most recent CSV file
            script_dir = os.path.dirname(os.path.abspath(__file__))
            csv_files = [f for f in os.listdir(script_dir) if f.startswith("gri_table_data_") and f.endswith(".csv")]
            
            if csv_files:
                latest_csv = max(csv_files, key=lambda f: os.path.getctime(os.path.join(script_dir, f)))
                csv_path = os.path.join(script_dir, latest_csv)
                logger.info(f"Skipping scraping, using most recent CSV: {csv_path}")
            else:
                logger.error("No CSV files found and no specific CSV path provided")
                return False
    
    # Step 2: Update Neo4j Database (if not skipped)
    if not args.skip_neo4j:
        neo4j_success = run_neo4j_update(
            csv_path=csv_path,
            neo4j_password=args.neo4j_password,
            initialize=args.init_neo4j
        )
        
        if not neo4j_success:
            logger.error("Neo4j update failed. Continuing with workflow...")
            # Don't return False here to allow the KG building to continue
    
    # Step 3: Build Knowledge Graphs (if not skipped)
    if not args.skip_kg:
        # Handle explicit resource deletion if requested
        if args.delete_resource:
            try:
                cmd = [
                    "python", "auto_kg_builder.py",
                    "--delete-resource", args.delete_resource
                ]
                
                logger.info(f"Executing command: {' '.join(cmd)}")
                result = subprocess.run(cmd, capture_output=True, text=True)
                
                if result.returncode == 0:
                    logger.info(f"Successfully deleted knowledge graph for {args.delete_resource}")
                else:
                    logger.error(f"Failed to delete knowledge graph for {args.delete_resource}")
            except Exception as e:
                logger.error(f"Error deleting knowledge graph: {e}")
        else:
            # Build knowledge graphs from CSV
            kg_success = run_kg_builder(
                csv_path=csv_path,
                max_pdfs=args.max_kg_pdfs,
                no_sync=args.no_sync_kg
            )
            
            if not kg_success:
                logger.error("Knowledge Graph building failed")
                return False
    
    logger.info("GRI workflow completed successfully")
    return True

if __name__ == "__main__":
    start_time = datetime.now()
    logger.info(f"Starting GRI Workflow at {start_time}")
    
    result = main()
    
    end_time = datetime.now()
    duration = end_time - start_time
    logger.info(f"Workflow {'succeeded' if result else 'failed'} - Total runtime: {duration}")
    
    exit(0 if result else 1)