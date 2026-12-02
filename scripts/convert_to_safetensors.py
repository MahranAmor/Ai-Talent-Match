"""Make a local safetensors copy of a Hugging Face model published only as pytorch_model.bin.

transformers >= 4.5x refuses to load .bin weights with torch < 2.6 (a torch.load vulnerability),
and this GPU driver (CUDA 12.2) keeps the project on torch 2.5.1. The official weights are read
once with torch.load(weights_only=True), which loads tensors and runs no code, then saved as
safetensors, a format that cannot carry code at all. Only use this on models from a trusted source.

Usage: python scripts/convert_to_safetensors.py microsoft/mdeberta-v3-base
Writes data/models/<name>-safetensors/.
"""
import shutil
import sys
from pathlib import Path

import torch
from huggingface_hub import hf_hub_download
from safetensors.torch import save_file

ROOT = Path(__file__).resolve().parents[1]
FILES = ["config.json", "tokenizer_config.json", "spm.model", "special_tokens_map.json"]


def main(repo: str) -> None:
    out = ROOT / "data" / "models" / f"{repo.split('/')[-1]}-safetensors"
    out.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        try:
            shutil.copy(hf_hub_download(repo, name), out / name)
        except Exception:
            pass  # not every model has every tokenizer file
    state = torch.load(hf_hub_download(repo, "pytorch_model.bin"), map_location="cpu", weights_only=True)
    # safetensors refuses tensors that share memory: keep one copy of each, the model ties them again
    seen, tensors = set(), {}
    for key, tensor in state.items():
        ptr = (tensor.data_ptr(), tensor.shape)
        if ptr in seen:
            continue
        seen.add(ptr)
        tensors[key] = tensor.contiguous()
    save_file(tensors, out / "model.safetensors", metadata={"format": "pt", "source": f"{repo} pytorch_model.bin"})
    print(f"saved {len(tensors)} tensors to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1])
