"""Export the exact running FastAPI route table as OpenAPI 3.1 YAML."""

import sys
from pathlib import Path

import yaml

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from incubrix_music.api import app

(root / "openapi.yaml").write_text(yaml.safe_dump(app.openapi(), sort_keys=False, allow_unicode=True), encoding="utf-8")
print(root / "openapi.yaml")
