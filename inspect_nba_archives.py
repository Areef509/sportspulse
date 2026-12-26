import tarfile
import csv

archives = [
    r"E:\nba-historical-source\datasets\nbastatsv3_2024.tar.xz",
    r"E:\nba-historical-source\datasets\pbpstats_2024.tar.xz",
]

for archive in archives:
    print("\n" + "=" * 80)
    print("ARCHIVE:", archive)

    with tarfile.open(archive, "r:xz") as tar:
        member = tar.getmembers()[0]
        with tar.extractfile(member) as f:
            reader = csv.reader(
                (line.decode("utf-8-sig") for line in f)
            )
            header = next(reader)
            print("\nCOLUMNS:", len(header))
            print(header)

            for i, row in zip(range(2), reader):
                print(f"\nSAMPLE ROW {i + 1}:")
                print(dict(zip(header, [v[:100] for v in row])))
