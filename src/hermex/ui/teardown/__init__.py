"""Goi module Teardown 3D tach biet khoi renderer OpenGL, de thay model 3D moi."""

from .model_registry import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_MODEL_PATH,
    CalloutSpec,
    CameraTarget,
    GroupGeometry,
    ModelPackage,
    TeardownConfig,
    load_model_package,
)
from .teardown_engine import (
    AutoTourDirector,
    PerfTierGuard,
    SmoothCameraRig,
    StagedExplodeSolver,
    TourFrame,
    smootherstep,
    staged_factor,
)

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_MODEL_PATH",
    "CalloutSpec",
    "CameraTarget",
    "GroupGeometry",
    "ModelPackage",
    "TeardownConfig",
    "load_model_package",
    "AutoTourDirector",
    "PerfTierGuard",
    "SmoothCameraRig",
    "StagedExplodeSolver",
    "TourFrame",
    "smootherstep",
    "staged_factor",
]
