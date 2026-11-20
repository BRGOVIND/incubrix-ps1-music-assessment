import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from incubrix_music import generate_music

parser = argparse.ArgumentParser()
parser.add_argument("request", help="JSON request file")
parser.add_argument("output", help="Output directory")
args = parser.parse_args()
manifest = generate_music(json.loads(Path(args.request).read_text(encoding="utf-8")), args.output)
print(json.dumps({"output": args.output, "render_seconds": manifest["render_seconds"], "mastering": manifest["mastering"]}, indent=2))
