import pytest

from observatorio.vision.device import CPU, CUDA, INTEL_GPU, resolve_device


def resolve(backend: str, requested: str, *, cuda: bool, intel_gpu: bool) -> str:
    return resolve_device(
        backend, requested, has_cuda=lambda: cuda, has_intel_gpu=lambda: intel_gpu
    )


@pytest.mark.parametrize(
    ("backend", "cuda", "intel_gpu", "expected"),
    [
        ("torch", True, False, CUDA),  # park machine
        ("torch", False, False, CPU),  # AMD dev PC with torch
        ("openvino", False, True, INTEL_GPU),  # Intel Iris notebook
        ("openvino", False, False, CPU),  # AMD dev PC with OpenVINO
        ("openvino", True, False, CPU),  # OpenVINO never uses CUDA
        ("fake", True, True, CPU),
    ],
)
def test_auto_picks_best_available_device(
    backend: str, cuda: bool, intel_gpu: bool, expected: str
) -> None:
    assert resolve(backend, "auto", cuda=cuda, intel_gpu=intel_gpu) == expected


def test_explicit_cuda_falls_back_to_cpu_when_missing() -> None:
    assert resolve("torch", "cuda", cuda=False, intel_gpu=False) == CPU


def test_explicit_intel_gpu_requires_openvino() -> None:
    assert resolve("openvino", "intel:gpu", cuda=False, intel_gpu=False) == INTEL_GPU
    assert resolve("torch", "intel:gpu", cuda=False, intel_gpu=True) == CPU


def test_explicit_cpu_is_respected() -> None:
    assert resolve("torch", "cpu", cuda=True, intel_gpu=True) == CPU
