"""
Diagnostic PDF Report Generator
Generates a styled single-page A4 PDF report using Qt's native QPdfWriter + QTextDocument
with full Cyrillic, Latin, and symbol Unicode support via system fonts.
Supports bilingual Russian (RU) and English (EN) generation.
"""

import os
import time
import math
import html
from typing import Dict, Any, Optional

from PySide6.QtGui import (
    QGuiApplication, QPdfWriter, QPageSize, QPageLayout, QTextDocument, QFont,
    QImage, QPainter, QPen, QBrush, QColor, QPainterPath
)
from PySide6.QtCore import QMarginsF, QSizeF, QUrl, QPointF, QRectF, Qt

from ..analysis.authenticity import analyze_authenticity
from .anomaly_summary import format_zero_zone, describe_stick_anomalies, stick_status_tier

try:
    from ..i18n import i18n
except Exception:
    i18n = None


_FALLBACK_QT_APP: Optional[QGuiApplication] = None
LAST_PDF_ERROR: str = ""


def get_last_pdf_error() -> str:
    """Returns the most recent PDF generation error message."""
    global LAST_PDF_ERROR
    return LAST_PDF_ERROR


def _ensure_qt_app():
    """Ensures a Qt application instance exists for QTextDocument font metrics."""
    global _FALLBACK_QT_APP
    if QGuiApplication.instance() is None:
        if (not os.environ.get("QT_QPA_PLATFORM")
                and not os.environ.get("DISPLAY")
                and not os.environ.get("WAYLAND_DISPLAY")):
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
        try:
            from PySide6.QtWidgets import QApplication
            _FALLBACK_QT_APP = QApplication([])
        except Exception:
            _FALLBACK_QT_APP = QGuiApplication([])


def _render_circularity_diagram(
    left_stick: Dict[str, Any],
    right_stick: Dict[str, Any],
    is_en: bool,
) -> QImage:
    """Renders side-by-side LS/RS circularity & bezel deviation mini-charts onto a QImage."""
    img_w, img_h = 540, 224
    img = QImage(img_w, img_h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))

    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)

    panels = [
        ("LS" if is_en else "ЛС (Левый)", left_stick, 4),
        ("RS" if is_en else "ПС (Правый)", right_stick, img_w // 2 + 4),
    ]
    panel_w = img_w // 2 - 8
    panel_h = img_h - 8

    for label, stick, ox in panels:
        oy = 4
        p.setBrush(QBrush(QColor("#F8FAFC")))
        p.setPen(QPen(QColor("#CBD5E1"), 1.2))
        p.drawRoundedRect(QRectF(ox, oy, panel_w, panel_h), 6.0, 6.0)

        # Header
        p.setPen(QColor("#0F172A"))
        p.setFont(QFont("Sans Serif", 9, QFont.Bold))
        circ = stick.get("circularity_error_pct", 0.0)
        rmax = stick.get("max_reach", 0.0)
        p.drawText(QRectF(ox + 8, oy + 4, panel_w - 16, 18), Qt.AlignLeft | Qt.AlignVCenter, label)
        p.setFont(QFont("Sans Serif", 8))
        p.setPen(QColor("#475569"))
        p.drawText(QRectF(ox + 8, oy + 4, panel_w - 16, 18), Qt.AlignRight | Qt.AlignVCenter, f"err {circ:.1f}% | r={rmax:.2f}")

        cx = ox + panel_w / 2.0
        cy = oy + 24 + (panel_h - 32) / 2.0
        scale = min(panel_w - 28, panel_h - 42) / 3.05  # range +-1.5

        def to_pt(x: float, y: float) -> QPointF:
            return QPointF(cx + x * scale, cy - y * scale)

        # Square ±1.0 bezel reference + crosshair
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#CBD5E1"), 1.0, Qt.DotLine))
        p.drawRect(QRectF(cx - scale, cy - scale, 2.0 * scale, 2.0 * scale))
        p.drawLine(to_pt(-1.35, 0.0), to_pt(1.35, 0.0))
        p.drawLine(to_pt(0.0, -1.35), to_pt(0.0, 1.35))

        # Reference R=1.0 dashed circle
        p.setPen(QPen(QColor("#64748B"), 1.3, Qt.DashLine))
        p.drawEllipse(QPointF(cx, cy), scale, scale)

        pts = stick.get("boundary_points") or []
        if pts:
            is_sq = bool(stick.get("anomaly_square_gate") or rmax >= 1.25)
            is_exact_c = bool(stick.get("anomaly_exact_circle"))
            if is_sq:
                trk_color = QColor("#7C3AED")
            elif is_exact_c:
                trk_color = QColor("#0284C7")
            elif circ > 12.0:
                trk_color = QColor("#DC2626")
            elif circ > 8.0:
                trk_color = QColor("#D97706")
            else:
                trk_color = QColor("#059669")

            path = QPainterPath()
            started = False
            for vx, vy in pts:
                if math.isnan(vx) or math.isnan(vy):
                    started = False
                    continue
                qpt = to_pt(vx, vy)
                if not started:
                    path.moveTo(qpt)
                    started = True
                else:
                    path.lineTo(qpt)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(trk_color, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        else:
            p.setPen(QColor("#94A3B8"))
            p.setFont(QFont("Sans Serif", 8))
            p.drawText(
                QRectF(ox + 8, oy + 24, panel_w - 16, panel_h - 30),
                Qt.AlignCenter,
                "No circle data" if is_en else "Круг не обведён",
            )

    p.end()
    return img


def _render_zero_zone_diagram(
    left_stick: Dict[str, Any],
    right_stick: Dict[str, Any],
    is_en: bool,
) -> QImage:
    """Renders zoomed LS/RS resting zero-drift zone mini-charts onto a QImage."""
    img_w, img_h = 540, 224
    img = QImage(img_w, img_h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))

    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)

    panels = [
        ("LS" if is_en else "ЛС (Левый)", left_stick, 4),
        ("RS" if is_en else "ПС (Правый)", right_stick, img_w // 2 + 4),
    ]
    panel_w = img_w // 2 - 8
    panel_h = img_h - 8

    for label, stick, ox in panels:
        oy = 4
        p.setBrush(QBrush(QColor("#F8FAFC")))
        p.setPen(QPen(QColor("#CBD5E1"), 1.2))
        p.drawRoundedRect(QRectF(ox, oy, panel_w, panel_h), 6.0, 6.0)

        drift = stick.get("center_drift_pct", 0.0)
        mx = stick.get("center_mean_x_pct", 0.0)
        my = stick.get("center_mean_y_pct", 0.0)
        rad = stick.get("center_zone_radius_pct", 0.0)
        tested = stick.get("center_tested", False)

        p.setPen(QColor("#0F172A"))
        p.setFont(QFont("Sans Serif", 9, QFont.Bold))
        p.drawText(QRectF(ox + 8, oy + 4, panel_w - 16, 18), Qt.AlignLeft | Qt.AlignVCenter, label)
        p.setFont(QFont("Sans Serif", 8))
        p.setPen(QColor("#DC2626") if drift > 5.0 else QColor("#475569"))
        stat_txt = f"Δ{drift:.1f}% (±{rad:.1f}%)" if tested else "—"
        p.drawText(QRectF(ox + 8, oy + 4, panel_w - 16, 18), Qt.AlignRight | Qt.AlignVCenter, stat_txt)

        # Auto-zoomed span in % (±12% default, expands if drift > 10%)
        max_pct = max(12.0, abs(mx) + rad + 2.0, abs(my) + rad + 2.0, drift + 2.0)
        cx = ox + panel_w / 2.0
        cy = oy + 24 + (panel_h - 32) / 2.0
        half_px = min(panel_w - 28, panel_h - 42) / 2.0
        scale = half_px / max_pct

        def pct_pt(px_v: float, py_v: float) -> QPointF:
            return QPointF(cx + px_v * scale, cy - py_v * scale)

        # Crosshair & 5% / 10% tolerance rings
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#CBD5E1"), 1.0))
        p.drawLine(pct_pt(-max_pct, 0.0), pct_pt(max_pct, 0.0))
        p.drawLine(pct_pt(0.0, -max_pct), pct_pt(0.0, max_pct))

        p.setPen(QPen(QColor("#16A34A"), 1.2, Qt.DashLine))
        p.drawEllipse(QPointF(cx, cy), 5.0 * scale, 5.0 * scale)
        p.setPen(QPen(QColor("#94A3B8"), 1.0, Qt.DotLine))
        p.drawEllipse(QPointF(cx, cy), 10.0 * scale, 10.0 * scale)

        if tested:
            z_color = QColor("#DC2626") if drift > 5.0 else (QColor("#7C3AED") if stick.get("anomaly_exact_zero") else QColor("#0284C7"))
            z_fill = QColor(z_color.red(), z_color.green(), z_color.blue(), 45)
            zone_r = max(1.0, rad) * scale
            center_qpt = pct_pt(mx, my)

            # Shaded resting cluster zone
            p.setBrush(QBrush(z_fill))
            p.setPen(QPen(z_color, 1.3))
            p.drawEllipse(center_qpt, zone_r, zone_r)

            # Individual samples
            pts = stick.get("center_samples") or []
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(z_color.red(), z_color.green(), z_color.blue(), 170)))
            for sx, sy in pts:
                p.drawEllipse(pct_pt(sx * 100.0, sy * 100.0), 2.0, 2.0)

            # Centroid cross / dot
            p.setBrush(QBrush(z_color))
            p.setPen(QPen(QColor("#FFFFFF"), 1.0))
            p.drawEllipse(center_qpt, 3.8, 3.8)
        else:
            p.setPen(QColor("#94A3B8"))
            p.setFont(QFont("Sans Serif", 8))
            p.drawText(
                QRectF(ox + 8, oy + 24, panel_w - 16, panel_h - 30),
                Qt.AlignCenter,
                "Center not tested" if is_en else "Центр не замерен",
            )

    p.end()
    return img


def _build_report_html(
    t,
    is_en: bool,
    device_info: Dict[str, Any],
    polling_data: Dict[str, Any],
    buttons_data: Dict[str, Any],
    left_stick: Dict[str, Any],
    right_stick: Dict[str, Any],
    triggers_data: Dict[str, Any],
    auth,
    base_pt: float = 8.5,
    img_w: int = 248,
    img_h: int = 103,
) -> str:
    """Builds styled HTML for single-page A4 QTextDocument rendering."""
    h2_pt = base_pt + 1.5
    title_pt = base_pt + 6.5
    sub_pt = max(7.2, base_pt - 0.6)
    footer_pt = max(6.5, base_pt - 1.4)
    cell_pad = 3 if base_pt >= 8.0 else 2

    dev_name = html.escape(str(device_info.get('name', 'Unknown')))
    dev_path = html.escape(str(device_info.get('event_path', 'N/A')))
    dev_layout = html.escape(str(device_info.get('layout', 'Standard')))
    vid_pid = f"0x{device_info.get('vid', 0):04X} : 0x{device_info.get('pid', 0):04X}"

    # Overall Status Verdict (<= 6% good, <= 18% acceptable, > 18% defect)
    has_chatter = buttons_data.get("status") != "PASS"
    ls_tier = stick_status_tier(left_stick)
    rs_tier = stick_status_tier(right_stick)
    has_stick_defect = (ls_tier == "DEFECT" or rs_tier == "DEFECT")

    if not has_chatter and not has_stick_defect and not auth.is_replica:
        verdict_text = t("verdict_global_pass")
        bg_color = "#DCFCE7"
        border_color = "#16A34A"
        text_color = "#166534"
    else:
        verdict_text = t("verdict_global_fail")
        bg_color = "#FEF3C7"
        border_color = "#D97706"
        text_color = "#92400E"

    ls_gate = left_stick.get('gate_shape', '')
    is_ls_no_bezel = (
        "без безеля" in ls_gate.lower()
        or "квадрат" in ls_gate.lower()
        or "no bezel" in ls_gate.lower()
        or "square" in ls_gate.lower()
    )
    ls_bezel_tag = (" (no bezel)" if is_en else " (без безеля)") if is_ls_no_bezel else ""

    rs_gate = right_stick.get('gate_shape', '')
    is_rs_no_bezel = (
        "без безеля" in rs_gate.lower()
        or "квадрат" in rs_gate.lower()
        or "no bezel" in rs_gate.lower()
        or "square" in rs_gate.lower()
    )
    rs_bezel_tag = (" (no bezel)" if is_en else " (без безеля)") if is_rs_no_bezel else ""

    # Triggers summary line
    trig_strs = []
    for name, tr_item in triggers_data.items():
        safe_name = html.escape(str(name))
        trig_strs.append(
            f"<b>{safe_name}:</b> {tr_item.get('raw_max', 255)} ({tr_item.get('current_val_pct', 0):.1f}%)"
        )
    trig_display = " | ".join(trig_strs) if trig_strs else ("Not tested" if is_en else "Не тестировались")

    # Polling rate formatting
    is_wireless = polling_data.get('is_wireless', False)
    hw_seq_supported = polling_data.get('hw_seq_supported', False)
    conn_str = t("polling_conn_wireless") if is_wireless else t("polling_conn_wired")
    drops_cnt = polling_data.get('dropped_packets', 0)
    if hw_seq_supported:
        drops_str = f"{t('polling_drops_seq')} <b>{drops_cnt}</b>"
    elif is_wireless:
        drops_str = t("polling_drops_no_seq")
    else:
        drops_str = t("polling_drops_excluded")
    poll_details = t(
        "polling_line_pdf",
        hz=polling_data.get('current_hz', 0),
        target_hz=polling_data.get('nominal_target_hz', 0),
        jitter=f"{polling_data.get('jitter_stddev_ms', 0):.3f}",
        conn=conn_str,
        drops=drops_str,
        dedup=polling_data.get('dedup_packets', 0),
    )
    poll_verdict = (
        t("btn_ok")
        if polling_data.get("status") == "PASS"
        else ("<font color='#DC2626'><b>Jitter</b></font>" if is_en else "<font color='#DC2626'><b>Джиттер</b></font>")
    )

    # Buttons chatter & faulty buttons formatting
    faulty = buttons_data.get("faulty_buttons", [])
    if faulty:
        btn_details = t(
            "buttons_line_pdf_fail",
            total=buttons_data.get('total_buttons_tested', 0),
            chatter=buttons_data.get('total_chatter_events', 0),
            buttons=html.escape(', '.join(faulty)),
        )
        btn_verdict = f"<font color='#DC2626'><b>{t('btn_chatter_detected')}</b></font>"
    else:
        btn_details = t(
            "buttons_line_pdf_pass",
            total=buttons_data.get('total_buttons_tested', 0),
        )
        btn_verdict = t("btn_ok")

    pass_text = t("btn_ok")
    accept_text = f"<font color='#D97706'><b>{t('stick_acceptable')}</b></font>"
    defect_text = "<font color='#DC2626'><b>" + ("Defect" if is_en else "Отклонение") + "</b></font>"

    def tier_html(tier: str) -> str:
        if tier == "DEFECT":
            return defect_text
        if tier == "ACCEPTABLE":
            return accept_text
        return pass_text

    ls_zero_info = html.escape(format_zero_zone(left_stick, is_en))
    rs_zero_info = html.escape(format_zero_zone(right_stick, is_en))
    ls_center_line = f"<br/>{('Zero:' if is_en else 'Ноль:')} {ls_zero_info}" if left_stick.get("center_tested") else ""
    rs_center_line = f"<br/>{('Zero:' if is_en else 'Ноль:')} {rs_zero_info}" if right_stick.get("center_tested") else ""

    ls_details = t(
        "stick_line_pdf",
        circ=left_stick.get('circularity_error_pct', 0),
        bezel=ls_bezel_tag,
        jitter=left_stick.get('peak_jitter_pct', 0),
        center_line=ls_center_line,
        rate_x=left_stick.get('snapback_rate_x_pct', 0),
        flicks_x=left_stick.get('snapback_flicks_x', 0),
        total_x=left_stick.get('total_flicks_x', 0),
        reach_x=left_stick.get('max_snapback_x_pct', 0),
        rate_y=left_stick.get('snapback_rate_y_pct', 0),
        flicks_y=left_stick.get('snapback_flicks_y', 0),
        total_y=left_stick.get('total_flicks_y', 0),
        reach_y=left_stick.get('max_snapback_y_pct', 0),
    )
    rs_details = t(
        "stick_line_pdf",
        circ=right_stick.get('circularity_error_pct', 0),
        bezel=rs_bezel_tag,
        jitter=right_stick.get('peak_jitter_pct', 0),
        center_line=rs_center_line,
        rate_x=right_stick.get('snapback_rate_x_pct', 0),
        flicks_x=right_stick.get('snapback_flicks_x', 0),
        total_x=right_stick.get('total_flicks_x', 0),
        reach_x=right_stick.get('max_snapback_x_pct', 0),
        rate_y=right_stick.get('snapback_rate_y_pct', 0),
        flicks_y=right_stick.get('snapback_flicks_y', 0),
        total_y=right_stick.get('total_flicks_y', 0),
        reach_y=right_stick.get('max_snapback_y_pct', 0),
    )

    anom_list = (
        describe_stick_anomalies(left_stick, "LS" if is_en else "ЛС", is_en)
        + describe_stick_anomalies(right_stick, "RS" if is_en else "ПС", is_en)
    )
    if anom_list:
        anom_html = "<br/>".join(f"• {html.escape(item)}" for item in anom_list)
    else:
        anom_html = (
            "No anomalous stick behavior detected (standard physical mechanics)."
            if is_en
            else "Аномальное поведение стиков не выявлено (штатная физическая механика)."
        )

    badge_bg = "#FEF3C7" if auth.is_replica else "#DCFCE7"
    badge_text_color = "#92400E" if auth.is_replica else "#166534"

    return f"""
    <html>
    <head>
      <style>
        body {{
          font-family: "DejaVu Sans", "Liberation Sans", "Noto Sans", sans-serif;
          font-size: {base_pt}pt;
          color: #334155;
        }}
        h2 {{
          font-size: {h2_pt}pt;
          color: #0F172A;
          margin-top: 8px;
          margin-bottom: 3px;
        }}
        table.grid {{
          border-collapse: collapse;
          border: 1px solid #CBD5E1;
          font-size: {base_pt}pt;
        }}
        table.grid th, table.grid td {{
          border: 1px solid #CBD5E1;
          padding: {cell_pad}px 5px;
          vertical-align: middle;
        }}
        table.grid th {{
          background-color: #F1F5F9;
          color: #0F172A;
          font-weight: bold;
          text-align: left;
        }}
        .label-col {{
          color: #0F172A;
          font-weight: bold;
        }}
      </style>
    </head>
    <body>
      <div style="font-size: {title_pt}pt; font-weight: bold; color: #1E293B; margin-bottom: 2px;">
        {t("pdf_doc_title")}
      </div>
      <div style="font-size: {sub_pt}pt; color: #64748B; margin-bottom: 5px;">
        {t("pdf_doc_subtitle", date=time.strftime('%Y-%m-%d %H:%M:%S'))}
      </div>

      <hr style="background-color: #0284C7; height: 2px; border: none; margin-bottom: 7px;" />

      <!-- Device Info Table -->
      <table width="100%" cellspacing="0" cellpadding="{cell_pad}" class="grid">
        <tr>
          <th width="28%">{t("param_label")}</th>
          <th width="72%">{t("value_label")}</th>
        </tr>
        <tr><td>{t("dev_model")}</td><td>{dev_name}</td></tr>
        <tr><td>{t("dev_vid_pid")}</td><td>{vid_pid}</td></tr>
        <tr><td>{t("dev_interface")}</td><td>{dev_path}</td></tr>
        <tr><td>{t("dev_layout")}</td><td>{dev_layout}</td></tr>
      </table>

      <!-- Global Verdict Banner -->
      <table width="100%" cellspacing="0" cellpadding="5" style="margin-top: 7px; margin-bottom: 4px; border: 1px solid {border_color}; background-color: {bg_color};">
        <tr>
          <td style="font-size: {base_pt + 1.0}pt; font-weight: bold; color: {text_color};">
            {verdict_text}
          </td>
        </tr>
      </table>

      <!-- Node Test Results -->
      <h2>{t("sec_node_results")}</h2>
      <table width="100%" cellspacing="0" cellpadding="{cell_pad}" class="grid">
        <tr>
          <th width="22%">{t("node_label")}</th>
          <th width="62%">{t("metrics_label")}</th>
          <th width="16%">{t("verdict_label")}</th>
        </tr>
        <tr>
          <td class="label-col">{t("node_polling")}</td>
          <td>{poll_details}</td>
          <td>{poll_verdict}</td>
        </tr>
        <tr>
          <td class="label-col">{t("node_buttons")}</td>
          <td>{btn_details}</td>
          <td>{btn_verdict}</td>
        </tr>
        <tr>
          <td class="label-col">{t("node_stick_l")}</td>
          <td>{ls_details}</td>
          <td>{tier_html(ls_tier)}</td>
        </tr>
        <tr>
          <td class="label-col">{t("node_stick_r")}</td>
          <td>{rs_details}</td>
          <td>{tier_html(rs_tier)}</td>
        </tr>
        <tr>
          <td class="label-col">{t("node_triggers")}</td>
          <td>{trig_display}</td>
          <td>{pass_text}</td>
        </tr>
      </table>

      <!-- Stick Geometry & Zero-Drift Charts + Behavioral Anomalies -->
      <h2>{t("sec_anomalies_pdf")}</h2>
      <table width="100%" cellspacing="0" cellpadding="{cell_pad}" class="grid">
        <tr>
          <th width="50%">{t("chart_circ_title")}</th>
          <th width="50%">{t("chart_zero_title")}</th>
        </tr>
        <tr>
          <td align="center"><img src="circularity_chart.png" width="{img_w}" height="{img_h}" /></td>
          <td align="center"><img src="center_zone_chart.png" width="{img_w}" height="{img_h}" /></td>
        </tr>
        <tr>
          <td colspan="2" style="background-color: #FFFBEB; color: #334155;">{anom_html}</td>
        </tr>
      </table>

      <!-- Hardware Architecture & Authenticity -->
      <h2>{t("sec_authenticity")}</h2>
      <table width="100%" cellspacing="0" cellpadding="{cell_pad}" class="grid">
        <tr>
          <th width="28%">{t("auth_param")}</th>
          <th width="72%">{t("auth_result")}</th>
        </tr>
        <tr><td>{t("auth_stick_adc")}</td><td><b>{html.escape(auth.stick_adc_str)}</b></td></tr>
        <tr><td>{t("auth_trigger_adc")}</td><td><b>{html.escape(auth.trigger_adc_str)}</b></td></tr>
        <tr><td>{t("auth_profile")}</td><td><b>{html.escape(auth.archetype)}</b></td></tr>
        <tr><td>{t("auth_expected")}</td><td>{html.escape(auth.expected_spec)}</td></tr>
        <tr><td>{t("auth_actual")}</td><td>{html.escape(auth.actual_spec)}</td></tr>
        <tr>
          <td class="label-col">{t("auth_verdict")}</td>
          <td bgcolor="{badge_bg}" style="color: {badge_text_color}; font-weight: bold;">{html.escape(auth.verdict)}</td>
        </tr>
        <tr><td>{t("auth_conclusion")}</td><td>{html.escape(auth.comment)}</td></tr>
      </table>

      <div style="font-size: {footer_pt}pt; color: #64748B; margin-top: 7px;">
        {t("pdf_footer_note")}
      </div>
    </body>
    </html>
    """


def generate_pdf_report(
    output_filepath: str,
    device_info: Dict[str, Any],
    polling_data: Dict[str, Any],
    buttons_data: Dict[str, Any],
    left_stick: Dict[str, Any],
    right_stick: Dict[str, Any],
    triggers_data: Dict[str, Any],
    lang: Optional[str] = None,
) -> bool:
    """Generates a diagnostic PDF report fitted onto a single A4 page in RU or EN."""
    global LAST_PDF_ERROR
    LAST_PDF_ERROR = ""

    if lang is None and i18n is not None:
        lang = i18n.current_lang
    is_en = (str(lang).upper() == "EN")

    def t(key: str, **kwargs) -> str:
        if i18n is not None:
            if lang and lang.upper() in i18n._bundles:
                text = i18n._bundles[lang.upper()].get(key, key)
                if kwargs:
                    try:
                        return text.format(**kwargs)
                    except Exception:
                        return text
                return text
            return i18n.tr(key, **kwargs)
        return key

    # Check write access to destination path before building document
    try:
        with open(output_filepath, 'a' if os.path.exists(output_filepath) else 'w'):
            pass
    except PermissionError:
        LAST_PDF_ERROR = (
            f"Permission denied to file:\n{output_filepath}\n\n"
            "Possible causes:\n"
            "• File is open in another PDF viewer (Okular, Evince, Browser);\n"
            "• You do not have write permissions for this folder."
            if is_en else
            f"Отказано в доступе к файлу:\n{output_filepath}\n\n"
            "Возможные причины:\n"
            "• Файл открыт в другой программе (просмотрщике PDF: Okular, Evince, Браузере);\n"
            "• У вас нет прав на запись в эту папку или перезапись файла."
        )
        print(f"[PDF] {LAST_PDF_ERROR}")
        return False
    except Exception as e:
        LAST_PDF_ERROR = f"Cannot open file for writing: {e}" if is_en else f"Не удалось открыть файл для записи: {e}"
        print(f"[PDF] {LAST_PDF_ERROR}")
        return False

    try:
        _ensure_qt_app()
        auth = analyze_authenticity(device_info, left_stick, right_stick, triggers_data, lang=lang)

        writer = QPdfWriter(output_filepath)
        page_layout = QPageLayout(
            QPageSize(QPageSize.A4),
            QPageLayout.Portrait,
            QMarginsF(12.0, 10.0, 12.0, 10.0),
            QPageLayout.Millimeter,
        )
        writer.setPageLayout(page_layout)
        writer.setTitle(t("pdf_doc_title"))
        writer.setCreator("Gamepad Tester Pro")

        paint_rect = writer.pageLayout().paintRectPixels(96)
        doc_size = QSizeF(paint_rect.width(), paint_rect.height())

        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setPageSize(doc_size)

        circ_img = _render_circularity_diagram(left_stick, right_stick, is_en)
        zero_img = _render_zero_zone_diagram(left_stick, right_stick, is_en)
        doc.addResource(QTextDocument.ImageResource, QUrl("circularity_chart.png"), circ_img)
        doc.addResource(QTextDocument.ImageResource, QUrl("center_zone_chart.png"), zero_img)

        # Fit strictly onto 1 A4 page by stepping down base font and chart size if needed
        for pt, iw, ih in ((8.0, 240, 100), (7.5, 224, 93), (7.0, 206, 85), (6.5, 188, 78)):
            doc.setDefaultFont(QFont("Sans Serif", int(pt)))
            html_str = _build_report_html(
                t=t,
                is_en=is_en,
                device_info=device_info,
                polling_data=polling_data,
                buttons_data=buttons_data,
                left_stick=left_stick,
                right_stick=right_stick,
                triggers_data=triggers_data,
                auth=auth,
                base_pt=pt,
                img_w=iw,
                img_h=ih,
            )
            doc.setHtml(html_str)
            if doc.pageCount() <= 1:
                break

        doc.print_(writer)
        return True
    except Exception as e:
        LAST_PDF_ERROR = f"{type(e).__name__}: {str(e)}"
        print(f"[PDF] Generation error: {LAST_PDF_ERROR}")
        return False
