# save as hash_test.py
from passlib.context import CryptContext
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
h = pwd.hash("ChangeMe123!")
print("hashed ok:", h[:20])
print("verify ok:", pwd.verify("ChangeMe123!", h))