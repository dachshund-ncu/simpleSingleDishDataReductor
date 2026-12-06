# Install and launch {#installation}

## Use a release installer {#installers}

The SSDDR 1.30 release offers Ubuntu and Fedora packages for x86-64 and macOS disk images for Apple Silicon and Intel. The release has no Windows installer as of 6 December 2026. Windows x86-64 packaging remains an unverified build target. Windows users can try the Python checkout below. [SSDDR 1.30 release and assets](https://github.com/dachshund-ncu/simpleSingleDishDataReductor/releases/tag/v1.30)

| System | Asset | Install |
| --- | --- | --- |
| Ubuntu 22.04, 24.04 or 26.04, x86-64 | Matching `*-ubuntu*-amd64.deb` | Run `sudo apt install ./downloaded-file.deb`, substituting the actual file name. |
| Fedora 44 or 45, x86-64 | Matching `*.fc44.x86_64.rpm` or `*.fc45.x86_64.rpm` | Run `sudo dnf install ./downloaded-file.rpm`. |
| macOS 15 or later | `*-macos-arm64.dmg` for Apple Silicon or `*-macos-x86_64.dmg` for Intel | Open the image and drag SSDDR into **Applications**. |

The macOS application has an ad-hoc signature. If Gatekeeper blocks SSDDR on first launch, use **System Settings → Privacy & Security → Open Anyway** if macOS offers it.

On Linux, open **Simple Single Dish Data Reductor** from the application menu or run `ssddr` in a terminal. On macOS, open SSDDR in **Applications**. Its executable is `/Applications/SSDDR.app/Contents/MacOS/ssddr`. Install the newer package or replace the app bundle to upgrade. Use `sudo apt remove ssddr`, `sudo dnf remove ssddr`, or move the macOS app to Trash to uninstall. Settings, cached astronomical resources and exported products live separately from the program.

## Run from a Python checkout {#source-install}

Start in a checkout of the version you want to run. Install Git LFS and uv 0.11.7. SSDDR requires Python 3.11 or later and the checkout selects Python 3.12 by default. Run these commands from the checkout. [SSDDR source repository](https://github.com/dachshund-ncu/simpleSingleDishDataReductor)

```sh
git lfs install
git lfs pull
export UV_GIT_LFS=true
uv sync --locked
uv run --locked --no-sync ssddr --version
uv run --locked --no-sync ssddr
```

In PowerShell use `$env:UV_GIT_LFS = "true"` for the environment setting. From a terminal, `ssddr observation.tar.bz2` opens one archive directly. Pass multiple archive paths to populate the workspace. Add `--onoff` when the inputs use on-off observing and `--nocal` to start the workspace with automatic flux calibration disabled. With a checkout, put `uv run --locked --no-sync` before `ssddr`.

On Linux, the checkout also offers `./scripts/ssddr-desktop install` to install SSDDR and its application menu launcher after setting up Git LFS. Run `./scripts/ssddr-desktop update` from a newer checkout to upgrade or use `./scripts/ssddr-desktop uninstall` to remove that installation.

## First launch and offline use {#offline}

A new installation opens an empty **Observation workspace**. The first archive load may fetch astronomy reference data to compute sky and velocity corrections. Before going offline, use the same OS account that will run SSDDR and prepare the Astropy cache while online.

```sh
ssddr --headless prepare-astronomy
```

From source use `uv run --locked --no-sync ssddr --headless prepare-astronomy`. Substitute the installed executable path where appropriate. Preparation caches IERS B Earth orientation data and the JPL DE430 ephemeris, about 115 MiB. On success it prints `IERS B and JPL DE430 are available in the Astropy cache.` Test a representative observation before taking the machine offline.

To disable future network access by Astropy, add these settings to the user’s Astropy configuration after preparing the cache.

```ini
[utils.data]
allow_internet = False

[utils.iers.iers]
auto_download = False
```

Flux calibration tables have a [separate cache](#calibration-tables). Download or import the relevant tables before working offline, or reduce in K. The factory segmentation models ship with SSDDR and run offline.

![The empty Observation workspace at first launch](../../screenshots/welcome.png)

## Install the optional RT4SV++ companion {#rt4sv-install}

RT4SV++ is recommended for viewing and analysing the reduced FITS spectra that SSDDR exports. SSDDR runs independently. RT4SV++ has its own release packages. Version 1.53 includes a portable Windows ZIP, while SSDDR 1.30 has no Windows installer. Choose the asset that matches your system from the [official RT4SV++ GitHub Releases](https://github.com/dachshund-ncu/rt4svpp/releases). [RT4SV++ 1.53 release](https://github.com/dachshund-ncu/rt4svpp/releases/tag/v1.53)

| System | Download and launch |
| --- | --- |
| Ubuntu 22.04, 24.04 or 26.04, x86-64 | Download the matching `.deb`. From the download directory run `sudo apt install ./package.deb` with the actual filename. Open **RT4SV++** from the application menu or run `rt4sv++`. |
| Fedora 44 or 45, x86-64 | Download the matching `.rpm`. From the download directory run `sudo dnf install ./package.rpm` with the actual filename. Open **RT4SV++** from the application menu or run `rt4sv++`. |
| macOS, Apple Silicon or Intel | Open the `macos-arm64.dmg` for Apple Silicon or the `macos-x86_64.dmg` for Intel, then drag **RT4SV++** into **Applications** and open it there. The app is signed ad hoc. If Gatekeeper blocks first launch, use **System Settings → Privacy & Security → Open Anyway** if available. |
| Windows 10 (1903 or later) or Windows 11, x86-64 | Extract the entire `windows-x86_64.zip` to a writable folder and double-click `rt4sv++.exe` inside the extracted folder. Keep the executable with the bundled libraries and Qt plugins. |

After SSDDR publishes the FITS file, copy its path from **Exported FITS**. In the RT4SV++ welcome screen choose **Get started → Open FITS files…** and select that file. See [FITS and RT4SV++](#rt4sv) for what to check on opening the spectrum.
