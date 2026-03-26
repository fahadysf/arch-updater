#!/usr/bin/env python3
"""
Arch Linux System Updater Script

Non-interactively and persistently updates packages from:
1. Official pacman repositories (highest priority)
2. AUR via yay (for packages not in official repos)
3. Other package managers (uv, pip, npm, cargo, etc.)

Logs all output for persistence and audit.
"""

import subprocess
import sys
import logging
import shutil
import os
from datetime import datetime
from pathlib import Path
from typing import List, Tuple, Optional

# Configuration
# Use system paths if root, user paths otherwise
if os.geteuid() == 0:
    LOG_DIR = Path("/var/log/arch-updater")
    LOCK_FILE = Path("/var/run/arch-updater.lock")
else:
    LOG_DIR = Path.home() / ".local/log/arch-updater"
    LOCK_FILE = Path.home() / ".local/run/arch-updater.lock"

LOG_FILE = LOG_DIR / f"update-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"

# Ensure log directory exists
def setup_logging() -> logging.Logger:
    """Setup logging to file and console."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    
    logger = logging.getLogger("arch-updater")
    logger.setLevel(logging.INFO)
    
    # File handler
    fh = logging.FileHandler(LOG_FILE)
    fh.setLevel(logging.INFO)
    
    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    
    formatter = logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    fh.setFormatter(formatter)
    ch.setFormatter(formatter)
    
    logger.addHandler(fh)
    logger.addHandler(ch)
    
    return logger


def run_command(
    cmd: List[str],
    logger: logging.Logger,
    description: str,
    check: bool = False,
    env: Optional[dict] = None,
    timeout: int = 1800,
    stream_output: bool = True
) -> Tuple[int, str, str]:
    """
    Run a command and log output.
    
    Args:
        stream_output: If True, output is logged in real-time. Good for long-running commands.
    
    Returns: (returncode, stdout, stderr)
    """
    logger.info(f"{'='*60}")
    logger.info(f"Starting: {description}")
    logger.info(f"Command: {' '.join(cmd)}")
    logger.info(f"Timeout: {timeout}s")
    logger.info(f"{'='*60}")
    
    try:
        if stream_output:
            # Stream output in real-time for better visibility on hanging commands
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env or os.environ.copy(),
                bufsize=1,
                universal_newlines=True
            )
            
            stdout_lines = []
            stderr_lines = []
            
            import select
            import time
            
            start_time = time.time()
            last_output_time = start_time
            
            # Set pipes to non-blocking mode
            import fcntl
            for pipe in [process.stdout, process.stderr]:
                if pipe:
                    fd = pipe.fileno()
                    fl = fcntl.fcntl(fd, fcntl.F_GETFL)
                    fcntl.fcntl(fd, fcntl.F_SETFL, fl | os.O_NONBLOCK)
            
            while process.poll() is None:
                # Check for timeout
                elapsed = time.time() - start_time
                if elapsed > timeout:
                    process.kill()
                    logger.error(f"Command timed out after {timeout} seconds")
                    return -1, "\n".join(stdout_lines), "Timeout"
                
                # Check for stalls (no output for 5 minutes)
                if time.time() - last_output_time > 300:
                    logger.warning(f"No output for 5 minutes... still waiting ({elapsed:.0f}s elapsed)")
                    last_output_time = time.time()  # Reset to avoid spamming
                
                # Read available output
                readable, _, _ = select.select([process.stdout, process.stderr], [], [], 1.0)
                for stream in readable:
                    try:
                        line = stream.readline()
                        if line:
                            last_output_time = time.time()
                            line = line.rstrip()
                            if stream is process.stdout:
                                stdout_lines.append(line)
                                logger.info(f"[STDOUT] {line}")
                            else:
                                stderr_lines.append(line)
                                logger.warning(f"[STDERR] {line}")
                    except (IOError, OSError):
                        pass
            
            # Read any remaining output
            for stream, lines, label in [(process.stdout, stdout_lines, "STDOUT"), (process.stderr, stderr_lines, "STDERR")]:
                if stream:
                    remaining = stream.read()
                    if remaining:
                        for line in remaining.strip().split('\n'):
                            if line:
                                lines.append(line)
                                if label == "STDOUT":
                                    logger.info(f"[{label}] {line}")
                                else:
                                    logger.warning(f"[{label}] {line}")
            
            returncode = process.returncode
            stdout = "\n".join(stdout_lines)
            stderr = "\n".join(stderr_lines)
        else:
            # Original capture_output method for simple commands
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                env=env or os.environ.copy(),
                timeout=timeout
            )
            returncode = result.returncode
            stdout = result.stdout
            stderr = result.stderr
            
            if stdout:
                for line in stdout.strip().split('\n'):
                    logger.info(f"[STDOUT] {line}")
            
            if stderr:
                for line in stderr.strip().split('\n'):
                    if returncode != 0:
                        logger.error(f"[STDERR] {line}")
                    else:
                        logger.warning(f"[STDERR] {line}")
        
        status = "SUCCESS" if returncode == 0 else "FAILED"
        logger.info(f"Result: {status} (exit code: {returncode})")
        
        if check and returncode != 0:
            logger.error(f"Command failed with exit code {returncode}")
            
        return returncode, stdout, stderr
        
    except subprocess.TimeoutExpired:
        logger.error(f"Command timed out after {timeout} seconds")
        return -1, "", "Timeout"
    except Exception as e:
        logger.error(f"Exception running command: {e}")
        return -1, "", str(e)


def acquire_lock(logger: logging.Logger) -> bool:
    """Prevent concurrent execution."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    
    if LOCK_FILE.exists():
        pid = LOCK_FILE.read_text().strip()
        logger.error(f"Lock file exists (PID: {pid}). Another instance may be running.")
        return False
    
    LOCK_FILE.write_text(str(os.getpid()))
    logger.info(f"Acquired lock (PID: {os.getpid()})")
    return True


def release_lock(logger: logging.Logger) -> None:
    """Release the lock file."""
    if LOCK_FILE.exists():
        LOCK_FILE.unlink()
        logger.info("Released lock")


def check_root() -> bool:
    """Check if running as root (required for pacman)."""
    return os.geteuid() == 0


class PackageUpdater:
    """Handles updates for different package sources."""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.results = []
        
    def log_section(self, title: str) -> None:
        """Log a section header."""
        self.logger.info("")
        self.logger.info("#" * 70)
        self.logger.info(f"# {title}")
        self.logger.info("#" * 70)
        self.logger.info("")
    
    def update_pacman(self) -> bool:
        """Update official pacman packages."""
        self.log_section("PACMAN - Official Repository Updates")
        
        if not shutil.which("pacman"):
            self.logger.error("pacman not found in PATH")
            self.results.append(("pacman", False, "Not installed"))
            return False
        
        # Sync package databases and upgrade
        # --disable-download-timeout: prevent hangs on slow mirrors
        # --noprogressbar: cleaner output in logs
        cmd = ["pacman", "-Syu", "--noconfirm", "--needed", "--disable-download-timeout", "--noprogressbar"]
        rc, stdout, stderr = run_command(cmd, self.logger, "Pacman system update", stream_output=True, timeout=3600)
        success = rc == 0
        
        self.results.append(("pacman", success, f"exit code {rc}"))
        return success
    
    def update_yay(self) -> bool:
        """Update AUR packages via yay."""
        self.log_section("YAY - AUR Package Updates")
        
        if not shutil.which("yay"):
            self.logger.warning("yay not found in PATH, skipping AUR updates")
            self.results.append(("yay", False, "Not installed"))
            return False
        
        # Get current user (yay should not run as root)
        sudo_user = os.environ.get("SUDO_USER")
        if not sudo_user and os.geteuid() == 0:
            self.logger.error("yay cannot run as root. Run script as regular user with sudo.")
            self.results.append(("yay", False, "Cannot run as root"))
            return False
        
        # Update AUR packages
        # --disable-download-timeout prevents hangs on slow AUR connections
        cmd = ["yay", "-Syu", "--noconfirm", "--needed", "--aur", "--disable-download-timeout"]
        rc, stdout, stderr = run_command(cmd, self.logger, "YAY AUR update", stream_output=True, timeout=1800)
        success = rc == 0
        
        self.results.append(("yay", success, f"exit code {rc}"))
        return success
    
    def update_uv(self) -> bool:
        """Update packages managed by uv - skip system packages that should be managed by pacman."""
        self.log_section("UV - Python Package Updates")
        
        if not shutil.which("uv"):
            self.logger.warning("uv not found in PATH, skipping uv updates")
            self.results.append(("uv", False, "Not installed"))
            return False
        
        # First check if uv has pip functionality
        rc, _, _ = run_command(
            ["uv", "pip", "--help"], 
            self.logger, 
            "Check uv pip availability",
            timeout=10,
            stream_output=False
        )
        if rc != 0:
            self.logger.warning("uv pip not available")
            self.results.append(("uv", False, "pip not available"))
            return False
        
        # Check for outdated packages
        rc, stdout, stderr = run_command(
            ["uv", "pip", "list", "--outdated"],
            self.logger,
            "Check uv outdated packages",
            timeout=60,
            stream_output=False
        )
        
        # uv pip list --outdated returns 0 even if no packages need update
        if "Nothing to upgrade" in stdout or not stdout.strip():
            self.logger.info("No uv packages to upgrade")
            self.results.append(("uv", True, "Nothing to upgrade"))
            return True
        
        # Skip system-managed packages that should be updated via pacman
        # These packages often have binary dependencies or are system-critical
        SYSTEM_PACKAGES = {
            'ansible-core', 'cryptography', 'pygobject', 'wxpython', 'pyyaml',
            'pydantic-core', 'pydantic', 'requests', 'smbus', 'tbb',
            'setuptools', 'pip', 'wheel', 'numpy', 'pandas', 'scipy',
            'matplotlib', 'pillow', 'pyqt5', 'pyqt6', 'pyside2', 'pyside6'
        }
        
        # Parse package names from outdated list and filter out system packages
        packages = []
        skipped = []
        for line in stdout.strip().split('\n')[2:]:  # Skip header lines
            if line.strip() and not line.startswith('-'):
                pkg_name = line.split()[0]
                if pkg_name.lower() in SYSTEM_PACKAGES:
                    skipped.append(pkg_name)
                else:
                    packages.append(pkg_name)
        
        if skipped:
            self.logger.info(f"Skipping {len(skipped)} system-managed package(s): {', '.join(skipped)}")
            self.logger.info("These should be updated via pacman instead")
        
        if not packages:
            self.logger.info("No uv packages to upgrade (all are system-managed)")
            self.results.append(("uv", True, f"Skipped {len(skipped)} system packages"))
            return True
        
        # Limit to 5 packages per run to avoid long compilation times
        packages_to_upgrade = packages[:5]
        if len(packages) > 5:
            self.logger.info(f"Limiting to first 5 of {len(packages)} packages to avoid long runs")
        
        # On Arch, system Python is externally managed
        # Only upgrade packages that are not system-managed
        self.logger.info(f"Upgrading packages: {', '.join(packages_to_upgrade)}")
        cmd = ["uv", "pip", "install", "--upgrade", "--system", "--break-system-packages"]
        cmd.extend(packages_to_upgrade)
        
        rc, stdout, stderr = run_command(
            cmd, self.logger, f"Upgrade uv packages: {', '.join(packages_to_upgrade)}",
            timeout=300,  # 5 minutes max for compilation
            stream_output=True
        )
        success = rc == 0
        
        result_msg = f"exit code {rc}"
        if len(packages) > 5:
            result_msg += f" (5/{len(packages)} upgraded, {len(skipped)} system pkgs skipped)"
        elif skipped:
            result_msg += f" ({len(skipped)} system pkgs skipped)"
        
        self.results.append(("uv", success, result_msg))
        return success
    
    def update_pip_user(self) -> bool:
        """Update user-installed pip packages (not managed by pacman/uv)."""
        self.log_section("PIP - User Package Updates")
        
        if not shutil.which("pip") and not shutil.which("pip3"):
            self.logger.warning("pip/pip3 not found in PATH, skipping pip updates")
            self.results.append(("pip", False, "Not installed"))
            return False
        
        pip_cmd = "pip3" if shutil.which("pip3") else "pip"
        
        # Only update user packages (not system packages managed by pacman)
        cmd = [pip_cmd, "list", "--user", "--outdated", "--format=json"]
        rc, stdout, stderr = run_command(
            cmd, self.logger, "Check pip user outdated packages", timeout=60
        )
        
        if rc != 0:
            self.results.append(("pip", False, f"Failed to list packages: exit code {rc}"))
            return False
        
        import json
        try:
            packages = json.loads(stdout) if stdout.strip() else []
        except json.JSONDecodeError:
            self.logger.error("Failed to parse pip output")
            self.results.append(("pip", False, "JSON parse error"))
            return False
        
        if not packages:
            self.logger.info("No user pip packages to upgrade")
            self.results.append(("pip", True, "Nothing to upgrade"))
            return True
        
        # Upgrade each package individually to handle failures gracefully
        pkg_names = [p["name"] for p in packages]
        self.logger.info(f"Found {len(pkg_names)} packages to upgrade: {', '.join(pkg_names[:10])}{'...' if len(pkg_names) > 10 else ''}")
        
        # On Arch, use --break-system-packages for user installs too
        success_count = 0
        for pkg in pkg_names[:10]:  # Limit to first 10 to avoid long runs
            # Skip packages that are likely managed by system
            if pkg.startswith("python-") or pkg in ["setuptools", "pip", "wheel"]:
                self.logger.info(f"Skipping potentially system-managed package: {pkg}")
                continue
            
            upgrade_cmd = [pip_cmd, "install", "--user", "--upgrade", "--break-system-packages", pkg]
            rc, _, _ = run_command(
                upgrade_cmd, self.logger, f"Upgrade {pkg}", timeout=300
            )
            if rc == 0:
                success_count += 1
        
        if len(pkg_names) > 10:
            self.logger.info(f"Skipped remaining {len(pkg_names) - 10} packages (limit: 10 per run)")
        
        self.results.append(("pip", True, f"{success_count}/{min(len(pkg_names), 10)} packages updated"))
        return True
    
    def update_npm(self) -> bool:
        """Update global npm packages."""
        self.log_section("NPM - Global Package Updates")
        
        if not shutil.which("npm"):
            self.logger.warning("npm not found in PATH, skipping npm updates")
            self.results.append(("npm", False, "Not installed"))
            return False
        
        # Update npm itself first
        rc, _, _ = run_command(
            ["npm", "install", "-g", "npm"],
            self.logger, "Update npm itself",
            timeout=120
        )
        
        # Get outdated packages
        rc, stdout, stderr = run_command(
            ["npm", "outdated", "-g", "--parseable", "--depth=0"],
            self.logger, "Check npm outdated packages",
            timeout=60
        )
        
        if rc == 1 and not stdout.strip():
            # npm outdated returns exit code 1 when packages are outdated
            # but we need to parse the output to find them
            pass
        elif rc != 0 and not stdout.strip():
            self.logger.info("No npm packages to upgrade")
            self.results.append(("npm", True, "Nothing to upgrade"))
            return True
        
        # Update all global packages
        rc, _, _ = run_command(
            ["npm", "update", "-g"],
            self.logger, "Update global npm packages",
            timeout=300
        )
        success = rc == 0
        
        self.results.append(("npm", success, f"exit code {rc}"))
        return success
    
    def update_cargo(self) -> bool:
        """Update cargo-installed packages."""
        self.log_section("CARGO - Rust Package Updates")
        
        if not shutil.which("cargo"):
            self.logger.warning("cargo not found in PATH, skipping cargo updates")
            self.results.append(("cargo", False, "Not installed"))
            return False
        
        # Check if cargo-update is installed
        rc, _, _ = run_command(
            ["cargo", "install-update", "--help"],
            self.logger, "Check cargo-update availability",
            timeout=10
        )
        
        if rc != 0:
            self.logger.info("cargo-update not installed, trying to install it")
            run_command(
                ["cargo", "install", "cargo-update"],
                self.logger, "Install cargo-update",
                timeout=300
            )
        
        # Update installed packages
        rc, stdout, stderr = run_command(
            ["cargo", "install-update", "-a"],
            self.logger, "Update cargo packages",
            timeout=600
        )
        success = rc == 0
        
        self.results.append(("cargo", success, f"exit code {rc}"))
        return success
    
    def update_flatpak(self) -> bool:
        """Update flatpak packages."""
        self.log_section("FLATPAK - Flatpak Package Updates")
        
        if not shutil.which("flatpak"):
            self.logger.warning("flatpak not found in PATH, skipping flatpak updates")
            self.results.append(("flatpak", False, "Not installed"))
            return False
        
        cmd = ["flatpak", "update", "-y", "--noninteractive"]
        rc, stdout, stderr = run_command(
            cmd, self.logger, "Flatpak update",
            timeout=600
        )
        # Flatpak returns 0 even if nothing to do
        success = rc == 0
        
        self.results.append(("flatpak", success, f"exit code {rc}"))
        return success
    
    def update_pipx(self) -> bool:
        """Update pipx-managed Python applications."""
        self.log_section("PIPX - Python Application Updates")
        
        if not shutil.which("pipx"):
            self.logger.warning("pipx not found in PATH, skipping pipx updates")
            self.results.append(("pipx", False, "Not installed"))
            return False
        
        # Upgrade all pipx packages
        rc, stdout, stderr = run_command(
            ["pipx", "upgrade-all"],
            self.logger, "Upgrade all pipx applications",
            timeout=300
        )
        
        # pipx returns 0 even if nothing to upgrade
        success = rc == 0
        self.results.append(("pipx", success, f"exit code {rc}"))
        return success
    
    def update_docker(self) -> bool:
        """Update Docker images (optional, can be destructive)."""
        self.log_section("DOCKER - Docker Image Updates (Optional)")
        
        if not shutil.which("docker"):
            self.logger.info("docker not found in PATH, skipping")
            self.results.append(("docker", None, "Not installed"))
            return True
        
        # Check if we can connect to docker
        rc, _, _ = run_command(
            ["docker", "info"],
            self.logger, "Check Docker availability",
            timeout=10
        )
        if rc != 0:
            self.logger.warning("Docker not available or no permission")
            self.results.append(("docker", False, "Not available"))
            return False
        
        self.logger.info("Docker image updates are user-specific and can be destructive.")
        self.logger.info("Use 'docker compose pull && docker compose up -d' in each project.")
        self.results.append(("docker", None, "Skipped (manual action required)"))
        return True
    
    def print_summary(self) -> None:
        """Print final summary of all updates."""
        self.logger.info("")
        self.logger.info("=" * 70)
        self.logger.info("UPDATE SUMMARY")
        self.logger.info("=" * 70)
        self.logger.info(f"{'Package Manager':<20} {'Status':<10} {'Details'}")
        self.logger.info("-" * 70)
        
        all_success = True
        for name, success, details in self.results:
            status = "✓" if success else "✗" if success is False else "○"
            self.logger.info(f"{name:<20} {status:<10} {details}")
            if success is False:
                all_success = False
        
        self.logger.info("-" * 70)
        self.logger.info(f"Log saved to: {LOG_FILE}")
        self.logger.info("=" * 70)
        
        return all_success


def main():
    """Main entry point."""
    logger = setup_logging()
    
    logger.info("=" * 70)
    logger.info("Arch Linux System Updater - Starting")
    logger.info(f"Timestamp: {datetime.now().isoformat()}")
    logger.info(f"Hostname: {os.uname().nodename}")
    logger.info(f"User: {os.environ.get('USER', 'unknown')}")
    logger.info("=" * 70)
    logger.info("")
    
    # Check if running with appropriate permissions
    is_root = check_root()
    sudo_user = os.environ.get("SUDO_USER")
    
    if is_root and not sudo_user:
        logger.warning("Running as root without SUDO_USER. yay may fail (cannot run as root).")
        logger.warning("Recommended: Run as regular user with sudo for pacman operations.")
    
    # Acquire lock to prevent concurrent execution
    if not acquire_lock(logger):
        sys.exit(1)
    
    try:
        updater = PackageUpdater(logger)
        
        # 1. Pacman (official repos) - requires root
        if is_root:
            updater.update_pacman()
        else:
            logger.warning("Skipping pacman (requires root). Run with sudo.")
            updater.results.append(("pacman", None, "Skipped (need root)"))
        
        # 2. Yay (AUR) - should NOT run as root
        if not is_root or sudo_user:
            updater.update_yay()
        else:
            logger.warning("Skipping yay (cannot run as root)")
            updater.results.append(("yay", None, "Skipped (cannot be root)"))
        
        # 3. Other package managers (can run as user)
        updater.update_uv()
        updater.update_pip_user()
        updater.update_pipx()
        updater.update_npm()
        updater.update_cargo()
        updater.update_flatpak()
        updater.update_docker()
        
        # Print summary
        all_success = updater.print_summary()
        
        if all_success:
            logger.info("All updates completed successfully!")
            return 0
        else:
            logger.warning("Some updates failed. Check the log for details.")
            return 1
            
    except KeyboardInterrupt:
        logger.error("Update interrupted by user")
        return 130
    except Exception as e:
        logger.exception(f"Unexpected error: {e}")
        return 1
    finally:
        release_lock(logger)


if __name__ == "__main__":
    sys.exit(main())
