import os
import tempfile
from pathlib import Path

_root = Path(tempfile.mkdtemp(prefix="zentriks-tests-"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_root / 'zentriks.db'}"
os.environ["ALLOWED_TARGETS"] = "127.0.0.1,localhost"
os.environ["DEMO_AGENT_URL"] = "http://127.0.0.1:9/invoke"
os.environ["DEMO_TOOLS_URL"] = "http://127.0.0.1:9"
os.environ["INGEST_SECRET"] = "test-ingest-secret"
os.environ["MAX_VUS"] = "20"
os.environ["MAX_TASKS"] = "1000"
os.environ["MAX_DURATION_SECONDS"] = "180"
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_PROVIDER"] = ""
