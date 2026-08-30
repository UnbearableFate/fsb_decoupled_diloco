"""Current runtime services exposed to actor composition."""

from .merge import MergeResult, MergeService, NormalMergeError

__all__ = ["MergeResult", "MergeService", "NormalMergeError"]
