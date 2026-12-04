"""BGE-M3 dense + sparse encoder, without FlagEmbedding (it breaks the pinned transformers).

Dense: the normalised [CLS] vector. Sparse ("lexical weights"): relu(sparse_linear(h_t)) for every
token t, max-pooled per token id, special tokens removed, as in the BGE-M3 reference code.
"""
from __future__ import annotations

from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from transformers import AutoModel, AutoTokenizer

MODEL = "BAAI/bge-m3"
LOCAL = Path(__file__).resolve().parents[2] / "data" / "models" / "bge-m3"


def to_safetensors(dst: Path = LOCAL, model: str = MODEL) -> Path:
    """BAAI ships BGE-M3 as pytorch_model.bin only, which transformers refuses under torch < 2.6
    (CVE-2025-32434). Read it once with torch.load(weights_only=True) and save it as safetensors."""
    import shutil

    from safetensors.torch import save_file
    if (dst / "model.safetensors").exists():
        return dst
    src = Path(snapshot_download(model, local_files_only=True))
    dst.mkdir(parents=True, exist_ok=True)
    state = torch.load(src / "pytorch_model.bin", map_location="cpu", weights_only=True)
    save_file({k: v.contiguous() for k, v in state.items()}, str(dst / "model.safetensors"), metadata={"format": "pt"})
    for f in src.rglob("*"):
        if f.is_file() and f.name != "pytorch_model.bin":
            (dst / f.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dst / f.relative_to(src))
    return dst


def gpu_or_fail() -> str:
    """'cuda', or stop with the fix. A silent CPU fallback turned minutes into hours once (2026-12-03: the
    laptop's RTX 4050 did not come back after sleep). Set TALENTMATCH_ALLOW_CPU=1 to accept the CPU."""
    import os
    if torch.cuda.is_available():
        return "cuda"
    if os.environ.get("TALENTMATCH_ALLOW_CPU") == "1":
        return "cpu"
    raise RuntimeError("No CUDA GPU visible. The RTX 4050 usually drops out after sleep: restart the laptop "
                       "(check Device Manager shows it without a warning). To run on the CPU anyway, slowly, "
                       "set TALENTMATCH_ALLOW_CPU=1.")


class BgeM3:
    def __init__(self, model: str | Path = LOCAL, device: str | None = None, max_length: int = 1024):
        path = to_safetensors() if Path(model) == LOCAL else Path(model)
        self.device = device or gpu_or_fail()
        self.tok = AutoTokenizer.from_pretrained(path)
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModel.from_pretrained(path, torch_dtype=dtype).to(self.device).eval()
        self.sparse = torch.nn.Linear(self.model.config.hidden_size, 1)
        self.sparse.load_state_dict(torch.load(path / "sparse_linear.pt", map_location="cpu", weights_only=True))
        self.sparse = self.sparse.to(self.device, dtype).eval()
        self.special = set(self.tok.all_special_ids)
        self.max_length = max_length

    @torch.no_grad()
    def encode(self, texts: list[str], batch_size: int = 8) -> tuple[list[list[float]], list[dict[int, float]]]:
        order =sorted(range(len(texts)), key=lambda i: -len(texts[i]))  # similar lengths per batch
        out_d, out_s = [None] * len(texts), [None] * len(texts)
        for b in range(0, len(order), batch_size):
            idx = order[b:b + batch_size]
            enc = self.tok([texts[i] for i in idx], padding=True, truncation=True, max_length=self.max_length,
                           return_tensors="pt").to(self.device)
            h = self.model(**enc).last_hidden_state
            d = torch.nn.functional.normalize(h[:, 0].float(), dim=-1).cpu().tolist()
            w = torch.relu(self.sparse(h)).squeeze(-1).float().cpu()
            ids = enc["input_ids"].cpu()
            for j, i in enumerate(idx):
                out_d[i] = d[j]
                lw: dict[int, float] = {}
                for t, x in zip(ids[j].tolist(), w[j].tolist()):
                    if t not in self.special and x > 0:
                        lw[t] = max(lw.get(t, 0.0), x)
                out_s[i] = lw
        return out_d, out_s
