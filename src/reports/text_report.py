"""
Diagnostic Text Report Generator
Generates a structured plain-text report of gamepad health and test findings.
Supports bilingual Russian (RU) and English (EN) generation.
"""

import time
from typing import Dict, Any, Optional
from ..analysis.authenticity import analyze_authenticity
from .anomaly_summary import format_zero_zone, describe_stick_anomalies, stick_status_tier

try:
    from ..i18n import i18n
except Exception:
    i18n = None


def generate_text_report(device_info: Dict[str, Any],
                         polling_data: Dict[str, Any],
                         buttons_data: Dict[str, Any],
                         left_stick: Dict[str, Any],
                         right_stick: Dict[str, Any],
                         triggers_data: Dict[str, Any],
                         lang: Optional[str] = None) -> str:
    """Generates a complete diagnostic report in human-readable plain text format in RU or EN."""
    if lang is None and i18n is not None:
        lang = i18n.current_lang
    is_en = (str(lang).upper() == "EN")

    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    # Authenticity & hardware profile analysis
    auth = analyze_authenticity(device_info, left_stick, right_stick, triggers_data, lang=lang)

    # Global status calculation
    issues = []
    ls_tier = stick_status_tier(left_stick)
    rs_tier = stick_status_tier(right_stick)
    if is_en:
        if buttons_data.get("status") != "PASS":
            issues.append(f"Contact chatter: detected {buttons_data.get('total_chatter_events', 0)} events (< 15 ms)")
        if ls_tier == "DEFECT":
            issues.extend([f"Left stick: {iss}" for iss in left_stick.get("issues", [])])
        if rs_tier == "DEFECT":
            issues.extend([f"Right stick: {iss}" for iss in right_stick.get("issues", [])])
        if polling_data.get("status") != "PASS":
            issues.append("Unstable bus polling rate")
        if auth.is_replica:
            issues.append(f"Incomplete platform hardware implementation ({auth.verdict})")

        global_verdict = "✅ ALL TESTS PASSED (NORMAL)" if not issues else "⚠️ DEFECTS / ANOMALIES DETECTED"
    else:
        if buttons_data.get("status") != "PASS":
            issues.append(f"Дребезг контактов: обнаружено {buttons_data.get('total_chatter_events', 0)} событий (< 15 мс)")
        if ls_tier == "DEFECT":
            issues.extend([f"Левый стик: {iss}" for iss in left_stick.get("issues", [])])
        if rs_tier == "DEFECT":
            issues.extend([f"Правый стик: {iss}" for iss in right_stick.get("issues", [])])
        if polling_data.get("status") != "PASS":
            issues.append("Нестабильная частота опроса шины")
        if auth.is_replica:
            issues.append(f"Неполная аппаратная реализация платформы ({auth.verdict})")

        global_verdict = "✅ ВСЕ ТЕСТЫ ПРОЙДЕНЫ (НОРМА)" if not issues else "⚠️ ОБНАРУЖЕНЫ ДЕФЕКТЫ / ОТКЛОНЕНИЯ"

    ls_zero_str = format_zero_zone(left_stick, is_en)
    rs_zero_str = format_zero_zone(right_stick, is_en)
    anomalies_lines = (
        describe_stick_anomalies(left_stick, "LS" if is_en else "ЛС", is_en)
        + describe_stick_anomalies(right_stick, "RS" if is_en else "ПС", is_en)
    )

    ls_gate = left_stick.get('gate_shape', '')
    is_ls_no_bezel = ("без безеля" in ls_gate.lower() or "квадрат" in ls_gate.lower() or "no bezel" in ls_gate.lower() or "square" in ls_gate.lower())
    ls_bezel_tag = (" (no bezel)" if is_en else " (без безеля)") if is_ls_no_bezel else ""

    rs_gate = right_stick.get('gate_shape', '')
    is_rs_no_bezel = ("без безеля" in rs_gate.lower() or "квадрат" in rs_gate.lower() or "no bezel" in rs_gate.lower() or "square" in rs_gate.lower())
    rs_bezel_tag = (" (no bezel)" if is_en else " (без безеля)") if is_rs_no_bezel else ""

    if is_en:
        conn_str = 'Wireless (Bluetooth / RF)' if polling_data.get('is_wireless', False) else 'Wired USB (hardware frame drops excluded)'
        lines = [
            "=" * 70,
            "          GAMEPAD TECHNICAL CONDITION PASSPORT",
            "=" * 70,
            f"Inspection Date:     {now_str}",
            f"Device:              {device_info.get('name', 'Unknown')}",
            f"Identifier:          VID:0x{device_info.get('vid', 0):04X} PID:0x{device_info.get('pid', 0):04X}",
            f"Interface:           {device_info.get('event_path', 'N/A')}",
            f"Detected Layout:     {device_info.get('layout', 'Standard')}",
            "-" * 70,
            f"OVERALL VERDICT:     {global_verdict}",
            "-" * 70,
            "",
            "1. POLLING RATE AND BUS TIMING STABILITY",
            f"  - Bus Frequency:          {polling_data.get('current_hz', 0)} Hz (Nominal: {polling_data.get('nominal_target_hz', 0)} Hz)",
            f"  - Base Interval dt:       {polling_data.get('avg_interval_ms', 0)} ms (Range: min {polling_data.get('min_interval_ms', 0)} ms, max {polling_data.get('max_interval_ms', 0)} ms)",
            f"  - Hardware Jitter:        {polling_data.get('jitter_stddev_ms', 0)} ms (StdDev)",
            f"  - Connection Type:        {conn_str}",
            f"  - Packet Loss:            {polling_data.get('dropped_packets', 0)} (processed: {polling_data.get('total_packets', 0)}, kernel deduped: {polling_data.get('dedup_packets', 0)})",
            "",
            "2. BUTTONS AND CONTACT CHATTER (DEBOUNCE / CHATTER)",
            f"  - Buttons Tested:         {buttons_data.get('total_buttons_tested', 0)}",
            f"  - Chatter Events (<15ms): {buttons_data.get('total_chatter_events', 0)}",
        ]
        faulty = buttons_data.get("faulty_buttons", [])
        if faulty:
            lines.append(f"  - ⚠️ Chattering Buttons:  {', '.join(faulty)}")
        else:
            lines.append("  - Button Status:          OK (no false or repeated triggers detected)")

        lines.extend([
            "",
            "3. LEFT ANALOG STICK",
            f"  - Zero Drift Zone:        {ls_zero_str}",
            f"  - Circularity Error:      {left_stick.get('circularity_error_pct', 0):.2f}%{ls_bezel_tag} (tolerance < 8.0%)",
            f"  - Max Reach:              {left_stick.get('max_reach', 0):.3f}",
            f"  - Jitter / Noise:         holding: {left_stick.get('peak_jitter_pct', 0):.2f}%, in motion: {left_stick.get('motion_jitter_pct', 0):.2f}%",
            f"  - Snapback Axis X:        rate: {left_stick.get('snapback_rate_x_pct', 0):.0f}% ({left_stick.get('snapback_flicks_x', 0)} of {left_stick.get('total_flicks_x', 0)}), max overshoot: {left_stick.get('max_snapback_x_pct', 0):.1f}% (<=6% good, <=18% ok, >18% defect)",
            f"  - Snapback Axis Y:        rate: {left_stick.get('snapback_rate_y_pct', 0):.0f}% ({left_stick.get('snapback_flicks_y', 0)} of {left_stick.get('total_flicks_y', 0)}), max overshoot: {left_stick.get('max_snapback_y_pct', 0):.1f}% (<=6% good, <=18% ok, >18% defect)",
            "",
            "4. RIGHT ANALOG STICK",
            f"  - Zero Drift Zone:        {rs_zero_str}",
            f"  - Circularity Error:      {right_stick.get('circularity_error_pct', 0):.2f}%{rs_bezel_tag} (tolerance < 8.0%)",
            f"  - Max Reach:              {right_stick.get('max_reach', 0):.3f}",
            f"  - Jitter / Noise:         holding: {right_stick.get('peak_jitter_pct', 0):.2f}%, in motion: {right_stick.get('motion_jitter_pct', 0):.2f}%",
            f"  - Snapback Axis X:        rate: {right_stick.get('snapback_rate_x_pct', 0):.0f}% ({right_stick.get('snapback_flicks_x', 0)} of {right_stick.get('total_flicks_x', 0)}), max overshoot: {right_stick.get('max_snapback_x_pct', 0):.1f}% (<=6% good, <=18% ok, >18% defect)",
            f"  - Snapback Axis Y:        rate: {right_stick.get('snapback_rate_y_pct', 0):.0f}% ({right_stick.get('snapback_flicks_y', 0)} of {right_stick.get('total_flicks_y', 0)}), max overshoot: {right_stick.get('max_snapback_y_pct', 0):.1f}% (<=6% good, <=18% ok, >18% defect)",
            "",
            "5. ANALOG TRIGGERS",
        ])
        for name, tdata in triggers_data.items():
            lines.append(f"  - {name}: range 0..{tdata.get('raw_max', 255)} (current: {tdata.get('current_val_pct', 0):.1f}%)")

        lines.extend([
            "",
            "6. ESTIMATED ARCHITECTURE AND AUTHENTICITY",
            f"  - Stick ADC Resolution:       {auth.stick_adc_str}",
            f"  - Trigger ADC Resolution:     {auth.trigger_adc_str}",
            f"  - Platform Profile:           {auth.archetype}",
            f"  - Expected by Spec:           {auth.expected_spec}",
            f"  - Actually Detected:          {auth.actual_spec}",
            f"  - Authenticity Verdict:       {auth.verdict}",
            f"  - Expert Conclusion:          {auth.comment}",
            "",
            "7. ANOMALOUS BEHAVIOR & FIRMWARE SIGNATURES",
        ])
        if anomalies_lines:
            lines.extend([f"  * {a}" for a in anomalies_lines])
        else:
            lines.append("  - No behavioral anomalies detected (standard physical mechanics)")
        if issues:
            lines.extend([
                "",
                "8. DETECTED DEFECTS AND RECOMMENDATIONS:",
                *[f"  * {iss}" for iss in issues]
            ])
    else:
        conn_str = 'Беспроводное (Bluetooth / RF)' if polling_data.get('is_wireless', False) else 'Проводное USB (аппаратная потеря кадров исключена)'
        lines = [
            "=" * 70,
            "          ПАСПОРТ ТЕХНИЧЕСКОГО СОСТОЯНИЯ ГЕЙМПАДА",
            "=" * 70,
            f"Дата проверки:       {now_str}",
            f"Устройство:          {device_info.get('name', 'Unknown')}",
            f"Идентификатор:       VID:0x{device_info.get('vid', 0):04X} PID:0x{device_info.get('pid', 0):04X}",
            f"Интерфейс:           {device_info.get('event_path', 'N/A')}",
            f"Определенная схема:  {device_info.get('layout', 'Standard')}",
            "-" * 70,
            f"ИТОГОВОЕ ЗАКЛЮЧЕНИЕ: {global_verdict}",
            "-" * 70,
            "",
            "1. ЧАСТОТА ОПРОСА И СТАБИЛЬНОСТЬ ШИНЫ (POLLING RATE)",
            f"  - Частота шины (Hz):      {polling_data.get('current_hz', 0)} Гц (Номинал: {polling_data.get('nominal_target_hz', 0)} Гц)",
            f"  - Базовый интервал dt:    {polling_data.get('avg_interval_ms', 0)} мс (Разброс: min {polling_data.get('min_interval_ms', 0)} мс, max {polling_data.get('max_interval_ms', 0)} мс)",
            f"  - Аппаратный джиттер:     {polling_data.get('jitter_stddev_ms', 0)} мс (StdDev)",
            f"  - Тип соединения:         {conn_str}",
            f"  - Потери пакетов:         {polling_data.get('dropped_packets', 0)} (обработано событий: {polling_data.get('total_packets', 0)}, отсечено дублей ядра: {polling_data.get('dedup_packets', 0)})",
            "",
            "2. КНОПКИ И ДРЕБЕЗГ КОНТАКТОВ (DEBOUNCE / CHATTER)",
            f"  - Проверено кнопок:       {buttons_data.get('total_buttons_tested', 0)}",
            f"  - Событий дребезга (<15мс):{buttons_data.get('total_chatter_events', 0)}",
        ]
        faulty = buttons_data.get("faulty_buttons", [])
        if faulty:
            lines.append(f"  - ⚠️ Кнопки с дребезгом:   {', '.join(faulty)}")
        else:
            lines.append("  - Статус кнопок:          ОК (ложных срабатываний и дребезга не выявлено)")

        lines.extend([
            "",
            "3. ЛЕВЫЙ АНАЛОГОВЫЙ СТИК",
            f"  - Зона ухода нуля:        {ls_zero_str}",
            f"  - Ошибка геометрии:       {left_stick.get('circularity_error_pct', 0):.2f}%{ls_bezel_tag} (допуск < 8.0%)",
            f"  - Максимальный вылет:     {left_stick.get('max_reach', 0):.3f}",
            f"  - Джиттер / Шум:          удержание: {left_stick.get('peak_jitter_pct', 0):.2f}%, в движении: {left_stick.get('motion_jitter_pct', 0):.2f}%",
            f"  - Snapback по оси X:      вероятность: {left_stick.get('snapback_rate_x_pct', 0):.0f}% ({left_stick.get('snapback_flicks_x', 0)} из {left_stick.get('total_flicks_x', 0)}), макс. вылет: {left_stick.get('max_snapback_x_pct', 0):.1f}% (≤6% хорошо, ≤18% доп., >18% дефект)",
            f"  - Snapback по оси Y:      вероятность: {left_stick.get('snapback_rate_y_pct', 0):.0f}% ({left_stick.get('snapback_flicks_y', 0)} из {left_stick.get('total_flicks_y', 0)}), макс. вылет: {left_stick.get('max_snapback_y_pct', 0):.1f}% (≤6% хорошо, ≤18% доп., >18% дефект)",
            "",
            "4. ПРАВЫЙ АНАЛОГОВЫЙ СТИК",
            f"  - Зона ухода нуля:        {rs_zero_str}",
            f"  - Ошибка геометрии:       {right_stick.get('circularity_error_pct', 0):.2f}%{rs_bezel_tag} (допуск < 8.0%)",
            f"  - Максимальный вылет:     {right_stick.get('max_reach', 0):.3f}",
            f"  - Джиттер / Шум:          удержание: {right_stick.get('peak_jitter_pct', 0):.2f}%, в движении: {right_stick.get('motion_jitter_pct', 0):.2f}%",
            f"  - Snapback по оси X:      вероятность: {right_stick.get('snapback_rate_x_pct', 0):.0f}% ({right_stick.get('snapback_flicks_x', 0)} из {right_stick.get('total_flicks_x', 0)}), макс. вылет: {right_stick.get('max_snapback_x_pct', 0):.1f}% (≤6% хорошо, ≤18% доп., >18% дефект)",
            f"  - Snapback по оси Y:      вероятность: {right_stick.get('snapback_rate_y_pct', 0):.0f}% ({right_stick.get('snapback_flicks_y', 0)} из {right_stick.get('total_flicks_y', 0)}), макс. вылет: {right_stick.get('max_snapback_y_pct', 0):.1f}% (≤6% хорошо, ≤18% доп., >18% дефект)",
            "",
            "5. АНАЛОГОВЫЕ ТРИГГЕРЫ (КУРКИ)",
        ])
        for name, tdata in triggers_data.items():
            lines.append(f"  - {name}: ход 0..{tdata.get('raw_max', 255)} (текущее: {tdata.get('current_val_pct', 0):.1f}%)")

        lines.extend([
            "",
            "6. ПРЕДПОЛАГАЕМЫЕ ХАРАКТЕРИСТИКИ И ПОДЛИННОСТЬ УСТРОЙСТВА",
            f"  - Разрядность АЦП стиков:     {auth.stick_adc_str}",
            f"  - Разрядность АЦП триггеров:  {auth.trigger_adc_str}",
            f"  - Платформенный профиль:      {auth.archetype}",
            f"  - Ожидается по спецификации:  {auth.expected_spec}",
            f"  - Фактически обнаружено:      {auth.actual_spec}",
            f"  - Заключение о подлинности:   {auth.verdict}",
            f"  - Экспертный вывод:           {auth.comment}",
            "",
            "7. АНОМАЛЬНОЕ ПОВЕДЕНИЕ И ОСОБЕННОСТИ ПРОШИВКИ",
        ])
        if anomalies_lines:
            lines.extend([f"  * {a}" for a in anomalies_lines])
        else:
            lines.append("  - Аномалий поведения не выявлено (штатная физическая механика)")
        if issues:
            lines.extend([
                "",
                "8. ОБНАРУЖЕННЫЕ ПРОБЛЕМЫ И РЕКОМЕНДАЦИИ:",
                *[f"  * {iss}" for iss in issues]
            ])

    lines.append("\n" + "=" * 70 + "\n")
    return "\n".join(lines)
