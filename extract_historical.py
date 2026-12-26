import tarfile
import shutil
from pathlib import Path

source = Path(r"E:\sportspulse-core\nba-historical-source\datasets")
target = Path(r"E:\sportspulse-core\data\raw")
target.mkdir(parents=True, exist_ok=True)

files = {
    "nbastatsv3_2024.tar.xz": "nbastatsv3_2024.csv",
    "pbpstats_2024.tar.xz": "pbpstats_2024.csv",
}

for archive, output in files.items():
    archive_path = source / archive
    output_path = target / output

    with tarfile.open(archive_path, "r:xz") as tar:
        members = [m for m in tar.getmembers() if m.isfile()]
        if len(members) != 1:
            raise RuntimeError(
                f"Expected one file in {archive}, found {len(members)}"
            )

        with tar.extractfile(members[0]) as src:
            with output_path.open("wb") as dst:
                shutil.copyfileobj(src, dst)

    print(f"Extracted: {output_path}")

print("\nHistorical extraction complete.")
