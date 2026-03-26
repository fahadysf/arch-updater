# Arch Updater 🚀

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![Arch Linux](https://img.shields.io/badge/Arch%20Linux-1793D1?logo=arch-linux&logoColor=fff)](https://archlinux.org/)

A comprehensive, non-interactive Arch Linux system updater that handles packages from multiple sources with intelligent timeout handling and detailed logging.

## Features ✨

- **Multi-source package management**: Updates from official repos, AUR, and various package managers
- **Smart timeout handling**: Real-time output streaming with stall detection
- **System package protection**: Skips packages managed by pacman when using pip/uv
- **Non-interactive**: Perfect for automated/systemd-based updates
- **Comprehensive logging**: Detailed logs with timestamps for audit trails
- **Lock file protection**: Prevents concurrent execution
- **Graceful degradation**: Continues with other sources if one fails

## Supported Package Sources

| Source | Description | Requirements |
|--------|-------------|--------------|
| `pacman` | Official Arch repositories | Root privileges |
| `yay` | AUR packages | yay installed |
| `uv` | Python packages via uv | uv installed |
| `pip` | User Python packages | pip/pip3 installed |
| `pipx` | Python applications | pipx installed |
| `npm` | Global Node.js packages | npm installed |
| `cargo` | Rust packages | cargo, cargo-update |
| `flatpak` | Flatpak applications | flatpak installed |

## Installation 📦

### Manual Installation

```bash
# Clone the repository
git clone https://github.com/fahadysf/arch-updater.git
cd arch-updater

# Make script executable
chmod +x arch-update.py

# (Optional) Install systemd timer for automatic daily updates
sudo cp arch-update.service /etc/systemd/system/
sudo cp arch-update.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now arch-update.timer
```

### Dependencies

```bash
# Core (usually pre-installed)
sudo pacman -S python

# For AUR support
sudo pacman -S yay

# For other package managers (optional)
sudo pacman -S uv npm rust flatpak python-pipx
```

## Usage 🔧

### Manual Run

```bash
# Run as root (for pacman + others)
sudo python3 arch-update.py

# Run as regular user (skips pacman, does yay/others)
python3 arch-update.py
```

### Systemd Timer (Automated)

```bash
# Check timer status
systemctl status arch-update.timer

# View recent logs
journalctl -u arch-update -f

# Run manually via systemd
systemctl start arch-update
```

## Configuration ⚙️

No configuration files needed! The script automatically:
- Detects if running as root or regular user
- Skips unavailable package managers
- Protects system-managed Python packages from pip/uv
- Creates log directories in appropriate locations

### Log Locations

| User | Log Path |
|------|----------|
| root | `/var/log/arch-updater/` |
| regular | `~/.local/log/arch-updater/` |

## How It Works 🔍

### Smart Package Filtering

The updater maintains a list of system-managed Python packages that should only be updated via pacman:

```python
SYSTEM_PACKAGES = {
    'ansible-core', 'cryptography', 'pygobject', 'wxpython',
    'pydantic', 'requests', 'numpy', 'pandas', ...
}
```

This prevents conflicts between pacman and pip/uv.

### Timeout & Stall Detection

Long-running commands (like `uv pip install`) use real-time streaming with:
- Configurable timeouts (default 5-30 minutes depending on operation)
- "Still waiting" messages every 5 minutes of no output
- Automatic termination on timeout to prevent indefinite hangs

### Lock File

Prevents concurrent execution:
- Location: `/var/run/arch-updater.lock` (root) or `~/.local/run/arch-updater.lock`
- Automatically released on exit

## Example Output

```
2026-03-26 14:22:26 - INFO - ======================================================
2026-03-26 14:22:26 - INFO - Arch Linux System Updater - Starting
2026-03-26 14:22:26 - INFO - Hostname: fy-matebook-xpr
2026-03-26 14:22:26 - INFO - ======================================================

2026-03-26 14:22:26 - INFO - ##########################################################
2026-03-26 14:22:26 - INFO - # PACMAN - Official Repository Updates
2026-03-26 14:22:26 - INFO - ##########################################################

2026-03-26 14:22:26 - INFO - ============================================================
2026-03-26 14:22:26 - INFO - Starting: Pacman system update
2026-03-26 14:22:26 - INFO - Command: pacman -Syu --noconfirm --needed --disable-download-timeout
2026-03-26 14:22:26 - INFO - ============================================================
2026-03-26 14:22:28 - INFO - [STDOUT] :: Synchronizing package databases...
2026-03-26 14:22:28 - INFO - [STDOUT]  there is nothing to do
2026-03-26 14:22:28 - INFO - Result: SUCCESS (exit code: 0)
...
======================================================================
UPDATE SUMMARY
======================================================================
Package Manager      Status     Details
----------------------------------------------------------------------
pacman               ✓          exit code 0
yay                  ✓          exit code 0
uv                   ✓          Skipped 8 system packages
pip                  ✓          Nothing to upgrade
pipx                 ✓          exit code 0
npm                  ✓          Nothing to upgrade
cargo                ✓          exit code 0
flatpak              ✓          exit code 0
docker               ○          Skipped (manual action required)
----------------------------------------------------------------------
Log saved to: /var/log/arch-updater/update-20260326-142226.log
======================================================================
```

## Troubleshooting 🛠️

### Script hangs on pacman

The script now uses `--disable-download-timeout` flag. If it still hangs:
- Check your mirrorlist: `cat /etc/pacman.d/mirrorlist`
- Update mirrors: `sudo reflector --latest 10 --sort rate --save /etc/pacman.d/mirrorlist`

### yay fails with "cannot run as root"

This is expected behavior. The script detects if running via sudo and handles yay appropriately. If running the script directly as root, yay will be skipped.

### uv/pip tries to upgrade system packages

The script now maintains a blocklist of system-managed packages. If you find more packages that should be protected, edit the `SYSTEM_PACKAGES` set in the script.

### Lock file stuck

If the script crashed and left a lock file:
```bash
# Remove lock manually
sudo rm /var/run/arch-updater.lock
# or
rm ~/.local/run/arch-updater.lock
```

## Contributing 🤝

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Submit a pull request

## License 📄

MIT License - See [LICENSE](LICENSE) for details.

## Acknowledgments 🙏

- Inspired by the Arch Linux philosophy of simplicity and user control
- Thanks to the developers of `yay`, `uv`, and other package managers
