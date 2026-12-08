"""The orchestration playbook (PB-1, D186).

Plain Markdown topics with a header. One loader reads them. The edge (prompts,
resources) and the gateway (the default guidance layer) read this one package.
The content holds no rule that belongs to one organization (D186.2).
"""

from acb_playbook.kit_zip import (
    CLIENTS,
    build_kit_zip,
    build_studio_kit_zip,
    kit_version,
    kit_versions,
    studio_kit_version,
)
from acb_playbook.loader import PlaybookError, Topic, load_all, load_topic

__all__ = [
    "CLIENTS", "PlaybookError", "Topic", "build_kit_zip", "build_studio_kit_zip", "kit_version", "kit_versions",
    "load_all", "load_topic", "studio_kit_version",
]
