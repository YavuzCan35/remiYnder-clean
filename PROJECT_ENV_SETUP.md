# Project Environment Setup

This project now uses dedicated local project environments:

- `.\.conda-env` when Conda is used
- `.\.venv` when plain Python `venv` is used

Reason:

- the old `base` environment had `torch 2.11.0+cpu`
- the machine has a valid NVIDIA GPU and driver
- CUDA was unavailable only because the Python env had a CPU-only PyTorch build

## Why the isolated env matters

- a global base environment may have CPU-only PyTorch installed
- that makes `torch.cuda.is_available()` return `False` even on a valid NVIDIA system
- the project env avoids that by installing a project-local torch build

## New project env logic

`setup_project_env.ps1` now supports:

- `-EnvMode auto|conda|venv`
- `-TorchMode auto|cuda|cpu`
- `-BootstrapMiniforge`

Default env behavior:

1. if Conda exists, create `.\.conda-env`
2. else if Python 3.10+ exists, create `.\.venv`
3. else bootstrap Miniforge and create `.\.conda-env`

Default torch behavior:

1. if `nvidia-smi` works, try CUDA wheels
2. otherwise install CPU wheels
3. if CUDA verification fails in `auto` mode, fall back to CPU wheels

Each run writes a local summary file:

- `setup_report.json`

## Recommended install path for another Windows PC

Preferred app folder:

- `C:\NebulaMissionConsole`

Installer script included in the repo:

```powershell
.\install_to_c_drive.ps1
```

That script copies the repo to `C:\NebulaMissionConsole` and then runs `setup_project_env.ps1` in the installed copy.

## Commands

Automatic mode:

```powershell
.\setup_project_env.ps1
```

Force `venv` + CPU:

```powershell
.\setup_project_env.ps1 -EnvMode venv -TorchMode cpu
```

Force Conda + CUDA and allow Miniforge bootstrap if Conda is missing:

```powershell
.\setup_project_env.ps1 -EnvMode conda -TorchMode cuda -BootstrapMiniforge
```

Keep the env isolated from roaming user-site packages:

```powershell
$env:PYTHONNOUSERSITE = "1"
```

## Torch packages used by the setup script

CUDA wheels:

Official source:
- https://pytorch.org/get-started/previous-versions/

```powershell
conda create --override-channels -c conda-forge -p .\.conda-env python=3.11 -y
conda run -p .\.conda-env python -m pip install torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 --index-url https://download.pytorch.org/whl/cu130
```

CPU wheels:

```powershell
python -m pip install torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 --index-url https://download.pytorch.org/whl/cpu
```

## Verification

Dependency integrity:

```powershell
<env-python> -m pip check
```

GPU verification:

```powershell
<env-python> -c "import torch; print(torch.__version__); print(torch.version.cuda); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'n/a')"
```

Example successful CUDA result:

```text
torch 2.10.0+cu130
torch_cuda_build 13.0
cuda_available True
gpu <detected-gpu-name>
```

## Launch behavior

The project launchers now prefer `.\.conda-env` automatically:

- `start_app.vbs`
- `start_app.bat`
- `start_app.ps1`

If `.\.conda-env` does not exist, they fall back to `.\.venv`.

They also set:

```text
PYTHONNOUSERSITE=1
```

That prevents hidden dependency leaks from locations like:

- `%APPDATA%\Python\Python311\site-packages`

## Miniforge bootstrap note

If neither Conda nor a suitable Python launcher is present, the setup script can bootstrap Miniforge for the current user.

Installer source used by the script:
- https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Windows-x86_64.exe
