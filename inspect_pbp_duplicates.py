
import tarfile
import csv
import hashlib
from collections import Counter

ARCHIVE = (
    r"E:\sportspulse-core\nba-historical-source"
    r"\datasets\pbpstats_2024.tar.xz"
)

def read_rows():
    with tarfile.open(ARCHIVE, "r:xz") as tar:
        member = tar.getmembers()[0]
        with tar.extractfile(member) as f:
            reader = csv.DictReader(
                line.decode("utf-8-sig") for line in f
            )
            for row in reader:
                yield row

def fingerprint(row):
    return hashlib.sha256(
        repr(sorted(row.items())).encode("utf-8")
    ).hexdigest()

def candidate_key(row):
    return (
        row.get("GAMEID"),
        row.get("PERIOD"),
        row.get("STARTTIME"),
        row.get("ENDTIME"),
        row.get("STARTTYPE"),
        row.get("DESCRIPTION"),
    )

print("Pass 1: counting repeated records...")
exact_counts = Counter()
candidate_counts = Counter()

for row in read_rows():
    exact_counts[fingerprint(row)] += 1
    candidate_counts[candidate_key(row)] += 1

exact_duplicates = {
    key for key, count in exact_counts.items() if count > 1
}
candidate_duplicates = {
    key for key, count in candidate_counts.items() if count > 1
}

print("\nExact duplicate groups:", len(exact_duplicates))
print("Exact duplicate extra rows:",
      sum(exact_counts[k] - 1 for k in exact_duplicates))

print("\nCandidate duplicate groups:", len(candidate_duplicates))

print("\nPass 2: collecting examples...")
exact_examples = []
candidate_examples = {}

for row in read_rows():
    fp = fingerprint(row)
    ck = candidate_key(row)

    if fp in exact_duplicates and len(exact_examples) < 5:
        exact_examples.append(row)

    if ck in candidate_duplicates:
        bucket = candidate_examples.setdefault(ck, [])
        if len(bucket) < 3 and len(candidate_examples) <= 5:
            bucket.append(row)

print("\n--- EXACT DUPLICATE EXAMPLES ---")
for row in exact_examples:
    print(row)

print("\n--- CANDIDATE KEY COLLISION EXAMPLES ---")
for key, rows in list(candidate_examples.items())[:5]:
    print("\nKEY:", key)
    for row in rows:
        print(row)
