"""Train a deep relevance model from consented JobHunter AI labels.

Colab:
  python notebooks/train_relevance_model.py --install-deps --smoke --data data/relevance_dataset.jsonl
  python notebooks/train_relevance_model.py --install-deps --data data/relevance_dataset.jsonl
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

LABEL_SCORES = {
    "negative_relevance": 0.0,
    "weak_positive_relevance": 0.35,
    "positive_relevance": 0.75,
    "strong_positive_relevance": 1.0,
}

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True)


def install_deps() -> None:
    run([
        sys.executable,
        "-m",
        "pip",
        "install",
        "-q",
        "sentence-transformers[train]==5.7.0",
        "transformers==5.27.1",
        "torch>=2.2.0",
        "scikit-learn>=1.7.0,<2",
        "pandas>=2.0.0,<3",
    ])


def runtime_health_check(require_gpu: bool = False) -> None:
    import sentence_transformers
    import torch

    print("JobHunter AI relevance model training")
    print("Python:", sys.version.split()[0])
    print("sentence-transformers:", sentence_transformers.__version__)
    print("CUDA:", torch.cuda.is_available())
    if torch.cuda.is_available():
        print("GPU:", torch.cuda.get_device_name(0))
    if require_gpu and not torch.cuda.is_available():
        raise RuntimeError("GPU required. Runtime -> Change runtime type -> T4 GPU.")


def load_rows(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def pair_text(row: dict) -> tuple[str, str, float]:
    resume_context = " ".join([
        str(row.get("profile_text") or ""),
        str(row.get("resume_text") or ""),
    ]).strip()
    job_context = " ".join([
        str(row.get("job_title") or ""),
        str(row.get("company") or ""),
        str(row.get("location") or ""),
        str(row.get("search_keywords") or ""),
        str(row.get("job_description") or ""),
    ]).strip()
    label = str(row.get("label") or "")
    score = LABEL_SCORES.get(label, 0.5) * float(row.get("weight") or 1.0)
    return resume_context, job_context, max(0.0, min(1.0, score))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_hashes(folder: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = path.relative_to(folder).as_posix()
        hashes[rel] = sha256(path)
    return hashes


def load_resume_corpus(path: Path, limit: int) -> list[str]:
    """Load optional external resume-only corpus rows for domain warmup."""
    if not path.exists():
        raise RuntimeError(f"Resume corpus not found: {path}")
    texts: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            text = str(row.get("text") or "").strip()
            if len(text.split()) >= 80:
                texts.append(text)
            if limit and len(texts) >= limit:
                break
    return texts


def corpus_pairs(texts: list[str]) -> list:
    """Create same-resume section pairs for weak unsupervised warmup."""
    from sentence_transformers import InputExample

    examples = []
    for text in texts:
        words = text.split()
        if len(words) < 120:
            continue
        midpoint = len(words) // 2
        left = " ".join(words[:midpoint]).strip()
        right = " ".join(words[midpoint:]).strip()
        if left and right:
            examples.append(InputExample(texts=[left, right]))
    return examples


def train(args: argparse.Namespace) -> dict:
    from sentence_transformers import SentenceTransformer
    from sentence_transformers.sentence_transformer.evaluation import EmbeddingSimilarityEvaluator
    from sentence_transformers.sentence_transformer.losses import CosineSimilarityLoss, MultipleNegativesRankingLoss
    from sentence_transformers import InputExample
    from torch.utils.data import DataLoader

    rows = load_rows(Path(args.data))
    if args.smoke:
        rows = rows[: min(len(rows), 200)]
    examples = [InputExample(texts=[a, b], label=score) for a, b, score in map(pair_text, rows) if a and b]
    if len(examples) < 4:
        raise RuntimeError("Need at least 4 usable training rows.")

    split = max(1, int(len(examples) * 0.8))
    train_examples = examples[:split]
    eval_examples = examples[split:] or examples[: min(16, len(examples))]

    model = SentenceTransformer(args.base_model)
    train_loader = DataLoader(train_examples, shuffle=True, batch_size=args.batch_size)
    loss = CosineSimilarityLoss(model)
    evaluator = EmbeddingSimilarityEvaluator.from_input_examples(eval_examples, name="relevance-dev")

    warmup_examples = []
    if args.resume_corpus:
        corpus_texts = load_resume_corpus(Path(args.resume_corpus), args.resume_corpus_limit)
        warmup_examples = corpus_pairs(corpus_texts)
        if warmup_examples:
            warmup_loader = DataLoader(warmup_examples, shuffle=True, batch_size=args.batch_size)
            warmup_loss = MultipleNegativesRankingLoss(model)
            model.fit(
                train_objectives=[(warmup_loader, warmup_loss)],
                epochs=args.resume_corpus_epochs,
                warmup_steps=max(1, int(len(warmup_loader) * args.resume_corpus_epochs * 0.1)),
                show_progress_bar=True,
            )

    output_dir = Path(args.output)
    model.fit(
        train_objectives=[(train_loader, loss)],
        evaluator=evaluator,
        epochs=args.epochs,
        warmup_steps=max(1, int(len(train_loader) * args.epochs * 0.1)),
        output_path=str(output_dir),
        show_progress_bar=True,
    )

    metadata = {
        "model_type": "sentence_transformer_relevance_biencoder",
        "base_model": args.base_model,
        "dataset": str(args.data),
        "rows_loaded": len(rows),
        "examples_used": len(examples),
        "resume_corpus": args.resume_corpus,
        "resume_corpus_warmup_examples": len(warmup_examples),
        "resume_corpus_epochs": args.resume_corpus_epochs,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "label_scores": LABEL_SCORES,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "relevance_model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (output_dir / "relevance_model_hashes.json").write_text(json.dumps(file_hashes(output_dir), indent=2), encoding="utf-8")
    return metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/relevance_dataset.jsonl")
    parser.add_argument("--output", default="models/relevance_sentence_transformer")
    parser.add_argument("--base-model", default=DEFAULT_MODEL)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--resume-corpus", default=None, help="Optional redacted JSONL resume-only corpus for domain warmup.")
    parser.add_argument("--resume-corpus-epochs", type=int, default=1)
    parser.add_argument("--resume-corpus-limit", type=int, default=5000)
    parser.add_argument("--install-deps", action="store_true")
    parser.add_argument("--require-gpu", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.install_deps:
        install_deps()
    runtime_health_check(args.require_gpu)
    metadata = train(args)
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
