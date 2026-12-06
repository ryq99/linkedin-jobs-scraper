"""Central configuration: environment variables with sensible local defaults."""

import os
from pathlib import Path

# job_scraper/src/config.py -> job_scraper/ (component) -> repo root
PROJECT_DIR = Path(__file__).resolve().parent.parent   # job_scraper/ — component-owned runtime
REPO_DIR = PROJECT_DIR.parent                          # repo root — shared with info_extractor
DATA_DIR = REPO_DIR / "data"                           # shared jobs.db lives here

# --- scraping ---------------------------------------------------------------
_DEFAULT_QUERIES = "machine learning scientist, machine learning engineer, data scientist"
# Multiple queries separated by ";" (a single query may contain commas).
SCRAPE_QUERIES = [q.strip() for q in os.getenv("SCRAPE_QUERIES", _DEFAULT_QUERIES).split(";") if q.strip()]
# LinkedIn f_TPR filter: r86400 = past 24h, r604800 = past week. Empty = no filter.
TIME_WINDOW = os.getenv("TIME_WINDOW", "r86400")
MAX_PAGES = int(os.getenv("MAX_PAGES", "10"))
MAX_DETAIL_VISITS = int(os.getenv("MAX_DETAIL_VISITS", "300"))  # per-run cap (rate hygiene)
DETAIL_DELAY_RANGE = (2.0, 5.0)  # jittered seconds between detail-page visits

# --- watchdog: never let a wedged browser hang the run (see watchdog.py) -----
MAX_RUN_SECONDS = int(os.getenv("MAX_RUN_SECONDS", "7200"))      # whole-run wall-clock cap (120 min ≈ 300 visits at ~2.5/min)
DETAIL_VISIT_TIMEOUT = int(os.getenv("DETAIL_VISIT_TIMEOUT", "90"))  # per detail-page hard cap
DETAIL_BUDGET_RESERVE = 2 * DETAIL_VISIT_TIMEOUT + 60  # stop starting visits once less remains (2 attempts + slack)
HARVEST_PAGE_TIMEOUT = int(os.getenv("HARVEST_PAGE_TIMEOUT", "60"))  # per search-results page hard cap
CLEANUP_TIMEOUT = int(os.getenv("CLEANUP_TIMEOUT", "60"))  # per teardown step (trace stop, browser close)

# --- paths ------------------------------------------------------------------
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "jobs.db"))         # shared (repo root)
PROFILE_DIR = Path(os.getenv("PROFILE_DIR", PROJECT_DIR / "chrome_user_data"))  # component-owned
TRACE_DIR = PROJECT_DIR / "logs" / "traces"                        # component-owned
KEEP_TRACES = 3  # an hour-long trace is up to ~270MB

# --- export sinks (only required by the export step) ------------------------
S3_PREFIX = os.getenv("S3_PREFIX", "")
HF_REPO_ID = os.getenv("HF_REPO_ID", "")
SSM_REGION = os.getenv("SSM_REGION", "us-west-2")
SSM_HF_TOKEN = "hf_hub_access_token"
HF_README_PATH = str(PROJECT_DIR / "hf_dataset_readme.md")
