import os

import pytest

os.environ["DATABASE_URL"] = ""  # tests never need Postgres
os.environ["ZEROLEAK_LOCKS_FILE"] = ""  # account locks stay in memory during tests


@pytest.fixture(scope="session")
def state():
    from app import pipeline

    return pipeline.run(seed=42)
