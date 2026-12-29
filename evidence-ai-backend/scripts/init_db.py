import sys
from app.database.connection import engine, check_db_connection
from app.database.base import Base
import app.models  # Ensure all models are imported before Base.metadata.create_all
from app.core.logging import logger


def init_db():
    logger.info("Connecting to database...")
    db_status = check_db_connection()
    if db_status.get("status") != "connected":
        logger.error(f"Failed to establish database connection ({db_status.get('message')}). Aborting init.")
        sys.exit(1)
        
    logger.info("Creating all database tables via Base.metadata.create_all...")
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables initialized successfully!")


if __name__ == "__main__":
    init_db()

