
import tarfile
import csv
import hashlib
from collections import Counter

FILES = {
    "NBA Stats V3": (
        r"E:\sportspulse-core\nba-historical-source\datasets\nbastatsv3_2024.tar.xz",
        "gameId",
    ),
    "PBP Stats": (
        r"E:\sportspulse-core\nba-historical-source\datasets\pbpstats_2024.tar.xz",
        "GAMEID",
    ),
}

def audit(label, archive, game_col):
    print("\n" + "=" * 70)
    print(label)
    print("=" * 70)

    exact_rows = Counter()
    candidate_keys = Counter()
    games = set()
    rows_count = 0

    with tarfile.open(archive, "r:xz") as tar:
        member = tar.getmembers()[0]

        with tar.extractfile(member) as f:
            reader = csv.DictReader(
                line.decode("utf-8-sig") for line in f
            )

            for row in reader:
                rows_count += 1
                games.add(row.get(game_col, "").strip())

                # Exact row fingerprint
                serialized = repr(sorted(row.items()))
                digest = hashlib.sha256(
                    serialized.encode("utf-8")
                ).hexdigest()
                exact_rows[digest] += 1

                # Candidate identifiers; diagnostic only
                if label == "NBA Stats V3":
                    key = (
                        row.get("gameId"),
                        row.get("actionId"),
                    )
                else:
                    key = (
                        row.get("GAMEID"),
                        row.get("PERIOD"),
                        row.get("STARTTIME"),
                        row.get("ENDTIME"),
                        row.get("STARTTYPE"),
                        row.get("DESCRIPTION"),
                    )

                candidate_keys[key] += 1

    exact_duplicate_groups = sum(
        count > 1 for count in exact_rows.values()
    )
    exact_extra_rows = sum(
        count - 1 for count in exact_rows.values() if count > 1
    )

    candidate_duplicate_groups = sum(
        count > 1 for count in candidate_keys.values()
    )

    print("Rows:", rows_count)
    print("Unique games:", len(games))
    print("Exact duplicate groups:", exact_duplicate_groups)
    print("Exact duplicate extra rows:", exact_extra_rows)
    print("Candidate key duplicate groups:", candidate_duplicate_groups)

for label, (archive, game_col) in FILES.items():
    audit(label, archive, game_col)
