import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from incubrix_music import regenerate_stem

parser = argparse.ArgumentParser()
parser.add_argument("output", help="Existing output directory")
parser.add_argument("stem", choices=("drums", "bass", "harmony", "melody"))
parser.add_argument("seed", type=int)
args = parser.parse_args()
manifest = regenerate_stem(args.output, args.stem, args.seed)
print(json.dumps({"stem_revisions": manifest["stem_revisions"], "mastering": manifest["mastering"]}, indent=2))
