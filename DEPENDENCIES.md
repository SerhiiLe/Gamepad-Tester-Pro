# Gamepad Tester / System Dependencies

**English** | [Русский](DEPENDENCIES_RU.md)

This document lists the libraries and system settings required to run the Gamepad Tester diagnostic suite on supported Linux distributions.

The only mandatory library is **`PySide6`**.

---

## 1. Package Summary

| Purpose | Python module | Status | Manjaro / Arch Linux (`pacman`) | Debian / Ubuntu (`apt`) |
| :--- | :--- | :--- | :--- | :--- |
| **GUI, charts, and PDF** | `PySide6` | Required | `python-pyside6` | `python3-pyside6` / `pip install PySide6` |
| **Fallback `absinfo` reader** | `evdev` | Optional fallback | `python-evdev` | `python3-evdev` |

*Primary device reads for `/dev/input/event*` and `/dev/hidraw*` are performed directly through Linux `ioctl` calls and the Python standard library, without third-party wrappers.*

---

## 2. Installation on Manjaro / Arch Linux

```bash
sudo pacman -Syu
sudo pacman -S python-pyside6
```

---

## 3. Installation on Debian / Ubuntu (22.04 / 24.04+)

```bash
sudo apt update
sudo apt install -y python3-pip

# PySide6 (if unavailable from apt in your distribution):
pip3 install --user PySide6
```

---

## 4. Installation in a Python Virtual Environment (`venv` / `pip`)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 5. Device-Access Permissions (udev Rules)

By default, `/dev/input/event*` and `/dev/hidraw*` devices may require superuser permissions on some distributions. To run the utility without `sudo`:

### Method 1: Add the user to the `input` group

```bash
sudo usermod -a -G input $USER
```

*Log out and back in after running this command.*

### Method 2: Create a udev rule for game controllers (recommended)

Create `/etc/udev/rules.d/99-gamepad.rules`:

```udev
# hidraw and event access for game controllers
KERNEL=="hidraw*", ATTRS{idVendor}=="054c", MODE="0666"   # Sony DualShock / DualSense
KERNEL=="hidraw*", ATTRS{idVendor}=="045e", MODE="0666"   # Microsoft Xbox
KERNEL=="hidraw*", ATTRS{idVendor}=="2e8a", MODE="0666"   # Raspberry Pi Pico / GP2040-CE
KERNEL=="uinput", MODE="0660", GROUP="input", OPTIONS+="static_node=uinput"
```

Apply the rules:

```bash
sudo udevadm control --reload-rules && sudo udevadm trigger
```
