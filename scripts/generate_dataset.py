import argparse
import csv
import random

HEAD_TERMS = [
    "iphone", "ipad", "macbook", "android", "samsung galaxy", "pixel", "laptop",
    "headphones", "earbuds", "smart watch", "monitor", "keyboard", "mouse",
    "java tutorial", "python tutorial", "javascript", "react", "fastapi",
    "machine learning", "data structures", "system design", "leetcode",
    "best restaurants", "coffee near me", "pizza", "biryani", "sushi",
    "running shoes", "winter jacket", "office chair", "standing desk",
    "flight tickets", "hotels", "rental car", "weather", "news today",
    "stock price", "bitcoin price", "movie tickets", "netflix shows",
]
BRANDS = ["pro", "max", "ultra", "mini", "air", "plus", "se", "lite", "2024", "2025"]
CATEGORIES = ["charger", "case", "screen protector", "cover", "stand", "cable",
              "adapter", "review", "price", "specs", "deals", "coupon", "near me",
              "online", "cheap", "best", "vs", "alternative", "for beginners",
              "course", "pdf", "download", "free"]
MODIFIERS = ["", "best ", "cheap ", "buy ", "how to ", "top 10 ", "2025 ", "free "]


def generate(n: int, seed: int = 42):
    random.seed(seed)
    queries = {}
    for term in HEAD_TERMS:
        queries[term] = random.randint(50_000, 200_000)
        for b in BRANDS:
            queries[f"{term} {b}"] = random.randint(5_000, 80_000)
    for term in HEAD_TERMS:
        for cat in CATEGORIES:
            queries[f"{term} {cat}"] = random.randint(500, 40_000)
    # long tail with mostly small counts until we reach n unique queries
    while len(queries) < n:
        term = random.choice(HEAD_TERMS)
        mod = random.choice(MODIFIERS)
        tail = random.choice(BRANDS + CATEGORIES)
        extra = random.choice(["", " " + random.choice(CATEGORIES)])
        q = f"{mod}{term} {tail}{extra}".strip()
        if q not in queries:
            queries[q] = random.choice([1, 1, 1, 2, 2, 3, 5, 8, 13, 21, 50, 100])
    return queries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/queries.csv")
    ap.add_argument("--n", type=int, default=120_000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    queries = generate(args.n, args.seed)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["query", "count"])
        for q, c in sorted(queries.items(), key=lambda x: -x[1]):
            w.writerow([q, c])
    print(f"Wrote {len(queries)} queries to {args.out}")


if __name__ == "__main__":
    main()
