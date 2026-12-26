"""Settings, all read from environment variables."""
import os

VERSION = "0.1.0"
TOOL = "Assay"


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


# "/assay" when served at crisisindata.org/assay, empty when it has its own hostname
BASE = "/" + os.environ.get("ASSAY_BASE_PATH", "").strip("/")
BASE = "" if BASE == "/" else BASE

MAX_UPLOAD_MB = _int("ASSAY_MAX_UPLOAD_MB", 95)      # Cloudflare's free plan stops at 100 MB
UPLOAD_TIMEOUT = _int("ASSAY_UPLOAD_TIMEOUT", 300)   # seconds for one upload
ANALYSIS_TIMEOUT = _int("ASSAY_ANALYSIS_TIMEOUT", 80)  # seconds for all tools together
MAX_UPLOADS = _int("ASSAY_MAX_UPLOADS", 6)           # files held in RAM at the same time
MAX_ANALYSES = _int("ASSAY_MAX_ANALYSES", 2)         # analyses running at the same time
MAX_FRAMES = _int("ASSAY_MAX_FRAMES", 24)
RATE_LIMIT = _int("ASSAY_RATE_LIMIT", 60)            # analyses per client and window, 0 = off
RATE_WINDOW = _int("ASSAY_RATE_WINDOW", 3600)

IMPRINT_URL = os.environ.get("ASSAY_IMPRINT_URL", "")
PRIVACY_URL = os.environ.get("ASSAY_PRIVACY_URL", "")
SOURCE_URL = os.environ.get("ASSAY_SOURCE_URL", "")
