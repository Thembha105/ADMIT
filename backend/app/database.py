#Themba Shongwe 
#SHNTHE021
# database.py


from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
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

# Base = the shared declarative base every model in models.py inherits from.
# models.py does `from app.database import Base` — this is the one and only
# place Base should be defined. Never import Base FROM models.py into here;
# the dependency direction only goes this way.
Base = declarative_base()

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