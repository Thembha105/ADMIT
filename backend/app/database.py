#Themba Shongwe 
#SHNTHE021
# database.py


from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
import os

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
# Format: postgresql://user:password@localhost:5432/admit_db

engine = create_engine(
    DATABASE_URL,
    echo=False,  # Set True to see SQL queries in console (debugging)
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

def get_db():
    """Dependency for FastAPI routes — provides DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
# Create all tables (first time only)
# from app.models import Base
# Base.metadata.create_all(bind=engine)