"""
Analog Sticks Analysis Module
Analyzes analog sticks in real-time with stage-gated metric recording
and separate tracking for X and Y axes to diagnose individual potentiometers and springs:
- Center drift X & Y
- Resistor / sensor noise X & Y (using robust successive-difference method to isolate true ADC/wiper jitter from hand drift)
- Snapback overshoot X & Y
- Circularity 360° (with smooth perimeter tracking down to r >= 0.55 for all controller gates)
"""

import math
import collections
from collections import Counter
from typing import Dict, List, Tuple, Optional, Set
from dataclasses import dataclass, field


@dataclass
class SnapbackEvent:
    """Represents a detected snapback (stick overshooting opposite half-plane on release)."""
    timestamp: float
    axis_name: str
    release_from: float       # Starting position (e.g. +1.0)
    overshoot_peak: float     # Max opposite deflection (e.g. -0.22)
    return_duration_ms: float
    waveform: List[Tuple[float, float]] = field(default_factory=list)


class StickAnalyzer:
    """
    Performs real-time physics and signal analysis for a single 2D stick (X, Y).
    Separates X and Y metrics to identify specific potentiometer/spring degradation.
    """

    CENTER_SETTLE_SEC: float = 0.35      # Wait 350 ms after deflection/release so transients never enter
    CENTER_MEASURE_SEC: float = 2.00     # Measure settled resting zero zone over 2.0 seconds
    CENTER_MAX_SPEED_STEP: float = 0.012 # Max per-step movement considered stationary
    CENTER_RADIUS_LIMIT: float = 0.22

    def __init__(self, name: str = "Left Stick"):
        self.name = name

        # Active test stage (0: Free, 1: Center, 2: Circle, 3: Targets, 4: Snapback)
        self.active_stage: int = 0
        self.is_inside_target: bool = False

        # Completion flags
        self.center_tested: bool = False
        self.circularity_tested: bool = False
        self.jitter_tested: bool = False
        self.snapback_tested: bool = False

        # Raw coordinate ranges
        self.raw_min_x: int = -32768
        self.raw_max_x: int = 32767
        self.raw_min_y: int = -32768
        self.raw_max_y: int = 32767

        # Current normalized state (-1.0 .. +1.0)
        self.curr_x: float = 0.0
        self.curr_y: float = 0.0
        self.curr_raw_x: int = 0
        self.curr_raw_y: int = 0

        # Stage 1: Center drift & zero-drift zone per axis
        self.center_drift_pct: float = 0.0
        self.center_drift_x_pct: float = 0.0
        self.center_drift_y_pct: float = 0.0
        self.center_samples: collections.deque = collections.deque(maxlen=250)
        self._passive_center_samples: collections.deque = collections.deque(maxlen=150)
        self.center_mean_x_pct: float = 0.0
        self.center_mean_y_pct: float = 0.0
        self.center_zone_radius_pct: float = 0.0
        self.center_min_x_pct: float = 0.0
        self.center_max_x_pct: float = 0.0
        self.center_min_y_pct: float = 0.0
        self.center_max_y_pct: float = 0.0
        self.center_phase: str = "wait"   # 'wait' -> 'settling' -> 'measuring' -> 'done'
        self.center_progress_pct: float = 0.0
        self._center_settle_start_ts: Optional[float] = None
        self._center_measure_start_ts: Optional[float] = None
        self._center_last_ts: Optional[float] = None
        self._wall_tick_ts: Optional[float] = None
        self._center_prev_x: Optional[float] = None
        self._center_prev_y: Optional[float] = None
        self._last_motion_ts: Optional[float] = None

        # Behavioral anomaly counters (software deadzone detection)
        self._exact_zero_hits: int = 0
        self._inner_micro_hits: int = 0
        self._had_deflection: bool = False

        # Stage 2: Circularity & Outer Envelope
        self.boundary_points: List[Tuple[float, float]] = []
        self._outer_envelope: Dict[int, float] = {}              # bin_idx (0..71) -> max_r
        self._outer_points: Dict[int, Tuple[float, float]] = {}  # bin_idx -> (x, y)
        self.circularity_error_pct: float = 0.0
        self.max_radial_reach: float = 0.0
        self.gate_shape_detected: str = "Круглый (с безелем)"

        # Stage 3: Jitter in target zones per axis
        self._target_samples: List[Tuple[float, float]] = []
        self.held_jitter_x: float = 0.0
        self.held_jitter_y: float = 0.0
        self.peak_jitter_x_pct: float = 0.0
        self.peak_jitter_y_pct: float = 0.0
        self.peak_jitter_pct: float = 0.0

        # History for waveform oscilloscope (always active)
        self._history = collections.deque(maxlen=300)
        self.last_flick_waveform: List[Tuple[float, float]] = []
        self.last_flick_axis: str = "X"
        self._tracking_release = False
        self._release_start_time = 0.0
        self._release_start_x = 0.0
        self._release_start_y = 0.0
        self._release_raw_history: List[Tuple[float, float, float]] = []
        self._release_max_overshoot: float = 0.0
        self._release_overshoot_axis: str = "X"

        # Stage 4: Snapback dynamics & series
        self.target_flicks_count: int = 12
        self.total_flicks: int = 0
        self.total_flicks_x: int = 0
        self.total_flicks_y: int = 0
        self.snapback_flicks: int = 0
        self.snapback_flicks_x: int = 0
        self.snapback_flicks_y: int = 0
        self.snapback_rate_pct: float = 0.0
        self.snapback_rate_x_pct: float = 0.0
        self.snapback_rate_y_pct: float = 0.0
        self.peak_snapback_pct: float = 0.0
        self.peak_snapback_x_pct: float = 0.0
        self.peak_snapback_y_pct: float = 0.0
        self.snapback_events: List[SnapbackEvent] = []

        # ADC Quantization & Resolution measurement (discrete buffer in Stage 0)
        self._prev_raw_x: Optional[int] = None
        self._prev_raw_y: Optional[int] = None
        self._adc_raw_buffer_x = collections.deque(maxlen=120)
        self._adc_raw_buffer_y = collections.deque(maxlen=120)
        self._adc_sample_counter: int = 0
        self.adc_step_x: int = 0
        self.adc_step_y: int = 0
        self.adc_levels_x: int = 0
        self.adc_levels_y: int = 0
        self.adc_bits_x: float = 0.0
        self.adc_bits_y: float = 0.0
        self.adc_step: int = 0
        self.adc_levels: int = 0
        self.adc_bits: float = 0.0

    def reset_stage(self, stage: int):
        """Resets metrics strictly for a single test stage (0..4) without disturbing other stages."""
        if stage == 0:
            self._prev_raw_x = None
            self._prev_raw_y = None
            self._adc_raw_buffer_x.clear()
            self._adc_raw_buffer_y.clear()
            self._adc_sample_counter = 0
            self.adc_step_x = 0
            self.adc_step_y = 0
            self.adc_levels_x = 0
            self.adc_levels_y = 0
            self.adc_bits_x = 0.0
            self.adc_bits_y = 0.0
            self.adc_step = 0
            self.adc_levels = 0
            self.adc_bits = 0.0
            self._passive_center_samples.clear()
            self._exact_zero_hits = 0
            self._inner_micro_hits = 0
        elif stage == 1:
            self.center_drift_pct = 0.0
            self.center_drift_x_pct = 0.0
            self.center_drift_y_pct = 0.0
            self.center_samples.clear()
            self.center_mean_x_pct = 0.0
            self.center_mean_y_pct = 0.0
            self.center_zone_radius_pct = 0.0
            self.center_min_x_pct = 0.0
            self.center_max_x_pct = 0.0
            self.center_min_y_pct = 0.0
            self.center_max_y_pct = 0.0
            self.center_phase = "wait"
            self.center_progress_pct = 0.0
            self._center_settle_start_ts = None
            self._center_measure_start_ts = None
            self._center_last_ts = None
            self._wall_tick_ts = None
            self.center_tested = False
        elif stage == 2:
            self.boundary_points.clear()
            self._outer_envelope.clear()
            self._outer_points.clear()
            self.circularity_error_pct = 0.0
            self.max_radial_reach = 0.0
            self.gate_shape_detected = "Круглый (с безелем)"
            self.circularity_tested = False
        elif stage == 3:
            self._target_samples.clear()
            self.held_jitter_x = 0.0
            self.held_jitter_y = 0.0
            self.peak_jitter_x_pct = 0.0
            self.peak_jitter_y_pct = 0.0
            self.peak_jitter_pct = 0.0
            self.is_inside_target = False
            self.jitter_tested = False
        elif stage == 4:
            self.total_flicks = 0
            self.total_flicks_x = 0
            self.total_flicks_y = 0
            self.snapback_flicks = 0
            self.snapback_flicks_x = 0
            self.snapback_flicks_y = 0
            self.snapback_rate_pct = 0.0
            self.snapback_rate_x_pct = 0.0
            self.snapback_rate_y_pct = 0.0
            self.peak_snapback_pct = 0.0
            self.peak_snapback_x_pct = 0.0
            self.peak_snapback_y_pct = 0.0
            self.snapback_events.clear()
            self.last_flick_waveform.clear()
            self._tracking_release = False
            self._release_max_overshoot = 0.0
            self.snapback_tested = False

    def reset(self):
        """Resets all metrics and trajectory buffers."""
        for st in range(5):
            self.reset_stage(st)
        self._history.clear()
        self._had_deflection = False

    def _process_stage1_event(self, timestamp: float, r_curr: float, step_r: float):
        """Excludes deflection/return transients and waits for stick stabilization before sampling zero zone."""
        self._center_last_ts = timestamp

        if self.center_phase == "done" or self.center_tested:
            # Only start a fresh measurement if user explicitly deflects the stick again
            if r_curr >= 0.30:
                self.reset_stage(1)
                self._center_last_ts = timestamp
            return

        if r_curr >= self.CENTER_RADIUS_LIMIT or step_r > self.CENTER_MAX_SPEED_STEP:
            # Stick is still moving or deflected: discard any transient readings
            self.center_phase = "wait"
            self.center_progress_pct = 0.0
            self._center_settle_start_ts = None
            self._center_measure_start_ts = None
            self.center_samples.clear()
            return

        self._advance_stage1_clock(timestamp, record_sample=True)

    def _advance_stage1_clock(self, now_ts: float, record_sample: bool = True):
        """Advances Stage 1 settling -> 2.0s zero-zone measurement -> completion."""
        if self.center_phase == "wait":
            self._center_settle_start_ts = now_ts
            self.center_phase = "settling"
            return

        if self.center_phase == "settling":
            if self._center_settle_start_ts is None:
                self._center_settle_start_ts = now_ts
                return
            if (now_ts - self._center_settle_start_ts) >= self.CENTER_SETTLE_SEC:
                self.center_samples.clear()
                self._center_measure_start_ts = now_ts
                self.center_phase = "measuring"
                self.center_progress_pct = 0.0
                if record_sample:
                    self.center_samples.append((self.curr_x, self.curr_y))
                    self._update_center_zone_stats(self.center_samples)
            return

        if self.center_phase == "measuring":
            if self._center_measure_start_ts is None:
                self._center_measure_start_ts = now_ts
            elapsed = max(0.0, now_ts - self._center_measure_start_ts)
            if record_sample:
                self.center_samples.append((self.curr_x, self.curr_y))
            self._update_center_zone_stats(self.center_samples)
            self.center_drift_pct = math.hypot(self.center_mean_x_pct, self.center_mean_y_pct)
            self.center_drift_x_pct = abs(self.center_mean_x_pct)
            self.center_drift_y_pct = abs(self.center_mean_y_pct)
            self.center_progress_pct = min(100.0, (elapsed / self.CENTER_MEASURE_SEC) * 100.0)
            if elapsed >= self.CENTER_MEASURE_SEC:
                self.center_phase = "done"
                self.center_progress_pct = 100.0
                self.center_tested = True

    def tick_center_measurement(self, wall_now: float):
        """
        Called from the UI timer (60 FPS) so completely silent sticks (zero evdev events while still)
        also settle and sample their resting zero zone over the full CENTER_MEASURE_SEC window.
        """
        if self.active_stage != 1 or self.center_tested or self.center_phase == "done":
            self._wall_tick_ts = None
            return

        r_curr = math.hypot(self.curr_x, self.curr_y)
        if r_curr >= self.CENTER_RADIUS_LIMIT:
            self._wall_tick_ts = wall_now
            return

        if self._wall_tick_ts is None:
            self._wall_tick_ts = wall_now
            if self._center_last_ts is None:
                self._center_last_ts = wall_now
            if self.center_phase == "wait":
                self._advance_stage1_clock(self._center_last_ts, record_sample=False)
            return

        dt = max(0.0, min(0.25, wall_now - self._wall_tick_ts))
        self._wall_tick_ts = wall_now
        if self._center_last_ts is None:
            self._center_last_ts = wall_now
        self._center_last_ts += dt
        self._advance_stage1_clock(self._center_last_ts, record_sample=(dt >= 0.005))

    def clear_target_samples(self):
        """Clears target samples when entering/leaving a target circle."""
        self._target_samples.clear()
        self.held_jitter_x = 0.0
        self.held_jitter_y = 0.0

    def clear_circularity_track(self):
        """Clears circularity boundary track and outer envelope for a fresh run."""
        self.boundary_points.clear()
        self._outer_envelope.clear()
        self._outer_points.clear()
        self.circularity_error_pct = 0.0
        self.circularity_tested = False
        self.gate_shape_detected = "Круглый (с безелем)"

    def set_raw_ranges(self, min_x: int, max_x: int, min_y: int, max_y: int):
        """Configures physical raw ranges for accurate axis normalization (e.g. 0..255 or -32768..32767)."""
        self.raw_min_x = min_x
        self.raw_max_x = max_x
        self.raw_min_y = min_y
        self.raw_max_y = max_y

    def update_axis(self, axis_code: int, raw_value: int, timestamp: float, is_x: bool):
        """Updates X or Y coordinate and runs stage-gated diagnostics."""
        if is_x:
            self.curr_raw_x = raw_value
            # ADC estimation is strictly gated to Stage 0 (Free mode) with zero overhead in other stages!
            if self.active_stage == 0:
                self._collect_adc_buffer(raw_value, is_x=True)
            self._prev_raw_x = raw_value

            span = max(1, self.raw_max_x - self.raw_min_x)
            center = (self.raw_max_x + self.raw_min_x) / 2.0
            self.curr_x = (raw_value - center) / (span / 2.0)
            self.curr_x = max(-1.0, min(1.0, self.curr_x))
        else:
            self.curr_raw_y = raw_value
            # ADC estimation is strictly gated to Stage 0 (Free mode) with zero overhead in other stages!
            if self.active_stage == 0:
                self._collect_adc_buffer(raw_value, is_x=False)
            self._prev_raw_y = raw_value

            span = max(1, self.raw_max_y - self.raw_min_y)
            center = (self.raw_max_y + self.raw_min_y) / 2.0
            # Invert Y so Up is +1.0, Down is -1.0
            self.curr_y = -((raw_value - center) / (span / 2.0))
            self.curr_y = max(-1.0, min(1.0, self.curr_y))

        self._history.append((timestamp, self.curr_x, self.curr_y))

        r_curr = math.hypot(self.curr_x, self.curr_y)
        if self._center_prev_x is None or self._center_prev_y is None:
            step_r = 0.0
        else:
            step_r = math.hypot(self.curr_x - self._center_prev_x, self.curr_y - self._center_prev_y)
        self._center_prev_x = self.curr_x
        self._center_prev_y = self.curr_y

        if r_curr >= 0.30:
            self._had_deflection = True
        if abs(self.curr_x) <= 0.0045 and abs(self.curr_y) <= 0.0045:
            self._exact_zero_hits += 1
        elif 0.005 < r_curr < 0.035:
            self._inner_micro_hits += 1

        if self._last_motion_ts is None:
            self._last_motion_ts = timestamp
        if r_curr >= self.CENTER_RADIUS_LIMIT or step_r > self.CENTER_MAX_SPEED_STEP:
            self._last_motion_ts = timestamp
        elif (
            r_curr < 0.20
            and not self._tracking_release
            and (timestamp - self._last_motion_ts) >= self.CENTER_SETTLE_SEC
        ):
            self._passive_center_samples.append((self.curr_x, self.curr_y))

        # Always track release waveform for bottom oscilloscope
        self._track_waveform_and_snapback(timestamp)

        # STAGE-GATED ANALYTICS:
        if self.active_stage == 1:
            # Stage 1: Settling + Extended Resting Zero-Zone Capture
            self._process_stage1_event(timestamp, r_curr, step_r)

        elif self.active_stage == 2:
            # Stage 2: Circularity 360°
            self._analyze_circularity(self.curr_x, self.curr_y)

        elif self.active_stage == 3:
            # Stage 3: Jitter in target zones per axis
            if self.is_inside_target:
                self._record_target_jitter_sample(self.curr_x, self.curr_y)

    def _collect_adc_buffer(self, raw_value: int, is_x: bool):
        """
        Gathers raw coordinate samples into discrete rolling buffers in Stage 0.
        Analysis is performed discretely over the small buffer rather than continuously.
        """
        if is_x:
            self._adc_raw_buffer_x.append(raw_value)
        else:
            self._adc_raw_buffer_y.append(raw_value)

        self._adc_sample_counter += 1
        # Discretely evaluate buffer every 20 samples
        if self._adc_sample_counter % 20 == 0:
            self._analyze_adc_buffers()

    def _analyze_buffer_for_axis(self, span: int, raw_buf: collections.deque) -> Optional[Tuple[float, int, int]]:
        """
        Robustly extracts the physical hardware ADC step from raw coordinate stream.
        1. Stationary Deadband: If the stick is held still or resting (span < 120),
           returns None to prevent capturing smoothed wiper/thermal sensor noise as 15-bit!
        2. High-speed cutoff: Rejects fast flick intervals (> 250 units/sample).
        3. Direct hardware quantum: Detects unsmoothed steps (multiples of 8, 16, 32, 64...).
        4. Transition jerk peaks: Under firmware EMA/IIR filtering, isolates the acceleration
           spikes occurring at each physical raw quantum conversion (+16 for 12-bit, +64 for 10-bit),
           yielding the exact hardware step completely independent of hand velocity!
        5. Fine ADC (13..16 bit): Requires wide physical travel (span >= 800) with >= 20 unique levels.
        """
        if len(raw_buf) < 15:
            return None

        samples = list(raw_buf)
        total_range = max(samples) - min(samples)

        # Native 8-bit controllers (e.g. 0..255 on Switch or DirectInput)
        if span <= 256:
            if total_range >= 15:
                return 8.0, 1, 256
            return None

        # Stationary rejection: stationary wiper noise has peak-to-peak < 120 (out of 65535)
        if total_range < 120:
            return None

        diffs = [samples[i] - samples[i-1] for i in range(1, len(samples))]
        mean_speed = sum(abs(d) for d in diffs) / len(diffs)
        if mean_speed > 250.0:
            # Too fast for micro-quantization
            return None

        # Check 1: Direct unsmoothed hardware ADC steps
        non_zero_d = [abs(d) for d in diffs if d != 0]
        if len(non_zero_d) >= 6:
            counts = Counter(non_zero_d)
            c_step, c_count = counts.most_common(1)[0]
            if c_step >= 8 and (c_count / len(non_zero_d)) >= 0.35:
                cand_q = [8, 16, 32, 64, 128, 256]
                best_q = min(cand_q, key=lambda q: abs(q - c_step))
                if abs(best_q - c_step) <= max(1, round(best_q * 0.15)):
                    levels = max(1, round((span + 1) / best_q))
                    return float(round(math.log2(levels), 1)), best_q, levels

        # Check 2: Transition jerk peaks under firmware low-pass (EMA) filtering
        pos_peaks = []
        for i in range(1, len(diffs) - 1):
            if diffs[i] >= 2 and diffs[i] > diffs[i-1] and diffs[i] >= diffs[i+1]:
                pos_peaks.append(i)

        neg_peaks = []
        for i in range(1, len(diffs) - 1):
            if diffs[i] <= -2 and diffs[i] < diffs[i-1] and diffs[i] <= diffs[i+1]:
                neg_peaks.append(i)

        peak_diffs = []
        if len(pos_peaks) >= 2:
            for j in range(1, len(pos_peaks)):
                d_pos = abs(samples[pos_peaks[j]] - samples[pos_peaks[j-1]])
                if 6 <= d_pos <= 256:
                    peak_diffs.append(d_pos)
        if len(neg_peaks) >= 2:
            for j in range(1, len(neg_peaks)):
                d_neg = abs(samples[neg_peaks[j]] - samples[neg_peaks[j-1]])
                if 6 <= d_neg <= 256:
                    peak_diffs.append(d_neg)

        if len(peak_diffs) >= 3:
            sorted_p = sorted(peak_diffs)
            med = sorted_p[len(sorted_p) // 2]
            cand_q = [8, 16, 32, 64, 128, 256]
            best_q = min(cand_q, key=lambda q: abs(q - med))
            if abs(best_q - med) <= best_q * 0.40:
                levels = max(1, round((span + 1) / best_q))
                return float(round(math.log2(levels), 1)), best_q, levels

        # Check 3: Genuine fine ADC (13..16 bit) only on wide physical movement
        unique_vals = set(samples)
        if total_range >= 800 and len(unique_vals) >= 20:
            s_vals = sorted(unique_vals)
            u_diffs = [s_vals[i] - s_vals[i-1] for i in range(1, len(s_vals)) if 1 <= (s_vals[i] - s_vals[i-1]) <= 64]
            if len(u_diffs) >= 10:
                sorted_u = sorted(u_diffs)
                med_u = sorted_u[len(sorted_u) // 2]
                for b in [16, 15, 14, 13]:
                    q = max(1, round((span + 1) / (2 ** b)))
                    if abs(med_u - q) <= max(1, round(q * 0.35)):
                        levels = 2 ** b
                        return float(b), q, levels

        return None

    def _analyze_adc_buffers(self, flush_in_flight: bool = False):
        """Updates adc_bits, adc_step, and adc_levels from discrete buffers."""
        span_x = max(1, self.raw_max_x - self.raw_min_x)
        span_y = max(1, self.raw_max_y - self.raw_min_y)

        res_x = self._analyze_buffer_for_axis(span_x, self._adc_raw_buffer_x)
        res_y = self._analyze_buffer_for_axis(span_y, self._adc_raw_buffer_y)

        if res_x is not None:
            self.adc_bits_x, self.adc_step_x, self.adc_levels_x = res_x
        if res_y is not None:
            self.adc_bits_y, self.adc_step_y, self.adc_levels_y = res_y

        if self.adc_bits_x > 0 and self.adc_bits_y > 0:
            self.adc_bits = max(self.adc_bits_x, self.adc_bits_y)
            self.adc_step = min(self.adc_step_x, self.adc_step_y)
            self.adc_levels = max(self.adc_levels_x, self.adc_levels_y)
        elif self.adc_bits_x > 0:
            self.adc_bits = self.adc_bits_x
            self.adc_step = self.adc_step_x
            self.adc_levels = self.adc_levels_x
        elif self.adc_bits_y > 0:
            self.adc_bits = self.adc_bits_y
            self.adc_step = self.adc_step_y
            self.adc_levels = self.adc_levels_y

    def _analyze_circularity(self, x: float, y: float):
        """
        Only runs during Stage 2: captures the outer physical gate perimeter and computes circularity error.
        Uses 72 angular bins (5° each) tracking the maximum radial deflection reached in each sector.
        This fundamentally excludes lead-in (moving stick from center to rim) and lead-out (releasing back to center)
        distortions, calculating the pure geometry of the outer gate without false errors!
        Also detects whether the gate is Circular (bezel) or Square (unbezeled/raw).
        """
        r = math.hypot(x, y)
        if r > self.max_radial_reach:
            self.max_radial_reach = r

        if r >= 0.50:
            angle = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
            bin_idx = int(angle // 5.0)  # 72 bins of 5 degrees each (0..71)

            # Store the outermost reached coordinate in this sector
            prev_max = self._outer_envelope.get(bin_idx, 0.0)
            if r > prev_max:
                self._outer_envelope[bin_idx] = r
                self._outer_points[bin_idx] = (x, y)
                self._rebuild_perimeter_track()

            if len(self._outer_envelope) >= 12:
                # Calculate deviation of outer envelope from ideal circle (r = 1.0)
                deviations = [abs(r_val - 1.0) for r_val in self._outer_envelope.values()]
                self.circularity_error_pct = (sum(deviations) / len(deviations)) * 100.0
                self.circularity_tested = True

                # Gate shape classification:
                # In square gates, corners at 45°, 135°, 225°, 315° (bins 9, 27, 45, 63)
                # overshoot up to sqrt(2) ≈ 1.41 (+41.4%)
                diag_bins = [9, 27, 45, 63]
                diag_reaches = [self._outer_envelope.get(b, 0.0) for b in diag_bins]
                max_diag = max(diag_reaches) if diag_reaches else 0.0
                if max_diag >= 1.22 and self.circularity_error_pct >= 10.0:
                    self.gate_shape_detected = "Квадратный (без безеля)"
                elif max(self._outer_envelope.values(), default=0.0) <= 1.15:
                    self.gate_shape_detected = "Круглый (с безелем)"
                else:
                    self.gate_shape_detected = "Нестандартный"

    def _rebuild_perimeter_track(self):
        """
        Reconstructs boundary_points strictly from the outer envelope points.
        Builds smooth continuous perimeter segments along the physical rim without
        spurious radial lines to/from the center.
        """
        if not self._outer_points:
            self.boundary_points = []
            return

        visited = sorted(self._outer_points.keys())
        total_bins = 72

        if len(visited) == total_bins:
            # Closed 360° ring
            pts = [self._outer_points[b] for b in range(total_bins)]
            pts.append(self._outer_points[0])
            self.boundary_points = pts
            return

        # Partial arc: find start bin preceded by an unvisited gap
        start_bin = visited[0]
        for b in visited:
            prev_b = (b - 1) % total_bins
            if prev_b not in self._outer_points:
                start_bin = b
                break

        idx = start_bin
        ordered_pts = []
        visited_set = set()

        for _ in range(total_bins):
            if idx in self._outer_points and idx not in visited_set:
                ordered_pts.append(self._outer_points[idx])
                visited_set.add(idx)
                next_idx = (idx + 1) % total_bins
                if next_idx not in self._outer_points:
                    ordered_pts.append((float('nan'), float('nan')))
            idx = (idx + 1) % total_bins

        self.boundary_points = ordered_pts

    def get_circularity_coverage_pct(self) -> float:
        """Returns 0..100% of 360° perimeter covered."""
        return min(100.0, (len(self._outer_envelope) / 72.0) * 100.0)

    def _record_target_jitter_sample(self, x: float, y: float):
        """
        Only runs during Stage 3 when inside a target circle.
        Uses first-order successive differences (delta_x = x[i+1] - x[i]) to extract
        pure high-frequency sensor/ADC noise while eliminating slow hand drift!
        For white noise: sigma_noise = std(delta) / sqrt(2).
        """
        self._target_samples.append((x, y))
        if len(self._target_samples) >= 12:
            recent = self._target_samples[-40:]
            diffs_x = [recent[i + 1][0] - recent[i][0] for i in range(len(recent) - 1)]
            diffs_y = [recent[i + 1][1] - recent[i][1] for i in range(len(recent) - 1)]

            # Filter out intentional gross manual motion jumps (> 0.05 per frame is stick movement)
            valid_dx = [d for d in diffs_x if abs(d) < 0.05]
            valid_dy = [d for d in diffs_y if abs(d) < 0.05]

            if len(valid_dx) >= 8:
                var_dx = sum(d ** 2 for d in valid_dx) / len(valid_dx)
                self.held_jitter_x = math.sqrt(var_dx / 2.0) * 100.0
                if self.held_jitter_x > self.peak_jitter_x_pct:
                    self.peak_jitter_x_pct = self.held_jitter_x

            if len(valid_dy) >= 8:
                var_dy = sum(d ** 2 for d in valid_dy) / len(valid_dy)
                self.held_jitter_y = math.sqrt(var_dy / 2.0) * 100.0
                if self.held_jitter_y > self.peak_jitter_y_pct:
                    self.peak_jitter_y_pct = self.held_jitter_y

            total_jitter = math.hypot(self.held_jitter_x, self.held_jitter_y)
            if total_jitter > self.peak_jitter_pct:
                self.peak_jitter_pct = total_jitter

            self.jitter_tested = True

    def _track_waveform_and_snapback(self, timestamp: float):
        """
        Tracks release dynamics for the bottom oscilloscope and evaluates snapback probability.
        A complete flick is measured across the full release window (~65 ms), capturing the
        true maximum overshoot peak, total flick count, and snapback probability (%).
        """
        r = math.hypot(self.curr_x, self.curr_y)

        # 1. Arming state: stick deflected to the edge
        if not self._tracking_release:
            if r >= 0.65:
                self._release_start_time = timestamp
                self._release_start_x = self.curr_x
                self._release_start_y = self.curr_y
                self._release_max_overshoot = 0.0
                self._release_overshoot_axis = "X" if abs(self.curr_x) >= abs(self.curr_y) else "Y"
                self._release_raw_history = [(timestamp, self.curr_x, self.curr_y)]
                self._tracking_release = True
        else:
            # 2. In release motion
            self._release_raw_history.append((timestamp, self.curr_x, self.curr_y))
            dt_release_ms = (timestamp - self._release_start_time) * 1000.0

            # If user is simply holding the stick at the rim (r stays >= 0.60):
            # Shift start time continuously until the stick is actually released!
            if r >= 0.60 and dt_release_ms > 30.0:
                self._release_start_time = timestamp
                self._release_start_x = self.curr_x
                self._release_start_y = self.curr_y
                self._release_max_overshoot = 0.0
                self._release_overshoot_axis = "X" if abs(self.curr_x) >= abs(self.curr_y) else "Y"
                self._release_raw_history = [(timestamp, self.curr_x, self.curr_y)]
                return

            # Check for overshoot in the opposite half-plane
            dot_prod = (self.curr_x * self._release_start_x) + (self.curr_y * self._release_start_y)
            primary_x = (abs(self._release_start_x) >= abs(self._release_start_y))

            if dot_prod < -0.01:
                opp_mag = abs(self.curr_x) if primary_x else abs(self.curr_y)
                if opp_mag > self._release_max_overshoot:
                    self._release_max_overshoot = opp_mag
                    self._release_overshoot_axis = "X" if primary_x else "Y"

            # 3. Completion of the flick (window reaches 65 ms or stick settled at center)
            settled_at_center = (r < 0.10 and dt_release_ms >= 15.0)
            if dt_release_ms >= 65.0 or settled_at_center:
                t0 = self._release_raw_history[0][0]
                valid_pts = [p for p in self._release_raw_history if (p[0] - t0) * 1000.0 <= 70.0]
                rel_waveform = []
                for t_ev, x_val, y_val in valid_pts:
                    rel_ms = (t_ev - t0) * 1000.0
                    val = x_val if primary_x else y_val
                    rel_waveform.append((rel_ms, val))

                self.last_flick_waveform = rel_waveform
                self.last_flick_axis = "X" if primary_x else "Y"

                # If in Stage 4: evaluate flick series and snapback probability
                if self.active_stage == 4:
                    self.snapback_tested = True
                    overshoot_pct = self._release_max_overshoot * 100.0
                    has_snap = (self._release_max_overshoot > 0.06)

                    if primary_x:
                        self.total_flicks_x += 1
                        if overshoot_pct > self.peak_snapback_x_pct:
                            self.peak_snapback_x_pct = overshoot_pct
                        if has_snap:
                            self.snapback_flicks_x += 1
                        self.snapback_rate_x_pct = (self.snapback_flicks_x / self.total_flicks_x) * 100.0
                    else:
                        self.total_flicks_y += 1
                        if overshoot_pct > self.peak_snapback_y_pct:
                            self.peak_snapback_y_pct = overshoot_pct
                        if has_snap:
                            self.snapback_flicks_y += 1
                        self.snapback_rate_y_pct = (self.snapback_flicks_y / self.total_flicks_y) * 100.0

                    self.total_flicks = self.total_flicks_x + self.total_flicks_y
                    self.snapback_flicks = self.snapback_flicks_x + self.snapback_flicks_y
                    self.snapback_rate_pct = (self.snapback_flicks / self.total_flicks) * 100.0
                    self.peak_snapback_pct = max(self.peak_snapback_x_pct, self.peak_snapback_y_pct)

                    # Snapback occurs if overshoot exceeds 6.0% (6..18% acceptable, >18% defect)
                    if has_snap:
                        axis_name = "X-Axis" if primary_x else "Y-Axis"
                        event = SnapbackEvent(
                            timestamp=timestamp,
                            axis_name=axis_name,
                            release_from=math.hypot(self._release_start_x, self._release_start_y),
                            overshoot_peak=self._release_max_overshoot,
                            return_duration_ms=dt_release_ms,
                            waveform=rel_waveform
                        )
                        self.snapback_events.append(event)

                self._tracking_release = False

    def _update_center_zone_stats(self, samples: collections.deque):
        """Computes centroid, bounds, and spread radius (%) of resting zero cluster."""
        if not samples:
            return
        xs_pct = [p[0] * 100.0 for p in samples]
        ys_pct = [p[1] * 100.0 for p in samples]
        mx = sum(xs_pct) / len(xs_pct)
        my = sum(ys_pct) / len(ys_pct)
        self.center_mean_x_pct = mx
        self.center_mean_y_pct = my
        self.center_min_x_pct = min(xs_pct)
        self.center_max_x_pct = max(xs_pct)
        self.center_min_y_pct = min(ys_pct)
        self.center_max_y_pct = max(ys_pct)
        self.center_zone_radius_pct = max(
            math.hypot(px - mx, py - my) for px, py in zip(xs_pct, ys_pct)
        )

    def detect_anomalies(self) -> Dict[str, bool]:
        """
        Detects firmware/hardware stick anomalies:
        - exact_zero: stick returns/snaps cleanly to 0.0 without micro-noise (software deadzone/rounding)
        - exact_circle: circularity error < 1.5% across >=50% perimeter (software bezel clamping)
        - square_gate: diagonal reach ~1.41 / sqrt(2) (no physical bezel / square window)
        """
        exact_zero = bool(
            self._had_deflection
            and self._inner_micro_hits == 0
            and (
                (self.center_tested and self.center_drift_pct <= 0.45 and self._exact_zero_hits >= 5)
                or self._exact_zero_hits >= 20
            )
        )
        exact_circle = bool(
            self.circularity_tested
            and len(self._outer_envelope) >= 36
            and self.circularity_error_pct < 1.6
            and max(self._outer_envelope.values(), default=0.0) <= 1.06
        )
        square_gate = bool(
            self.circularity_tested
            and (
                max(self._outer_envelope.values(), default=0.0) >= 1.25
                or "квадрат" in self.gate_shape_detected.lower()
            )
        )
        return {
            "exact_zero": exact_zero,
            "exact_circle": exact_circle,
            "square_gate": square_gate,
        }

    def get_summary(self) -> Dict:
        snapback_count = len(self.snapback_events)
        max_snapback_pct = self.peak_snapback_pct
        max_snap_x = self.peak_snapback_x_pct
        max_snap_y = self.peak_snapback_y_pct

        # Grading: <= 6% good, <= 18% acceptable, > 18% defect
        if self.snapback_tested and max_snapback_pct > 18.0:
            snapback_grade = "DEFECT"
        elif self.snapback_tested and max_snapback_pct > 6.0:
            snapback_grade = "ACCEPTABLE"
        else:
            snapback_grade = "GOOD"

        status = "PASS"
        issues = []
        anomalies_map = self.detect_anomalies()
        if self.circularity_tested and self.circularity_error_pct > 8.0 and not anomalies_map["square_gate"]:
            status = "WARNING"
            issues.append(f"Повышенная ошибка геометрии ({self.circularity_error_pct:.1f}%)")
        if snapback_grade == "DEFECT":
            status = "FAIL_SNAPBACK"
            issues.append(f"Высокий отскок Snapback ({self.snapback_rate_pct:.0f}%, пик {max_snapback_pct:.1f}% > 18%)")
        elif snapback_grade == "ACCEPTABLE":
            if status == "PASS":
                status = "ACCEPTABLE"
        if self.jitter_tested and self.peak_jitter_pct > 2.0:
            status = "WARNING"
            issues.append(f"Повышенный джиттер ({self.peak_jitter_pct:.2f}%)")

        # Populate resting zone stats from passive center samples if Stage 1 wasn't explicitly run
        zone_samples = self.center_samples if self.center_samples else self._passive_center_samples
        if zone_samples and not self.center_samples:
            self._update_center_zone_stats(zone_samples)
            last_x, last_y = zone_samples[-1]
            if not self.center_tested:
                self.center_drift_pct = math.hypot(last_x, last_y) * 100.0
                self.center_drift_x_pct = abs(last_x) * 100.0
                self.center_drift_y_pct = abs(last_y) * 100.0

        # Downsample center points up to ~120 entries for lightweight PDF plotting
        samples_list = list(zone_samples)
        if len(samples_list) > 120:
            step = max(1, len(samples_list) // 120)
            samples_list = samples_list[::step]

        # Finalize any in-flight ADC calculations
        if self._adc_raw_buffer_x or self._adc_raw_buffer_y:
            self._analyze_adc_buffers(flush_in_flight=True)

        return {
            "name": self.name,
            "center_drift_pct": self.center_drift_pct,
            "center_drift_x_pct": self.center_drift_x_pct,
            "center_drift_y_pct": self.center_drift_y_pct,
            "center_mean_x_pct": self.center_mean_x_pct,
            "center_mean_y_pct": self.center_mean_y_pct,
            "center_min_x_pct": self.center_min_x_pct,
            "center_max_x_pct": self.center_max_x_pct,
            "center_min_y_pct": self.center_min_y_pct,
            "center_max_y_pct": self.center_max_y_pct,
            "center_zone_radius_pct": self.center_zone_radius_pct,
            "center_samples": samples_list,
            "center_tested": self.center_tested or bool(zone_samples),
            "boundary_points": list(self.boundary_points),
            "anomaly_exact_zero": anomalies_map["exact_zero"],
            "anomaly_exact_circle": anomalies_map["exact_circle"],
            "anomaly_square_gate": anomalies_map["square_gate"],
            "anomalies": [k for k, v in anomalies_map.items() if v],
            "snapback_grade": snapback_grade,
            "circularity_error_pct": self.circularity_error_pct,
            "circularity_tested": self.circularity_tested,
            "gate_shape": self.gate_shape_detected,
            "max_reach": self.max_radial_reach,
            "peak_jitter_pct": self.peak_jitter_pct,
            "peak_jitter_x_pct": self.peak_jitter_x_pct,
            "peak_jitter_y_pct": self.peak_jitter_y_pct,
            "jitter_tested": self.jitter_tested,
            "total_flicks": self.total_flicks,
            "total_flicks_x": self.total_flicks_x,
            "total_flicks_y": self.total_flicks_y,
            "snapback_flicks": self.snapback_flicks,
            "snapback_flicks_x": self.snapback_flicks_x,
            "snapback_flicks_y": self.snapback_flicks_y,
            "snapback_rate_pct": self.snapback_rate_pct,
            "snapback_rate_x_pct": self.snapback_rate_x_pct,
            "snapback_rate_y_pct": self.snapback_rate_y_pct,
            "snapback_count": snapback_count,
            "max_snapback_overshoot_pct": max_snapback_pct,
            "max_snapback_x_pct": max_snap_x,
            "max_snapback_y_pct": max_snap_y,
            "snapback_tested": self.snapback_tested,
            "adc_bits": self.adc_bits,
            "adc_step": self.adc_step,
            "adc_levels": self.adc_levels,
            "adc_bits_x": self.adc_bits_x,
            "adc_step_x": self.adc_step_x,
            "adc_levels_x": self.adc_levels_x,
            "adc_bits_y": self.adc_bits_y,
            "adc_step_y": self.adc_step_y,
            "adc_levels_y": self.adc_levels_y,
            "status": status,
            "issues": issues
        }
