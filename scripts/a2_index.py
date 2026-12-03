"""Build the A2 Qdrant index (embedded mode, data/offers/qdrant) from the frozen offer corpus."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from offres.encode import BgeM3  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.index import build_index, client  # noqa: E402

CORPUS = DATA / "offers" / "corpus_2026-12-02.jsonl"

if __name__ == "__main__":
    t = time.time()
    n = build_index(client(DATA / "offers" / "qdrant"), load_corpus(CORPUS), BgeM3())
    print(f"{n} chunks indexed in {time.time() - t:.0f} s")
