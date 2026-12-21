"""Creates all tables in the database configured by DATABASE_URL. Run once when setting up,
and again any time a new model is added (this project doesn't use migrations yet - see the
README note on Alembic for when that becomes worth adding).

Usage (from backend/):  python -m scripts.init_db
"""

from app.database import Base, engine
from app import models  # noqa: F401  (import registers every model on Base.metadata)


def main():
    Base.metadata.create_all(bind=engine)
    print("All tables created (or already existed).")


if __name__ == "__main__":
    main()
