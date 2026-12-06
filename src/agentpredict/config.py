"""Runtime configuration.

Everything the platform persists lives under one data directory so that
backup, restore, and container volume mounts are a single path:

    <data_dir>/agentpredict.sqlite   canonical database (normalized + derived)
    <data_dir>/raw/                  immutable snapshots of every source document
    <data_dir>/models/               trained model artifacts
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

# Identifies us honestly to the sites we read. Deliberately contains a contact
# URL (the product itself) and no personal information.
DEFAULT_USER_AGENT = "AgentPredictMMA/2.0 (+https://agentpredictmma.com/about)"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    user_agent: str = DEFAULT_USER_AGENT

    @property
    def db_path(self) -> Path:
        return self.data_dir / "agentpredict.sqlite"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"


def load_settings() -> Settings:
    """Settings from the environment (``AP_DATA_DIR``, ``AP_USER_AGENT``)."""
    data_dir = Path(os.environ.get("AP_DATA_DIR") or _REPO_ROOT / "data")
    return Settings(
        data_dir=data_dir,
        user_agent=os.environ.get("AP_USER_AGENT") or DEFAULT_USER_AGENT,
    )
