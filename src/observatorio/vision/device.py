"""Inference device selection (`vision.device = auto`): cuda → intel:gpu → cpu.

Hardware probes are injectable so the policy is testable on any machine.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

log = logging.getLogger(__name__)

# Ultralytics device strings.
CPU = "cpu"
CUDA = "0"
INTEL_GPU = "intel:gpu"


def cuda_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def intel_gpu_available() -> bool:
    """True only for Intel GPUs: OpenVINO also lists other OpenCL GPUs (e.g. AMD) as
    "GPU", but only Intel ones are officially supported."""
    try:
        import openvino as ov
    except ImportError:
        return False
    core = ov.Core()
    return any(
        name.startswith("GPU")
        and "intel" in str(core.get_property(name, "FULL_DEVICE_NAME")).lower()
        for name in core.available_devices
    )


def resolve_device(
    backend: str,
    requested: str,
    has_cuda: Callable[[], bool] = cuda_available,
    has_intel_gpu: Callable[[], bool] = intel_gpu_available,
) -> str:
    """Map the configured backend/device to an Ultralytics device string."""
    if requested == "cuda":
        if has_cuda():
            return CUDA
        log.warning("vision.device=cuda but CUDA is not available; falling back to CPU")
        return CPU
    if requested == "intel:gpu":
        if backend == "openvino":
            return INTEL_GPU
        log.warning("vision.device=intel:gpu requires backend=openvino; falling back to CPU")
        return CPU
    if requested == "cpu":
        return CPU

    if backend == "torch" and has_cuda():
        return CUDA
    if backend == "openvino" and has_intel_gpu():
        return INTEL_GPU
    return CPU
