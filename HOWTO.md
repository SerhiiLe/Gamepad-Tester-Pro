# Gamepad Tester Pro — Practical Guide and Engineering Reference (HOWTO) 📘

**English** | [Русский](HOWTO_RU.md)

This guide describes every diagnostic function in **Gamepad Tester Pro**, the physical principles of game-controller components, its analysis methods, and practical interpretation rules.

The guide is intended for service-center technicians, custom-controller builders, quality-control engineers, and advanced users.

---

## Contents

1. [Linux Data-Capture Architecture](#1-linux-data-capture-architecture)
2. [Analog Thumbsticks: Complete Diagnostics](#2-analog-thumbsticks-complete-diagnostics)
3. [Analog Triggers LT/RT, L2/R2](#3-analog-triggers-ltrt-l2r2)
4. [Buttons and Contact-Chatter Detection](#4-buttons-and-contact-chatter-detection)
5. [Polling Rate and Bus Jitter](#5-polling-rate-and-bus-jitter)
6. [Force Feedback and Lighting](#6-force-feedback-and-lighting)
7. [Tolerance Summary and Technical Verdict](#7-tolerance-summary-and-technical-verdict)
8. [Service-Technician Reference](#8-service-technician-reference)

---

## 1. Linux Data-Capture Architecture

Unlike browser-based testers, which are limited by the browser `requestAnimationFrame` cycle (typically 60–144 Hz), **Gamepad Tester Pro** communicates directly with the Linux kernel input subsystem through **`evdev`** (`/dev/input/event*`) and low-level **`hidraw`**.

```
[ Hardware Controller ]
          | (USB HID / Bluetooth HID)
          v
[ Linux Kernel Drivers (xpad / hid-sony / hid-generic) ]
          | Microsecond hardware timestamps (timeval: sec + usec)
          v
[ Gamepad Tester Pro Backend (evdev event stream) ]
          | Real-time streaming analytics
          v
[ UI and Device Passport (PySide6 / QPainter) ]
```

### Key Advantages

- **Microsecond timing accuracy:** each event carries a kernel hardware timestamp independent of CPU load and interface rendering frequency.
- **No artificial processing delay:** button and axis events are processed immediately after reception from the USB interrupt.
- **Direct descriptor access:** vibration motors, trigger motors, and LEDs can be controlled separately without an emulation layer.

---

## 2. Analog Thumbsticks: Complete Diagnostics

### 2.1. Sensor Types

| Sensor type | Operating principle | Advantages | Vulnerabilities and defects |
| :--- | :--- | :--- | :--- |
| **Resistive potentiometer** *(ALPS, Favor Union)* | A metal wiper slides across a resistive carbon track. | Low cost and low power consumption. | Track wear, microcracks, electrical noise, oxidation, and inevitable center drift. |
| **Hall-effect sensor** *(K-Silver, GuliKit, JH16/20)* | Measures changes in magnetic-field strength as the magnet moves. | No mechanical contact, making the sensor theoretically wear-free. | Supply-voltage instability, temperature-dependent center drift, external magnetic fields, and PCB noise. |
| **TMR (tunnel magnetoresistance)** | Quantum tunneling effect in spin-polarized electrons. | Extremely precise, low noise, and low power consumption. | Requires precise magnetic alignment and is sensitive to mechanical impacts. |

### 2.2. Stage 0: Free Travel and ADC Resolution

#### Physical Meaning

A controller microcontroller's analog-to-digital converter (ADC) converts sensor voltage into integer coordinates:

- 8-bit ADC: $2^8 = 256$ levels, approximately 256 units in a 16-bit scale.
- 10-bit ADC: $2^{10} = 1024$ levels, approximately 64 units.
- 12-bit ADC: $2^{12} = 4096$ levels, approximately 16 units.

#### Analysis Algorithm

The application continuously analyzes differences between coordinates in consecutive packets:

1. **Deadband:** stationary movement below 120 units is blocked to avoid mistaking hand tremor or thermal noise for a 16-bit signal.
2. **High-speed cutoff:** rapid movements above 250 units per sample are discarded because motion dynamics smear the physical step.
3. **Quantization-peak detection:** filtered coordinates from EMA/IIR hardware can change in steps. A characteristic second-derivative peak identifies the true ADC quantization step.

#### Practical Assessment

- **8-bit (approximately 256 levels):** budget controllers. Movement may appear stepped.
- **10-bit (approximately 1024 levels):** common console standard. Good smoothness and filtering.
- **12-bit (approximately 4096 levels):** modern premium controllers. Sub-pixel smoothness suitable for competitive shooters.

> [!TIP]
> Rotate the stick smoothly and continuously around a circle at a moderate speed for 3–5 seconds, without abrupt motion.

### 2.3. Stage 1: Centering and Initial Drift

#### Physical Meaning

Measures axis displacement from the ideal $(0.0, 0.0)$ position after the user releases the stick:

$$\text{Drift}_X = \frac{|X_{\text{rest}}|}{X_{\text{max}}} \times 100\%, \quad \text{Drift}_Y = \frac{|Y_{\text{rest}}|}{Y_{\text{max}}} \times 100\%$$

#### Limits

- **Below 5.0% — PASS:** the stick is considered healthy and is inside the normal game dead zone (usually 5–10%).
- **5.0–8.0% — WARN:** acceptable for casual games but may cause aim drift in competitive games with zero or small dead zones.
- **Above 8.0% — DEFECT:** significant center drift. Characters or cameras may move automatically.

#### Common Causes

1. Return spring fatigue or misalignment.
2. Wear in the plastic gimbal or pivot socket.
3. Carbon-track contamination or wear near center position.
4. Incorrect controller microcontroller calibration, especially in Hall-effect designs.

### 2.4. Stage 2: Circularity Error and Gate Shape

#### Physical Meaning

Shows how closely the controller's physical or software travel limit resembles a unit circle ($R = 1.0$):

$$\text{Error}_{\text{circ}} = \frac{1}{N} \sum_{i=1}^{N} \left| R_i - 1.0 \right| \times 100\%$$

```
   Circular Gate                       Square Gate
        ┌─────────┐                         ┌─────────┐
     ┌──┘         └──┐                      │ •     • │
    ┌┘      +      └┐                      │    +    │
     └──┐         ┌──┘                      │ •     • │
        └─────────┘                         └─────────┘
```

#### Limits by Construction

1. **Round gate / ring:**
   - Xbox Series/One, DualShock 4, DualSense, Nintendo Pro Controller.
   - **Tolerance:** circularity error below $8.0–10.0\%$.
2. **Square or rectangular gate:**
   - Retro controllers and some arcade or low-cost designs.
   - $X$ and $Y$ reach independent limits, producing $R = \sqrt{1^2 + 1^2} \approx 1.414$ at diagonals.
   - **Tolerance:** approximately $18.0–22.0\%$ is structurally normal.

#### Diagnostic Anomalies

- **Error below 1.5% on a resistive stick:** may indicate firmware-side radial rounding that hides mechanical wear.
- **Maximum radius below $R_{\text{max}} < 0.90$:** the character may switch from running to walking during turns because the game does not observe a full axis deflection.

> [!TIP]
> Make 2–3 slow, complete rotations around the stick's physical travel limit, both clockwise and counterclockwise.

### 2.5. Stage 3: Noise and Jitter at Hold Points

#### Physical Meaning

Determines signal cleanliness while the stick is held in four positions: **North ($Y=+0.65$), East ($X=+0.65$), South ($Y=-0.65$), and West ($X=-0.65$)**.

#### Hand-Tremor Filtering

Human hand tremor is normally around 8–12 Hz and cannot be eliminated physically. The algorithm uses first-order differences:

$$\Delta X_i = X_{i+1} - X_i, \quad \Delta Y_i = Y_{i+1} - Y_i$$

For broadband high-frequency noise, the standard deviation of the original signal is estimated as:

$$\sigma_{\text{noise}} = \frac{\text{StdDev}(\Delta)}{\sqrt{2}}$$

This removes slow hand movement and isolates high-frequency ADC and sensor noise.

#### Limits

- **Below 1.00% — EXCELLENT:** typical of clean Hall-effect sensors and new potentiometers.
- **1.00–1.50% — PASS:** normal working range for a healthy controller.
- **Above 1.50% or peak above 1.80% — DEFECT:**
  - Potentiometers: worn carbon coating, scratches, graphite dust, or oxidized wiper contacts.
  - Hall-effect sensors: supply-ripple or insufficient LDO filtering.

> [!TIP]
> Move the stick into the highlighted circle, wait until the circle changes color, and hold it inside the circle for approximately 0.5–1 second.

### 2.6. Stage 4: Snapback and Decay

#### Physical Meaning

**Snapback** is a rapid overshoot across the center after the stick is released from an extreme position. The return spring accelerates the mechanism toward center, and insufficient damping allows the stick to pass through zero by inertia.

#### Gameplay Impact

- Fighting games and platformers: the character may instantly turn away or execute an attack in the wrong direction.
- Shooters: the aim may jerk sharply in the opposite direction during fast view movement.

#### Test Method

1. **X axis:** perform 6 rapid releases, left and right.
2. **Y axis:** perform 6 rapid releases, up and down.
3. The complete sequence contains 12 releases.

#### Limits

- **Peak below 5.0% — PASS:** the overshoot is effectively damped.
- **Peak above 5.0% — SNAPBACK DETECTED.**
- **Snapback probability:**
  - 0% — ideal.
  - Below 10% — acceptable.
  - Above 10% — mechanical defect.

#### Mitigation

- Apply a high-viscosity damping lubricant based on silicone or PTFE to the pivot.
- Use lighter stick caps to reduce return kinetic energy.
- Add a 0.22–0.47 µF non-polarized capacitor between the potentiometer signal and ground as a passive snapback filter.

---

## 3. Analog Triggers LT/RT, L2/R2

### Operating Principle

- **Potentiometer triggers** *(Xbox 360 and older controllers):* a toothed trigger sector rotates a miniature potentiometer.
- **Hall-effect triggers** *(Xbox One/Series, DualShock 4, DualSense):* a permanent magnet moves relative to an analog Hall-effect sensor.

### Measurements

1. **Rest position (0.0%):** the trigger must not register input at rest. A zero drift may cause constant throttle or firing.
2. **Maximum travel (100.0%):** reaching only 85–92% at the physical stop prevents a racing car or aircraft from reaching full output.
3. **Travel smoothness and linearity:** no jumps or stepped behavior during a slow press.

---

## 4. Buttons and Contact-Chatter Detection

**Switch chatter** is a sequence of unintended micro-disconnections and microconnections during a physical switch transition.

```
Ideal signal:  0 0 0 0 0 0 0 0 0 0 0 0 1 1 1 1 1 1 1 1 1 1 1
Real chatter:  0 0 0 0 0 0 0 0 0 0 0 0 1 0 1 0 0 1 1 0 1 1 1
                                  Chatter (< 7 ms)
                                  In a game: double click or double jump
```

### Detection Threshold (< 7 ms)

- The physiological limit of human jitter-clicking is approximately 14–18 presses per second, corresponding to conscious press intervals above 55–70 ms.
- Any `PRESS -> RELEASE -> PRESS` sequence faster than 7.0 ms is considered mechanically induced contact chatter.

### Switch Types and Defects

1. **Conductive rubber / membrane buttons**
   - Symptoms: dome fatigue, contaminated graphite pad, or oxidized PCB traces.
   - Effect: missed presses or chaotic chatter.
2. **Mechanical micro switches** *(Omron, Kailh, LB/RB switches)*
   - Symptoms: spring-plate fatigue or contact erosion.
   - Effect: unintended double presses.

> [!NOTE]
> The **Chatter (<7 ms)** column in the button table must remain zero. Any nonzero value is a reason to clean or replace the switch.

At 125 Hz, a controller produces a packet every 8 ms, making sub-millisecond chatter difficult to detect reliably. At 250 Hz the interval is 4 ms, and custom 500 Hz or 1000 Hz controllers provide 2 ms or 1 ms resolution. Chatter is more visible at these higher rates and may require better switches or firmware-side debouncing.

---

## 5. Polling Rate and Bus Jitter

### Polling-Rate Standards

- **125 Hz (8.0 ms):** common wired USB HID mode.
- **250 Hz (4.0 ms):** standard Xbox wireless-adapter protocol.
- **500 Hz (2.0 ms):** common DualShock 4 Bluetooth mode.
- **1000 Hz (1.0 ms):** Sony DualSense, GP2040-CE arcade controllers, and overclocked controllers.

### Graph and Parameter Interpretation

1. **Base interval ($dt$):** modal hardware time between adjacent controller packets.
2. **Hardware jitter (StdDev):** standard deviation of packet intervals during continuous stick motion:
   - A good cable and stable USB host: below $0.05$ ms.
   - Poor Bluetooth radio quality or a congested USB hub: above $0.50$ ms, producing micro-stutter and input delay.
3. **Maximum interval ($\Delta t_{\text{max}}$):**
   - Linux `evdev` is event-driven. A stationary stick does not require repeated packets with unchanged coordinates.
   - Rest intervals of 50–100 ms are normal OS behavior, not a controller defect.
   - Jitter measurements are valid only during continuous, active stick motion.

> [!NOTE]
> Excessive jitter and packet loss are especially important for wireless controllers and may indicate poor construction, radio interference, excessive distance, or weak signal.

---

## 6. Force Feedback and Lighting

### Vibration Motors

1. **Left / heavy motor:** lower rotation speed and a larger eccentric tungsten or lead mass. Produces low-frequency effects such as explosions, impacts, and vehicle collisions.
2. **Right / light motor:** higher rotation speed and a small eccentric mass. Produces high-frequency effects such as gunfire, rough road texture, or bow tension.

### Force-Feedback Descriptor Check

On connection, the application verifies the `evdev` force-feedback support. If vibration is unsupported, as in a basic arcade hitbox or controller without vibration motors, the interface warns:

`⚠️ The device does not support hardware force feedback (Force Feedback is absent from the HID descriptor).`

### Lighting

- **Sony DualShock 4 / DualSense:** 24-bit RGB light bar and five Player LEDs.
- **Microsoft Xbox 360:** Ring of Light around the Guide button, with four independent quadrants and slot or animation effects.
- **Third-party DirectInput controllers:** Linux kernel APIs generally do not expose lighting control, so they remain available only through the compatibility information view.

---

## 7. Tolerance Summary and Technical Verdict

The stick window and final report evaluate every parameter against fixed criteria:

| # | Parameter | PASS | WARN | DEFECT | Stage |
| :---: | :--- | :---: | :---: | :---: | :--- |
| **0** | **Center drift, X axis** | $< 5.0\%$ | $5.0–8.0\%$ | $> 8.0\%$ | Stage 1: Center |
| **1** | **Center drift, Y axis** | $< 5.0\%$ | $5.0–8.0\%$ | $> 8.0\%$ | Stage 1: Center |
| **2** | **360-degree circularity** | $< 8.0\%$ (round)<br>$< 22.0\%$ (square) | $8.0–12.0\%$ | $> 12.0\%$ (round)<br>$R < 0.90$ | Stage 2: Circularity |
| **3** | **Potentiometer noise, X** | $< 1.50\%$ | $1.50–1.80\%$ | $> 1.80\%$ | Stage 3: Hold points |
| **4** | **Potentiometer noise, Y** | $< 1.50\%$ | $1.50–1.80\%$ | $> 1.80\%$ | Stage 3: Hold points |
| **5** | **Snapback, X axis** | Peak $< 5.0\%$ | Peak $5.0–8.0\%$ | Peak $> 8.0\%$ | Stage 4: Snapback |
| **6** | **Snapback, Y axis** | Peak $< 5.0\%$ | Peak $5.0–8.0\%$ | Peak $> 8.0\%$ | Stage 4: Snapback |
| **7** | **Snapback probability** | $0.0\%$ | Below $10.0\%$ | $> 10.0\%$ | Stage 4: Snapback |
| **8** | **Overall verdict** | **✅ PASS** | **⚠️ WARN** | **⚠️ DEFECT** | Combined calculation |

> [!NOTE]
> Steam's stick-deviation settings are roughly 6% minimum, 12% default, and 18% maximum. These settings may delay the need for repair or replacement, but lower tolerated deviation generally provides more accurate control. Large center drift that cannot be removed through calibration or a wider blind zone, or excessive noise, makes precise control difficult.

---

## 8. Service-Technician Reference

### Problem: Stick drift above 5.0%

1. **Diagnosis:** open **Stage 1 (Center)** and release the stick. If displacement is stable and unchanged by light movement, the center calibration has shifted. If the position varies after every release, the spring or pivot bushing may be worn.
2. **Resolution:**
   - Hall-effect controller: run the manufacturer's hardware calibration procedure or use the supported button combination.
   - Resistive potentiometer: clean it with high-purity isopropyl alcohol through the pot openings. If the resistive layer is worn through to the substrate, replace the potentiometer or the complete 3D module.

### Problem: Noise or steps above 1.80%

1. **Diagnosis:** open **Stage 3 (Hold Points)**. The marker should vibrate with high-frequency movement at a noisy position.
2. **Resolution:**
   - Potentiometer: worn wiper or graphite contamination. Clean with alcohol; replace the stick module if noise remains.
   - Hall-effect sensor: check the PCB 3.3 V supply for battery DC/DC ripple.

### Problem: Strong snapback above 10%

1. **Diagnosis:** open **Stage 4 (Snapback)** and run 12 releases. Stable oscillation across zero confirms snapback.
2. **Resolution:**
   - Apply high-viscosity lubricant to the pivot to increase resistance during fast return motion.
   - Add a 0.1–0.47 µF ceramic capacitor between the axis signal and ground to create a passive RC filter.

### Problem: Button chatter above zero

1. **Diagnosis:** open the **Buttons** tab and press the suspect button 20–30 times. A rising chatter counter confirms a fault.
2. **Resolution:**
   - Membrane button: open the controller and clean the PCB contact pads and membrane graphite pads with isopropyl alcohol. Do not use abrasives.
   - Mechanical micro switch: fatigue in the switch mechanism requires desoldering and replacing the micro switch.
