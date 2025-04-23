import pandas as pd
import hashlib
from neo4j import GraphDatabase
import os
import logging

# Set up logging
logging.basicConfig(level=logging.INFO, 
                    format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger()

class GRIDataChecker:
    def __init__(self, uri, username, password):
        """Initialize the Neo4j connection"""
        self.driver = GraphDatabase.driver(uri, auth=(username, password))
        
    def close(self):
        """Close the Neo4j connection"""
        self.driver.close()
        
    def _calculate_pdf_hash(self, file_path):
        """Calculate hash of PDF file for comparison"""
        if not file_path or not os.path.exists(file_path):
            print('location not found')
            return None
            
        try:
            with open(file_path, 'rb') as f:
                file_hash = hashlib.sha256(f.read()).hexdigest()
                return file_hash
        except Exception as e:
            logger.error(f"Error calculating hash for {file_path}: {str(e)}")
            return None
    
    def _run_query(self, query, params=None):
        """Run a Cypher query with parameters"""
        with self.driver.session() as session:
            result = session.run(query, params or {})
            return list(result)
    
    def load_data(self, csv_path):
        """Load initial data from CSV into Neo4j"""
        # Read CSV file
        df = pd.read_csv(csv_path, keep_default_na=False)
        df = df.fillna('')
        
        # Process each row in the DataFrame
        for _, row in df.iterrows():
            title = row.get('File resource', '')
            file_path = row.get('Downloaded_File_Path', '')
            
            # Calculate file hash if path exists
            file_hash = self._calculate_pdf_hash(file_path) if file_path else None
            
            # Create nodes and relationships
            query = """
            MERGE (res:Resource {title: $title})
            SET res.category = $category,
                res.type = $type,
                res.language = $language,
                res.publication_date = $pub_date,
                res.file_path = $file_path,
                res.file_hash = $file_hash
            """
            
            params = {
                'title': title,
                'category': row.get('Category', ''),
                'type': row.get('Type', ''),
                'language': row.get('Language', ''),
                'pub_date': row.get('Publ. Date', ''),
                'file_path': file_path,
                'file_hash': file_hash
            }
            
            self._run_query(query, params)
        
        logger.info(f"Loaded {len(df)} resources into Neo4j")
        
    def check_for_updates(self, new_csv_path):
        """Check a new CSV file against existing data and update if PDFs have changed"""
        # Read new CSV file
        new_df = pd.read_csv(new_csv_path, keep_default_na=False)
        new_df = new_df.fillna('')
        
        # Track statistics
        updated = 0
        new = 0
        
        # Process each row in the new DataFrame
        for _, row in new_df.iterrows():
            title = row.get('File resource', '')
            file_path = row.get('Downloaded_File_Path', '')
            
            # Skip if no file path
            if not file_path:
                continue
                
            # Calculate new file hash
            new_file_hash = self._calculate_pdf_hash(file_path)
            if not new_file_hash:
                continue
            
            # Check if resource exists and get current hash
            query = "MATCH (r:Resource {title: $title}) RETURN r.file_hash AS file_hash"
            result = self._run_query(query, {'title': title})
            
            if not result:  # New resource
                # Create new resource
                create_query = """
                CREATE (res:Resource {
                    title: $title,
                    category: $category,
                    type: $type,
                    language: $language,
                    publication_date: $pub_date,
                    file_path: $file_path,
                    file_hash: $file_hash
                })
                """
                
                params = {
                    'title': title,
                    'category': row.get('Category', ''),
                    'type': row.get('Type', ''),
                    'language': row.get('Language', ''),
                    'pub_date': row.get('Publ. Date', ''),
                    'file_path': file_path,
                    'file_hash': new_file_hash
                }
                
                self._run_query(create_query, params)
                new += 1
                logger.info(f"Created new resource: {title}")
                
            else:  # Existing resource
                existing_hash = result[0]['file_hash']
                
                # Get publication date from current row
                current_pub_date = row.get('Publ. Date', '')
                
                # Get existing publication date from database
                pub_date_query = "MATCH (r:Resource {title: $title}) RETURN r.publication_date AS pub_date"
                pub_date_result = self._run_query(pub_date_query, {'title': title})
                existing_pub_date = pub_date_result[0]['pub_date'] if pub_date_result else ''
                
                # Check if PDF has changed or publication date has changed
                if existing_hash != new_file_hash or existing_pub_date != current_pub_date:
                    # Update resource with new hash and/or publication date
                    update_query = """
                    MATCH (r:Resource {title: $title})
                    SET r.file_hash = $new_hash,
                        r.file_path = $file_path,
                        r.publication_date = $pub_date
                    """
                    
                    params = {
                        'title': title,
                        'file_path': file_path,
                        'new_hash': new_file_hash,
                        'pub_date': current_pub_date
                    }
                    
                    self._run_query(update_query, params)
                    updated += 1
                    
                    if existing_hash != new_file_hash:
                        logger.info(f"Updated resource: {title} - PDF has changed")
                    if existing_pub_date != current_pub_date:
                        logger.info(f"Updated resource: {title} - Publication date changed from '{existing_pub_date}' to '{current_pub_date}'")
        
        # Check for resources that exist in the database but are not in the new CSV
        titles_in_new_csv = new_df['File resource'].tolist()
        
        removed_query = """
        MATCH (r:Resource) 
        WHERE NOT r.title IN $titles 
        RETURN r.title as title
        """
        
        removed_resources = self._run_query(removed_query, {'titles': titles_in_new_csv})
        removed = len(removed_resources)
        
        # Option 1: Delete removed resources
        if removed > 0:
            for resource in removed_resources:
                title = resource['title']
                delete_query = """
                MATCH (r:Resource {title: $title})
                DELETE r
                """
                self._run_query(delete_query, {'title': title})
                logger.info(f"Deleted resource: {title} - No longer in CSV")
        
        # Alternative Option 2: Mark as archived instead of deleting
        # Uncomment this and comment the above deletion code if you prefer to archive
        """
        if removed > 0:
            for resource in removed_resources:
                title = resource['title']
                archive_query = "MATCH (r:Resource {title: $title}) SET r.archived = true"
                self._run_query(archive_query, {'title': title})
                logger.info(f"Archived resource: {title} - No longer in CSV")
        """
        
        return {"new": new, "updated": updated, "removed": removed}

# Example usage
if __name__ == "__main__":
    # Connection details
    URI = "neo4j://localhost:7687"
    USERNAME = "neo4j"
    PASSWORD = "password"  # Replace with your password
    
    # Initialize checker
    checker = GRIDataChecker(URI, USERNAME, PASSWORD)
    
    try:
        # Load initial data
        checker.load_data("original_gri_standards.csv")
        
        # Check for updates
        stats = checker.check_for_updates("new_gri_standards.csv")
        print(f"PDF check complete: {stats['new']} new resources, {stats['updated']} updated PDFs")
            
    finally:
        checker.close()