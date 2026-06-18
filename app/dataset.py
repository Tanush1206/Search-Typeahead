import csv
from .store import QueryStore


def load_dataset(path: str, store: QueryStore) -> int:
    n = 0
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        # if the first row is actually data (not a header), ingest it too
        if header and len(header) >= 2 and header[1].strip().isdigit():
            if _ingest_row(header, store):
                n += 1
        for row in reader:
            if _ingest_row(row, store):
                n += 1
    return n


def _ingest_row(row, store: QueryStore) -> bool:
    if len(row) < 2:
        return False
    query = row[0].strip().lower()
    try:
        count = int(row[1])
    except ValueError:
        return False
    if not query:
        return False
    store.add_query(query, count=count)
    return True
