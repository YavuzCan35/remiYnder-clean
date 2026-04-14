# Nebula Mission Console (PySide6)

Space-themed daily reminder dashboard with:
- Fleet statistics box
- Psychology questionnaire with submit-triggered compassionate response
- Three graph windows below questionnaire
- War-style mission completion visualizer
- Mission Control tab with checkbox + in-table order dropdown + in-table priority dropdown
- Side Quests tab with the same editable table
- Detailed Psychology tab for trauma context, low energy, memory issues, and ADHD-like screening responses
- Unresolved Issues board with the same task-style dropdown controls
- Saved Entries tab for past questionnaire logs
- Kokoro TTS tab (English) with lazy model load, play/pause/stop, speed bar, and unlimited text input
- Clear Past Data button to reset all saved history
- Methods database (`methods_database.json`) used to build combined support responses

## Personal data is now separate from code

The app stores personal data outside the project folder by default:

- `%APPDATA%\NebulaMissionConsole\data.json`
- `%APPDATA%\NebulaMissionConsole\methods_database.json`
- `%APPDATA%\NebulaMissionConsole\kokoro_tts_config.json`

This keeps your repository shareable without your private entries.

Optional override:

- Set `NEBULA_MISSION_DATA_DIR` to use a custom folder.

## Project environment

This repo now supports local project environments:

- `.\.conda-env`
- `.\.venv`

They are ignored by git, and the launchers now prefer them automatically before falling back to your global Python installs.

Recommended setup:

```powershell
.\setup_project_env.bat
```

This script:
- chooses an env backend automatically:
  - `.\.conda-env` if Conda is available
  - `.\.venv` if Python 3.10+ is available but Conda is not
  - bootstraps Miniforge if neither is available
- installs the app requirements
- chooses PyTorch automatically:
  - CUDA wheels on NVIDIA systems
  - CPU wheels on non-NVIDIA systems
  - CPU fallback if CUDA verification fails in `auto` mode
- verifies the final torch runtime inside the project env
- writes a local setup summary to `setup_report.json`

Useful examples:

```powershell
.\setup_project_env.ps1 -EnvMode auto -TorchMode auto
.\setup_project_env.ps1 -EnvMode venv -TorchMode cpu
.\setup_project_env.ps1 -EnvMode conda -TorchMode cuda -BootstrapMiniforge
```

Detailed manual steps and verification notes are saved in:

- [PROJECT_ENV_SETUP.md](PROJECT_ENV_SETUP.md)

Kokoro model weights are still downloaded on first click of `Load Kokoro` in the `Kokoro TTS` tab.

## Recommended install path on a new Windows PC

For a cleaner long-term location than `Downloads`, use:

- `C:\NebulaMissionConsole`

Installer script:

```powershell
.\install_to_c_drive.bat
```

What it does:
- copies the project into `C:\NebulaMissionConsole`
- skips local dev folders like `.git`, `.conda-env`, `__pycache__`, and `data`
- runs `setup_project_env.ps1` inside the installed folder using adaptive env and torch detection
- installs the Windows Startup launcher automatically
- creates a Desktop shortcut automatically
- enables auto-update from GitHub on launch for installed copies

Examples:

```powershell
.\install_to_c_drive.ps1 -TorchMode auto
.\install_to_c_drive.ps1 -EnvMode venv -TorchMode cpu
.\install_to_c_drive.ps1 -BootstrapMiniforge
.\install_to_c_drive.ps1 -SkipStartupInstall -SkipDesktopShortcut
```

If the installer fails, the window now stays open in the `.bat` launcher and writes:

- `install_to_c_drive.log`
- `setup_project_env.log`

Note:
- `C:\` exists on standard Windows installs, but writing directly under `C:\` can require elevated rights on some PCs
- if that happens, run PowerShell as Administrator or choose another stable path like `C:\Apps\NebulaMissionConsole`

## Run

From this folder:

```powershell
.\start_app.vbs
```

or

```powershell
.\start_app.bat
```

or

```powershell
.\start_app.ps1
```

All three launchers now:
- prefer `.\.conda-env`
- then `.\.venv`
- set `PYTHONNOUSERSITE=1`
- isolate the app from your roaming user-site packages

Installed copies also:
- check GitHub `main` on launch
- download/apply updates automatically when a newer commit exists
- refresh the project env after an update

Development checkouts that still contain `.git` are intentionally skipped, so local edits are never overwritten.

## Auto-start and Desktop shortcut

The installer now does both automatically:

```powershell
.\install_to_c_drive.bat
```

If you want to add or remove them manually later:

Install startup launcher:

```powershell
.\install_startup_task.ps1
```

Remove startup launcher:

```powershell
.\remove_startup_task.ps1
```

Install desktop shortcut:

```powershell
.\install_desktop_shortcut.ps1
```

Remove desktop shortcut:

```powershell
.\remove_desktop_shortcut.ps1
```

The startup launcher is created in your Windows Startup folder, so the app opens automatically every time you sign in after boot/restart.

## GitHub sharing workflow (recommended)

1. Keep code in GitHub, but do not commit personal data files.
2. Clone repo on another machine:
   - `git clone <your-repo-url>`
   - `cd daily-reminder-gui`
3. Create the project env:
   - `.\setup_project_env.ps1`
4. Run:
   - `.\start_app.bat`
   - or `.\start_app.ps1`
5. Optional auto-start:
   - `.\install_startup_task.ps1`

On first run, user data files are created automatically under `%APPDATA%\NebulaMissionConsole`.
