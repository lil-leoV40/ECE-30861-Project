import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "datasets" / "openimages"

with (DATA_DIR / "validation.csv").open(
    newline="", encoding="utf-8-sig"
) as file:
    ids = sorted({
        row["ImageID"]
        for row in csv.DictReader(file)
    })

# 같은 원본 목록이면 같은 20개를 선택
selected = random.Random(42).sample(ids, 20)

output = DATA_DIR / "image_ids.txt"
output.write_text(
    "".join(f"validation/{image_id}\n" for image_id in selected),
    encoding="utf-8",
)

print(f"Selected {len(selected)} images")
print(output)