from pathlib import Path
from hashlib import sha256
from urllib.request import urlopen
from shutil import copyfileobj

hf = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/"
files = [
    (
        "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata",
        "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    ),
    (
        "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/spa.traineddata",
        "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
    ),
    (
        hf + "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
    (
        hf + "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
    (
        "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/ara.traineddata",
        "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729",
    ),
]
for url, digest in files:
    p = Path("models") / url.split("/")[-1]
    p.parent.mkdir(exist_ok=True)
    if p.exists() and sha256(p.read_bytes()).hexdigest() == digest:
        continue
    tmp = p.with_suffix(".tmp")
    with urlopen(url, timeout=180) as response, tmp.open("wb") as f:
        copyfileobj(response, f)
    if sha256(tmp.read_bytes()).hexdigest() != digest:
        raise RuntimeError(f"Checksum mismatch: {p}")
    tmp.replace(p)
