"""Pack what the app needs at run time and git does not hold, for a fresh clone on another PC.

The list comes from tracing every file the app opened while every screen was used (profile, offers,
fit, application, A6 draft and rewrite, A7 ranking and summary, A8, annotation). It holds the
project's trained models, ESCO, the public offers and the synthetic demo CVs. No real CV:
data/incoming, data/fresh, data/runs and the annotation answers are never packed, and the script
stops if a packed path looks like one of them.

  python scripts/pack_runtime.py [OUT_DIR]          # light (default): parts of < 1.9 GB, ~3 GB in all;
                                                    # the public models come from scripts/fetch_public_models.py
  python scripts/pack_runtime.py [OUT_DIR] --full   # one zip that also holds the public models (~8 GB)

On the other PC: unzip every part at the root of the clone (see LISEZMOI_PACK.txt inside).
"""
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
HF = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
PART_MAX = 1.9e9

FILES = [
    "models/stage2_crf.pkl", "models/skills.json", "models/esco_link.json",
    "models/a3_lgbm_seed42.txt", "models/a3_lgbm_seed43.txt", "models/a3_lgbm_seed44.txt",
    "esco/esco_occupations.jsonl", "esco/esco_skills.jsonl",
    "offers/corpus_2026-12-02.jsonl", "offers/eval/queries.json",
    "a7/features_dev.json", "a7/features_test.json",
    "output/manifest.csv",
    "annotation/items.json", "annotation/claude.json",
]
GLOBS = [
    "offers/corpus_2026-12-02.e5_esco.*.npy",   # dense index cache, saves a 4-min build on CPU
    "models/esco_index_e5_esco/*.npy",
]
DIRS = ["models/e5_esco", "models/ner_mdeberta", "offers/eval/profiles", "data/profiles", "output/fr", "output/en"]
FULL_DIRS = ["models/bge-m3"]                  # light: rebuilt from the BGE-M3 download on first run
HF_MODELS = ["models--BAAI--bge-reranker-v2-m3", "models--MoritzLaurer--mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"]
NEVER = ("incoming", "fresh", "runs", "answers", "kaggle", "profiles_out", "apify")
STORED = {".safetensors", ".bin", ".npy", ".pt", ".pdf", ".pkl", ".onnx"}   # already dense: no compression

STEPS = """1. git clone https://github.com/MahranAmor/Ai-Talent-Match.git (ou git pull dans un clone existant, branche mahrane).
2. Dezipper {parts} A LA RACINE du clone (fusionner les dossiers) : data/ se remplit.
3. Environnement Python 3.12 :
     python -m venv .venv
     .venv\\Scripts\\python -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu121
     .venv\\Scripts\\python -m pip install -e ".[dev,ner,link,offres,ui]"
   Sans GPU NVIDIA, installer torch sans l'option --index-url (version CPU) : tout marche, plus lentement.
4. {models}
5. Installer Ollama (ollama.com) puis : ollama pull qwen2.5
6. Front end (une fois) : cd frontend ; npm install ; npm run build ; cd ..
7. Lancer : ollama serve (autre terminal), puis
     .venv\\Scripts\\uvicorn service.api:app --app-dir src --port 8000
   et ouvrir http://localhost:8000
"""
MODELS_LIGHT = ("Modeles publics (environ 5 Go, depuis Hugging Face, une seule fois) :\n"
                "     .venv\\Scripts\\python scripts\\fetch_public_models.py\n"
                "   Le premier lancement convertit ensuite BGE-M3 dans data/models/bge-m3 (une minute).")
MODELS_FULL = ("Copier le contenu de hf_cache/hub/ dans %USERPROFILE%\\.cache\\huggingface\\hub\\\n"
               "   (creer le dossier s'il n'existe pas).")


def entries(full: bool):
    out = [DATA / f for f in FILES]
    for g in GLOBS:
        out += sorted(DATA.glob(g))
    for d in DIRS + (FULL_DIRS if full else []):
        out += sorted(p for p in (DATA / d).rglob("*") if p.is_file())
    if full:
        for m in HF_MODELS:
            for sub in ("refs", "snapshots"):      # snapshots hold the files (symlinks are followed); skip blobs
                out += sorted(p for p in (HF / m / sub).rglob("*") if p.is_file())
    return out


def arcname(p: Path) -> str:
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return "hf_cache/hub/" + p.relative_to(HF).as_posix()


def split(files: list[Path]) -> list[list[Path]]:
    """Greedy, largest first, into parts under PART_MAX (a single file larger than that gets its own part)."""
    parts: list[list[Path]] = []
    sizes: list[int] = []
    for p in sorted(files, key=lambda p: -p.stat().st_size):
        s = p.stat().st_size
        i = next((i for i, t in enumerate(sizes) if t + s <= PART_MAX), None)
        if i is None:
            parts.append([])
            sizes.append(0)
            i = len(parts) - 1
        parts[i].append(p)
        sizes[i] += s
    return parts


def write(dest: Path, files: list[Path], readme: str) -> None:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr("LISEZMOI_PACK.txt", readme)
        for p in sorted(files):
            z.write(p, arcname(p), compress_type=zipfile.ZIP_STORED if p.suffix in STORED else zipfile.ZIP_DEFLATED)
    print(f"  {dest} ({dest.stat().st_size / 1e9:.2f} GB, {len(files)} files)")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    full = "--full" in sys.argv
    out = Path(args[0]) if args else ROOT.parent
    files = entries(full)
    missing = [p for p in files if not p.exists()]
    if missing:
        sys.exit("missing:\n" + "\n".join(map(str, missing)))
    for p in files:
        if set(arcname(p).split("/")) & set(NEVER):
            sys.exit(f"refusing to pack {p}")
    print(f"{len(files)} files, {sum(p.stat().st_size for p in files) / 1e9:.2f} GB")
    head = "TalentMatch AI : fichiers d'execution (modeles, ESCO, offres, CV de demonstration synthetiques).\n" \
           "Aucun CV reel n'est dans ce paquet.\n\n"
    if full:
        write(out / "TalentMatch_pack.zip", files, head + STEPS.format(parts="ce zip", models=MODELS_FULL))
        return
    parts = split(files)
    names = [f"TalentMatch_pack_part{i}of{len(parts)}.zip" for i in range(1, len(parts) + 1)]
    readme = head + STEPS.format(parts="les " + str(len(parts)) + " parties (" + ", ".join(names) + ")", models=MODELS_LIGHT)
    for name, part in zip(names, parts):
        write(out / name, part, readme)


if __name__ == "__main__":
    main()
