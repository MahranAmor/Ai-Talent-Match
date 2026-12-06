"""Download the three public Hugging Face models the app reads from the local cache (about 5 GB).

Pinned to the revisions the project was built and evaluated with, and only the files the app uses.
After this, the app runs offline: it loads them with local_files_only. data/models/bge-m3 is
converted from the BGE-M3 download on the first run (src/offres/encode.py, to_safetensors).

  python scripts/fetch_public_models.py
"""
from huggingface_hub import snapshot_download
from huggingface_hub.constants import HF_HUB_CACHE
from pathlib import Path

MODELS = {
    "BAAI/bge-m3": ("5617a9f61b028005a4858fdac845db406aefb181",
                    ["*.json", "1_Pooling/*", "pytorch_model.bin", "sentencepiece.bpe.model", "sparse_linear.pt"]),
    "BAAI/bge-reranker-v2-m3": ("953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
                                ["*.json", "model.safetensors", "sentencepiece.bpe.model"]),
    "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7": ("b5113eb38ab63efdd7f280f8c144ea8b13f978ce",
                                                                 ["*.json", "model.safetensors", "spm.model"]),
}


def main():
    for repo, (rev, patterns) in MODELS.items():
        print(f"{repo} @ {rev[:8]} ...", flush=True)
        snapshot_download(repo, revision=rev, allow_patterns=patterns)
        # the app asks for the default revision ("main"); point it at the pinned snapshot
        refs = Path(HF_HUB_CACHE) / ("models--" + repo.replace("/", "--")) / "refs"
        refs.mkdir(parents=True, exist_ok=True)
        (refs / "main").write_text(rev, encoding="utf-8")
    print("done")


if __name__ == "__main__":
    main()
