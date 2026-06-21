import time
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.store import QueryStore


def show(store, now, label):
    print(f"\n[{label}]")
    print(f"  'iphone 15'    score = {store.score('iphone 15', now):>12,.0f}")
    print(f"  'iphone flash' score = {store.score('iphone flash', now):>12,.0f}")
    top = store.suggest('iphone', now=now)
    print(f"  suggest 'iphone' -> {[t['query'] for t in top[:3]]}")


def main():
    # short half-life so the decay is visible in a few seconds
    store = QueryStore(k=10, half_life=2.0, recency_weight=50000)
    store.add_query("iphone 15", count=85000)
    store.add_query("iphone flash", count=5)

    now = time.time()
    for _ in range(40):
        store.add_query("iphone flash", count=1, recent_bump=1.0, now=now)

    show(store, now, "t=0: spike just happened")
    show(store, now + 16.0, "t=+16s: ~8 half-lives later")
    print("\nspike falls back below the historically popular query once its recency decays")


if __name__ == "__main__":
    main()
