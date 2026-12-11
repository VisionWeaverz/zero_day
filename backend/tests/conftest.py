import os

import pytest

os.environ["DATABASE_URL"] = ""  # tests never need Postgres


@pytest.fixture(scope="session")
def state():
    from app import pipeline

    return pipeline.run(seed=42)
