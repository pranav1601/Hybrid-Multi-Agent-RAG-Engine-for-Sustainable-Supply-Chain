import argparse
from griDataChecker import GRIDataChecker

def main():
    parser = argparse.ArgumentParser(description='Check for PDF updates in GRI Standards')
    parser.add_argument('--uri', default='neo4j://localhost:7687', help='Neo4j URI')
    parser.add_argument('--username', default='neo4j', help='Neo4j username')
    parser.add_argument('--password', required=True, help='Neo4j password')
    parser.add_argument('--csv', required=True, help='Path to new CSV file')
    parser.add_argument('--init', action='store_true', help='Initialize database with CSV')
    
    args = parser.parse_args()
    
    checker = GRIDataChecker(args.uri, args.username, args.password)
    
    try:
        if args.init:
            print(f"Initializing database with {args.csv}")
            checker.load_data(args.csv)
            print("Database initialized successfully")
        else:
            print(f"Checking for updates in {args.csv}")
            stats = checker.check_for_updates(args.csv)
            print(f"Check complete: {stats['new']} new resources, {stats['updated']} updated resources (PDF or publication date changes)")
    finally:
        checker.close()

if __name__ == "__main__":
    main()