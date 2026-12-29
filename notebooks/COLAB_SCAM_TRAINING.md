# JobHunter AI Scam Model Training on Colab

This folder is a minimal Colab handoff bundle. It trains the Phase 2 scam
detection ML model and exports artifacts for local inference.

Current local inference intentionally excludes EMSCAD-only `has_company_logo`
and `has_questions` fields because JobSpy/raw_jobs do not provide them.
`trust_source` is also intentionally kept out of the ML feature set because
EMSCAD has no reliable equivalent source-trust column; government-source trust
is handled in the rule layer. Retrain and replace the four required runtime artifacts
whenever `scam/features.py` changes.

## Files Colab Needs

- `notebooks/train_scam_model.py`
- `scam/features.py`
- `scam/__init__.py`
- `requirements.txt`
- `models/` for exported artifacts
- `data/` for optional manual dataset upload

## Dataset Setup

The Google Drive handoff folder already includes:

`data/fake_job_postings.csv`

So you can run training immediately. If you ever need to refresh the dataset,
use either option:

1. Put `kaggle.json` here:

   `/content/drive/MyDrive/Projects/jobhunter-ai-colab/kaggle.json`

2. Or manually replace `fake_job_postings.csv` here:

   `/content/drive/MyDrive/Projects/jobhunter-ai-colab/data/fake_job_postings.csv`

The trainer defaults to Kaggle dataset:

`shivamb/real-or-fake-fake-jobposting-prediction`

## Colab Commands

From a Colab code cell:

```python
from google.colab import drive
drive.mount("/content/drive", force_remount=True)
%cd /content/drive/MyDrive/Projects/jobhunter-ai-colab
```

Smoke test first (installs deps including scikit-learn 1.7.x, then trains on 500 rows):

```python
!python notebooks/train_scam_model.py --install-deps --smoke --drive-base "/content/drive/MyDrive/Projects/jobhunter-ai-colab"
```

Full training:

```python
!python notebooks/train_scam_model.py --install-deps --drive-base "/content/drive/MyDrive/Projects/jobhunter-ai-colab"
```

> **Artifact note:** The trained classifier exports to ONNX and the preferred runtime
> vectorizer exports as deterministic JSON. A pickle vectorizer is also written only
> for compatibility with older local installations.

## Outputs

The trainer writes four required runtime artifacts plus one legacy compatibility export:

- `models/scam_model.onnx`
- `models/scam_vectorizer.json`
- `models/scam_model_metadata.json`
- `models/scam_model_hashes.json`  ← SHA-256 integrity hashes; required by the inference loader
- `models/scam_vectorizer.pkl`  ← optional migration compatibility export; runtime never loads it

Copy the **four required runtime files** into the local repo's `models/` folder before running
local scam scoring:

```bash
# Windows — copy from Drive to project
copy "H:\My Drive\Projects\jobhunter-ai-colab\models\scam_model.onnx" "D:\Personal_Projects\jobhunter-ai\models\"
copy "H:\My Drive\Projects\jobhunter-ai-colab\models\scam_vectorizer.json" "D:\Personal_Projects\jobhunter-ai\models\"
copy "H:\My Drive\Projects\jobhunter-ai-colab\models\scam_model_metadata.json" "D:\Personal_Projects\jobhunter-ai\models\"
copy "H:\My Drive\Projects\jobhunter-ai-colab\models\scam_model_hashes.json" "D:\Personal_Projects\jobhunter-ai\models\"
```
