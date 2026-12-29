# JobHunter AI Relevance Model Training on Colab

This trains the deep relevance bi-encoder from consented JobHunter AI labels. External resume-only datasets can speed up resume-domain warmup, but they do not replace consented job-action labels.

## Data Rules

- Supervised relevance training must use `training/export_relevance_dataset.py`; it enforces user training consent.
- Public resume datasets are optional warmup data only.
- Do not commit downloaded datasets, raw resumes, PDFs, or model outputs to git.
- Run external resume data through `notebooks/prepare_external_resume_corpus.py` first so common direct identifiers are redacted.

## Local Export

Create the consented relevance dataset locally first:

```bash
python -m training.export_relevance_dataset --output outputs/training/relevance_dataset.jsonl --format jsonl
```

Copy that file to Colab Drive:

`/content/drive/MyDrive/Projects/jobhunter-ai-colab/data/relevance_dataset.jsonl`

## Optional External Resume Warmup Data

Put downloaded external resume datasets under:

`/content/drive/MyDrive/Projects/jobhunter-ai-colab/data/external_resumes/`

Suggested layout:

```text
data/external_resumes/
  kaggle_snehaanbhawal_resume_dataset/
  kaggle_hadikp_resume_data_pdf/
  github_noran_resume_classification/
  huggingface_datasetmaster_resumes/
```

Notes:

- `prepare_external_resume_corpus.py` scans `.csv`, `.json`, `.jsonl`, `.pdf`, and `.zip` files recursively. Zip archives are scanned for supported files, including PDFs.
- Kaggle downloads require your Kaggle API token in Colab (`~/.kaggle/kaggle.json`) or manual upload through Drive.
- GitHub `noran-mohamed/Resume-Classification-Dataset` is MIT licensed, but its README says records may contain personal information, so redaction is required before warmup.
- Hugging Face `datasetmaster/resumes` is MIT licensed and mixes real/synthetic resumes; redaction is still required.
- Kaggle dataset licenses/terms should be checked in Kaggle before use because Kaggle pages may require login and terms acceptance.

Prepare the redacted corpus:

```bash
python notebooks/prepare_external_resume_corpus.py \
  --input-dir data/external_resumes \
  --output data/external_resume_corpus.jsonl
```

## Colab Setup

```python
from google.colab import drive
drive.mount("/content/drive", force_remount=True)
%cd /content/drive/MyDrive/Projects/jobhunter-ai-colab
```

Install/copy this repo's `notebooks/` folder into the Colab project before running commands.

## Smoke Test

Supervised labels only:

```python
!python notebooks/train_relevance_model.py --install-deps --smoke --data data/relevance_dataset.jsonl
```

With optional external resume warmup:

```python
!python notebooks/train_relevance_model.py --install-deps --smoke \
  --data data/relevance_dataset.jsonl \
  --resume-corpus data/external_resume_corpus.jsonl \
  --resume-corpus-limit 500
```

## Full Training

Recommended first run with external warmup:

```python
!python notebooks/train_relevance_model.py --install-deps --require-gpu \
  --data data/relevance_dataset.jsonl \
  --resume-corpus data/external_resume_corpus.jsonl \
  --resume-corpus-epochs 1 \
  --resume-corpus-limit 5000 \
  --epochs 2
```

If consented labels are still small, use the external corpus for only one warmup epoch and keep supervised epochs low. Increase only after validation improves.

## Outputs

- `models/relevance_sentence_transformer/`
- `models/relevance_sentence_transformer/relevance_model_metadata.json`
- `models/relevance_sentence_transformer/relevance_model_hashes.json`

Copy the whole `models/relevance_sentence_transformer/` folder back into the local repo. The app verifies hashes and uses the trained relevance model automatically when the artifacts exist.
