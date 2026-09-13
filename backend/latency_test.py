import time, os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()
engine = create_engine(os.getenv("DATABASE_URL"))

with engine.connect() as conn:
    # warm up first — the very first connection includes handshake cost
    conn.execute(text("SELECT 1"))

    start = time.perf_counter()
    for _ in range(20):
        conn.execute(text("SELECT 1"))
    avg_ms = (time.perf_counter() - start) / 20 * 1000

print(f"Average round-trip: {avg_ms:.0f}ms")
print(f"Estimated cost of 2,000 round-trips: {avg_ms * 2000 / 1000 / 60:.1f} minutes")