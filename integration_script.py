import argparse
import logging
import os
import subprocess
import glob
from datetime import datetime

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("gri_integration.log"),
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
        
        # Find the most recently created table data CSV file
        script_dir = os.path.dirname(os.path.abspath(__file__))
        csv_pattern = os.path.join(script_dir, "gri_table_data_*.csv")
        csv_files = glob.glob(csv_pattern)
        
        if not csv_files:
            logger.error("No CSV files found after scraping")
            return None
            
        # Get the most recent CSV file
        latest_csv = max(csv_files, key=os.path.getctime)
        logger.info(f"Scraper completed successfully. Output CSV: {latest_csv}")
        return latest_csv
        
    except Exception as e:
        logger.error(f"Error running scraper: {e}")
        return None

def run_data_checker(csv_path, neo4j_uri, neo4j_username, neo4j_password, initialize=False):
    """Run the GRIDataChecker on the scraped CSV file"""
    logger.info(f"Running GRI Data Checker on {csv_path}")
    
    if not os.path.exists(csv_path):
        logger.error(f"CSV file not found: {csv_path}")
        return False
    
    try:
        # Import the GRIDataChecker
        from griDataChecker import GRIDataChecker
        
        # Initialize the checker
        checker = GRIDataChecker(neo4j_uri, neo4j_username, neo4j_password)
        
        try:
            if initialize:
                logger.info("Initializing database with new data")
                checker.load_data(csv_path)
                logger.info("Database initialized successfully")
            else:
                logger.info("Checking for updates")
                stats = checker.check_for_updates(csv_path)
                logger.info(f"Check complete: {stats['new']} new resources, {stats['updated']} updated resources, {stats['removed']} removed resources")
                
            return True
            
        finally:
            checker.close()
            
    except Exception as e:
        logger.error(f"Error running data checker: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Scrape GRI Resources and Check for Updates')
    parser.add_argument('--max-downloads', type=int, default=5, help='Maximum number of files to download')
    parser.add_argument('--neo4j-uri', default='neo4j://localhost:7687', help='Neo4j URI')
    parser.add_argument('--neo4j-username', default='neo4j', help='Neo4j username')
    parser.add_argument('--neo4j-password', required=True, help='Neo4j password')
    parser.add_argument('--init', action='store_true', help='Initialize database with CSV')
    parser.add_argument('--skip-scraping', action='store_true', help='Skip scraping and use the most recent CSV')
    parser.add_argument('--csv-path', help='Path to CSV file (only used with --skip-scraping)')
    
    args = parser.parse_args()
    
    csv_path = None
    
    if args.skip_scraping:
        if args.csv_path and os.path.exists(args.csv_path):
            csv_path = args.csv_path
            logger.info(f"Skipping scraping, using provided CSV: {csv_path}")
        else:
            # Find the most recent CSV file
            script_dir = os.path.dirname(os.path.abspath(__file__))
            csv_pattern = os.path.join(script_dir, "gri_table_data_*.csv")
            csv_files = glob.glob(csv_pattern)
            
            if csv_files:
                csv_path = max(csv_files, key=os.path.getctime)
                logger.info(f"Skipping scraping, using most recent CSV: {csv_path}")
            else:
                logger.error("No CSV files found and no specific CSV path provided")
                return False
    else:
        # Run the scraper
        csv_path = run_scraper(max_downloads=args.max_downloads)
        
        if not csv_path:
            logger.error("Failed to obtain CSV file from scraper")
            return False
    
    # Run the data checker
    success = run_data_checker(
        csv_path=csv_path,
        neo4j_uri=args.neo4j_uri,
        neo4j_username=args.neo4j_username,
        neo4j_password=args.neo4j_password,
        initialize=args.init
    )
    
    if success:
        logger.info("Integration completed successfully")
        return True
    else:
        logger.error("Integration failed")
        return False

if __name__ == "__main__":
    start_time = datetime.now()
    logger.info(f"Starting GRI Scraper and Data Checker Integration at {start_time}")
    
    result = main()
    
    end_time = datetime.now()
    duration = end_time - start_time
    logger.info(f"Integration {'succeeded' if result else 'failed'} - Total runtime: {duration}")
    
    exit(0 if result else 1)