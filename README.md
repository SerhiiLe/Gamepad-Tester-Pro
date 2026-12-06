# Gamepad Tester Pro 🎮

**English** | [Русский](README_RU.md)

A professional software suite for in-depth testing, calibration, and quality control of gaming controllers on Linux.

The application is designed to identify mechanical defects in buttons and potentiometers, Hall-effect and TMR sensors, stick centering, and polling-bus behavior.

---

## 🚀 Main Features

### 1. Analog Stick Analysis
* **Jitter / Noise:** Measures fluctuations during movement (useful-signal filtering and second-derivative noise calculation) and while the stick is held outside the center dead zone.
* **Snapback / Overshoot:** Automatically detects sudden stick release from an extreme position. Reports overshoot across the center axis and decay time.
* **Circularity Error:** Calculates deviation of the 360-degree movement trace from an ideal circle and visualizes edge points.
* **Centering:** Checks whether the stick returns to zero after release.

### 2. Buttons and Contact-Chatter Detection
* **Core hardware timing:** Uses microsecond timestamps from the Linux Input Subsystem (`evdev`).
* **Chatter detection (< 7 ms):** Detects rapid `Pressed -> Released -> Pressed` sequences that indicate wear or contamination in mechanical switches.
* **Descriptor matching:** Displays the raw button code (Hex/Dec) and automatically maps it to the controller layout.

### 3. Polling Rate and Data Bus
* Real-time packet frequency (125 Hz, 250 Hz, 500 Hz, 1000 Hz).
* Polling interval jitter (jitter / standard deviation in ms).
* Time-between-packet oscilloscope trace ($\Delta t$) and missed-packet counter.

### 4. Controller and Layout Profiles
* **Sony DualSense (PS5) and DualShock 4 (PS4):** RGB light bar, player LEDs, battery-level reading, and force feedback.
* **GP2040-CE (Raspberry Pi Pico / RP2040):** Full support for 1000 Hz arcade controllers and fight sticks with mechanical switches.
* **Microsoft Xbox (XInput / Series / One / 360):** Rumble motors and Ring of Light patterns.
* **Automatic recognition:** Distinguishes **Android AOSP HID** and **PC DirectInput (0x120)** profiles, with manual switching available.

### 5. Controller Passport and Reports
* Generates a text report with a technical verdict (PASS / WARN / DEFECT).
* Exports a professional **device PDF passport** using the built-in `QPdfWriter + QTextDocument` stack for service centers and quality control.

### 6. Engineer Reference and Diagnostic Methodology
Detailed hardware physics, metric interpretation, tolerances, and defect-repair guidance are available in [HOWTO.md](HOWTO.md).

---

## 📦 System Dependencies and Installation

Package lists for **Manjaro / Arch Linux** and **Debian / Ubuntu** are provided in [DEPENDENCIES.md](DEPENDENCIES.md).

### Quick installation on Manjaro / Arch:

```bash
sudo pacman -S python-pyside6
```

---

## 🛠 Launch

Launch the graphical interface:

```bash
python3 main.py
# or
./run.py
```

Run fast CLI controller scanning:

```bash
python3 main.py --cli
# or
python3 main.py --list
```

## 📽️ Screenshots

![sticks](screenshots/sticks.webp)

![buttons](screenshots/buttons.webp)

![report](screenshots/report.webp)

![report-pdf](screenshots/report-pdf.webp)

## 🤔 Comparison with Other Projects

Comprehensive gamepad-testing utilities are surprisingly rare, and most existing options have limited depth. Browser-based services generally provide only a rough estimate of whether a defect exists and how severe it is. That is often sufficient to decide whether to repair or discard a controller, but not to express the result in repeatable numbers during a repair.

The main limitation of web-based tools is the low effective polling speed caused by multiple layers: driver -> SDL/XInput -> browser. Each layer adds delay and may lose events. This utility communicates directly with the Linux driver to obtain data as quickly and accurately as possible. The trade-off is a strong Linux dependency.

The closest implementation is [GamePadTester](https://github.com/deuxdoom/GamePadTester). It works on Linux and Windows, is distributed as a large archive, and does not require installation, but it is less precise.

- Android/iOS: [DriftPad](https://zydeno.com/apps/driftpad-gamepad-tester/)
- [Gamepadla](https://gamepadla.com/uk/soft.pdl) provides a set of separate testing utilities.

The usefulness of such a utility is open to debate. It was needed here to test a custom handmade controller:

- [Xbox controller](https://github.com/SerhiiLe/gamepadPicoXbox360)
- [Sony/Nintendo/Android controller](https://github.com/SerhiiLe/gamepadPicoGemini)

The goal was to build a utility that clearly showed the measured behavior and made it possible to compare the results against GP2040-CE and commercial controllers.
