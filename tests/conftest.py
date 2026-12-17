import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("BANTIN_DATA", tempfile.mkdtemp(prefix="bantin-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
