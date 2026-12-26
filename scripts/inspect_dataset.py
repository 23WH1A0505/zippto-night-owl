from __future__ import annotations

import csv
import json
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
URL = (
    "https://d2ufls9ug2ki79.cloudfront.net/uploaded/"
    "1797833337810-zippto_night_owl_v1.1.zip"
)


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    archive_path = RAW / "zippto_night_owl_v1.1.zip"
    if not archive_path.exists():
        print(f"Downloading dataset to {archive_path}")
        urllib.request.urlretrieve(URL, archive_path)

    with zipfile.ZipFile(archive_path) as archive:
        raw_root = RAW.resolve()
        for info in archive.infolist():
            target = (RAW / info.filename).resolve()
            if target != raw_root and raw_root not in target.parents:
                raise ValueError(f"Unsafe path in dataset archive: {info.filename}")
        archive.extractall(RAW)
        print("Dataset files:")
        for info in archive.infolist():
            print(f"- {info.filename} ({info.file_size:,} bytes)")

    for path in sorted(RAW.rglob("*")):
        if not path.is_file() or path == archive_path:
            continue
        if path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                header = next(reader, [])
                sample = next(reader, [])
            print(f"\nCSV {path.relative_to(RAW)}")
            print("  columns:", json.dumps(header, ensure_ascii=False))
            print("  sample:", json.dumps(sample, ensure_ascii=False))
        elif path.suffix.lower() == ".json":
            try:
                content = json.loads(path.read_text(encoding="utf-8"))
                print(f"\nJSON {path.relative_to(RAW)}")
                print(json.dumps(content, indent=2, ensure_ascii=False)[:5000])
            except json.JSONDecodeError as error:
                print(f"\nUnable to parse {path.relative_to(RAW)}: {error}")
        elif path.name.lower() == "questions.md":
            print(f"\n{path.read_text(encoding='utf-8')}")


if __name__ == "__main__":
    main()
