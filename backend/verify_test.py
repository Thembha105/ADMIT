import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from passlib.context import CryptContext
from app.models import User

load_dotenv()
engine = create_engine(os.getenv("DATABASE_URL"))
Session = sessionmaker(bind=engine)
db = Session()
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

# The exact credentials we expect to work
candidates = [
    ("admin", "ChangeMe123!"),
    ("test_convener", "TestConvener123!"),
    ("test_committee", "TestCommittee123!"),
]

for username, password in candidates:
    user = db.query(User).filter_by(username=username).first()
    if user is None:
        print(f"{username}: NOT FOUND")
        continue
    ok = pwd.verify(password, user.hashed_password)
    print(f"{username}: password match = {ok}")

db.close()