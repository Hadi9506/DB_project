import math
import random

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget
)

import db
from ui.theme import make_button, make_label


def _save_and_show_summary(parent, customer_id, game_name, total_shots, targets_hit, max_streak, base_points, extra_line):
    conn = db.connect()
    try:
        res = db.record_game_session(
            conn, customer_id, game_name, total_shots, targets_hit, max_streak, base_points
        )
    except Exception as e:
        QMessageBox.warning(parent, "Save Error", f"Could not save game score: {e}")
        return None
    finally:
        conn.close()

    lines = [
        f"Game: {game_name}",
        extra_line,
        f"Best Streak: {max_streak}",
        f"Points Earned: +{res['points_earned']:,} pts ({res['multiplier']:g}x {res['new_tier']} bonus)",
        f"Wallet Balance: {res['new_wallet']:,} pts",
    ]
    if res["promoted"]:
        lines.append(f"Rank Up! {res['old_tier']} -> {res['new_tier']}")
    if res["unlocked_deal"]:
        lines.append(f"Voucher Unlocked: {res['unlocked_deal']} ({res['voucher_id']})")
    QMessageBox.information(parent, f"{game_name} — Run Complete", "\n".join(lines))
    return res


# ================================================================== GAME 1: STANDN'T
class _StandntCanvas(QWidget):
    NUM_LAYERS = 3
    NUM_TILES = 10
    TILE_LIFE = 2.0
    MAX_TIME = 60.0

    def __init__(self, on_tick_hud, on_finish):
        super().__init__()
        self.setMinimumSize(760, 420)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.on_tick_hud = on_tick_hud
        self.on_finish = on_finish

        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._step)
        self.reset_game()

    def reset_game(self):
        self.state = "ready"  # ready | playing | falling | done
        self.elapsed = 0.0
        # Each tile: {"state": "intact"|"cracking"|"gone", "age": 0.0}
        self.layers = [
            [{"state": "intact", "age": 0.0} for _ in range(self.NUM_TILES)]
            for _ in range(self.NUM_LAYERS)
        ]
        self.player_layer = 0
        self.player_col = 4
        self.player_x = float(self.player_col)
        self.player_y = 0.0
        self.fall_target_layer = 0
        self.move_cooldown = 0.0
        self.held_dir = 0
        self._trigger_current_tile()
        self.on_tick_hud(0.0, 1, 0, self.state)
        self.update()

    def start(self):
        if self.state == "ready":
            self.state = "playing"
            self.on_tick_hud(self.elapsed, self.player_layer + 1, int(round(self.elapsed * 10)), self.state)
            self.timer.start()
            self.setFocus()

    def stop(self):
        self.timer.stop()

    def _trigger_current_tile(self):
        if 0 <= self.player_layer < self.NUM_LAYERS and 0 <= self.player_col < self.NUM_TILES:
            t = self.layers[self.player_layer][self.player_col]
            if t["state"] == "intact":
                t["state"] = "cracking"

    def move_player(self, delta):
        if self.state == "ready":
            self.start()
        if self.state != "playing":
            return
        new_col = self.player_col + delta
        if 0 <= new_col < self.NUM_TILES:
            self.player_col = new_col
            if self.layers[self.player_layer][self.player_col]["state"] == "gone":
                self._begin_fall()
            else:
                self._trigger_current_tile()
            self.update()

    def _begin_fall(self):
        next_layer = self.player_layer + 1
        while next_layer < self.NUM_LAYERS and self.layers[next_layer][self.player_col]["state"] == "gone":
            next_layer += 1
        self.fall_target_layer = next_layer
        self.state = "falling"

    def _step(self):
        dt = 0.016
        if self.state not in ("playing", "falling"):
            return

        self.elapsed = min(self.MAX_TIME, self.elapsed + dt)

        # Held-key movement with crisp step cooldown
        if self.state == "playing" and self.held_dir != 0:
            self.move_cooldown -= dt
            if self.move_cooldown <= 0:
                self.move_player(self.held_dir)
                self.move_cooldown = 0.14

        # Advance cracking tiles
        for layer in self.layers:
            for tile in layer:
                if tile["state"] == "cracking":
                    tile["age"] += dt
                    if tile["age"] >= self.TILE_LIFE:
                        tile["state"] = "gone"

        # Smooth horizontal interpolation
        self.player_x += (self.player_col - self.player_x) * 0.35

        # Check floor under player
        if self.state == "playing":
            if self.layers[self.player_layer][self.player_col]["state"] == "gone":
                self._begin_fall()
        elif self.state == "falling":
            self.player_y += 7.5 * dt
            if self.player_y >= self.fall_target_layer:
                if self.fall_target_layer >= self.NUM_LAYERS:
                    self._finish(survived=False)
                    return
                self.player_layer = self.fall_target_layer
                self.player_y = float(self.player_layer)
                self.state = "playing"
                self._trigger_current_tile()

        if self.elapsed >= self.MAX_TIME:
            self._finish(survived=True)
            return

        pts_preview = int(round(self.elapsed * 10))
        self.on_tick_hud(self.elapsed, min(self.NUM_LAYERS, self.player_layer + 1), pts_preview, self.state)
        self.update()

    def _finish(self, survived):
        self.state = "done"
        self.timer.stop()
        t = self.MAX_TIME if survived else self.elapsed
        self.on_tick_hud(t, self.NUM_LAYERS if not survived else self.player_layer + 1, int(round(t * 10)) + (150 if survived else 0), self.state)
        self.update()
        self.on_finish(t, survived)

    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_A):
            self.held_dir = -1
            self.move_cooldown = 0.20
            self.move_player(-1)
        elif event.key() in (Qt.Key.Key_Right, Qt.Key.Key_D):
            self.held_dir = 1
            self.move_cooldown = 0.20
            self.move_player(1)
        elif event.key() == Qt.Key.Key_Space and self.state == "ready":
            self.start()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.isAutoRepeat():
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_A) and self.held_dir == -1:
            self.held_dir = 0
        elif event.key() in (Qt.Key.Key_Right, Qt.Key.Key_D) and self.held_dir == 1:
            self.held_dir = 0

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # Background
        p.fillRect(0, 0, w, h, QColor("#10131c"))

        margin_x = 56
        usable_w = w - 2 * margin_x
        slot_w = usable_w / self.NUM_TILES
        tile_w = slot_w - 8
        tile_h = 24
        layer_ys = [95, 205, 315]
        layer_colors = [QColor("#38bdf8"), QColor("#a78bfa"), QColor("#34d399")]

        # Layer labels & platforms
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        for li, ly in enumerate(layer_ys):
            p.setPen(QColor("#8e98b3"))
            p.drawText(10, ly + 17, f"L{li + 1}")
            for ci in range(self.NUM_TILES):
                tile = self.layers[li][ci]
                tx = margin_x + ci * slot_w + 4
                rect = QRectF(tx, ly, tile_w, tile_h)
                if tile["state"] == "gone":
                    p.setPen(QPen(QColor("#23283a"), 1, Qt.PenStyle.DashLine))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(rect, 5, 5)
                    continue

                if tile["state"] == "intact":
                    fill = layer_colors[li]
                    border = fill.lighter(125)
                else:
                    ratio = min(1.0, tile["age"] / self.TILE_LIFE)
                    r = int(251 + (239 - 251) * ratio)
                    g = int(146 + (68 - 146) * ratio)
                    b = int(60 + (68 - 60) * ratio)
                    fill = QColor(r, g, b)
                    border = QColor("#ffd7ba")

                p.setPen(QPen(border, 1.5))
                p.setBrush(QBrush(fill))
                p.drawRoundedRect(rect, 5, 5)

                # Smooth decay progress bar inside cracking tiles
                if tile["state"] == "cracking":
                    rem = max(0.0, 1.0 - tile["age"] / self.TILE_LIFE)
                    bar_rect = QRectF(tx + 4, ly + tile_h - 6, (tile_w - 8) * rem, 3)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#ffffff"))
                    p.drawRoundedRect(bar_rect, 1.5, 1.5)

        # Danger floor line
        p.setPen(QPen(QColor("#7d2938"), 2, Qt.PenStyle.DashLine))
        p.drawLine(margin_x, 385, w - margin_x, 385)
        p.setPen(QColor("#c96b7b"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(margin_x, 403, "Drop Zone — Don't fall past Layer 3!")

        # Player avatar
        px = margin_x + self.player_x * slot_w + slot_w / 2.0
        layer_idx_clamped = min(self.NUM_LAYERS, max(0.0, self.player_y))
        if layer_idx_clamped <= 2.0:
            base_idx = int(layer_idx_clamped)
            frac = layer_idx_clamped - base_idx
            if base_idx < 2:
                py = layer_ys[base_idx] * (1 - frac) + layer_ys[base_idx + 1] * frac
            else:
                py = layer_ys[2]
        else:
            py = layer_ys[2] + (layer_idx_clamped - 2.0) * 85
        py -= 16

        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(QColor("#ff4d6d"))
        p.drawEllipse(QPointF(px, py), 14, 15)
        # Eyes
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(px - 4, py - 3), 2.5, 3.2)
        p.drawEllipse(QPointF(px + 4, py - 3), 2.5, 3.2)

        if self.state == "ready":
            p.setBrush(QColor(16, 19, 28, 175))
            p.drawRoundedRect(QRectF(w / 2 - 210, 18, 420, 44), 8, 8)
            p.setPen(QColor("#eef1f7"))
            p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            p.drawText(QRectF(w / 2 - 210, 18, 420, 44), Qt.AlignmentFlag.AlignCenter,
                       "Press A / D or Arrow Keys to Start & Move!")


class StandntDialog(QDialog):
    """Playable Standn't (Hex-A-Gone 3-layer tile survival) mini-game."""

    def __init__(self, customer_id, parent=None):
        super().__init__(parent)
        self.customer_id = customer_id
        self.setWindowTitle("Standn't — Tile Survival")
        self.resize(820, 560)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        hud = QHBoxLayout()
        self.lbl_time = make_label("Time: 0.0s / 60.0s", role="kpi")
        self.lbl_layer = make_label("Layer: 1 / 3", role="title")
        self.lbl_pts = make_label("Points: 0", role="kpi")
        hud.addWidget(self.lbl_time)
        hud.addStretch()
        hud.addWidget(self.lbl_layer)
        hud.addStretch()
        hud.addWidget(self.lbl_pts)
        lay.addLayout(hud)

        self.canvas = _StandntCanvas(self._update_hud, self._on_finish)
        lay.addWidget(self.canvas, 1)

        controls = QHBoxLayout()
        controls.addWidget(make_label("Move: A / D or Left / Right Arrows (tiles break 2.0s after stepping on them)", role="muted"))
        controls.addStretch()
        controls.addWidget(make_button("< Left", lambda: self.canvas.move_player(-1), variant="secondary"))
        controls.addWidget(make_button("Right >", lambda: self.canvas.move_player(1), variant="secondary"))
        self.start_btn = make_button("Start Run", self.canvas.start, variant="success")
        controls.addWidget(self.start_btn)
        lay.addLayout(controls)

    def _update_hud(self, elapsed, layer, pts, state):
        self.lbl_time.setText(f"Time: {elapsed:.1f}s / 60.0s")
        self.lbl_layer.setText(f"Layer: {layer} / 3")
        self.lbl_pts.setText(f"Points: {pts:,}")
        if hasattr(self, "start_btn"):
            self.start_btn.setEnabled(state == "ready")

    def _on_finish(self, survived_sec, survived_all):
        survived_int = min(60, max(0, int(round(survived_sec))))
        base_points = int(round(survived_sec * 10)) + (150 if survived_all else 0)
        summary = f"Survived: {survived_sec:.1f}s / 60.0s" + (" (+150 Completion Bonus!)" if survived_all else "")
        _save_and_show_summary(
            self, self.customer_id, "Standn't", 60, survived_int, survived_int, base_points, summary
        )
        self.accept()

    def closeEvent(self, event):
        self.canvas.stop()
        super().closeEvent(event)


# ================================================================== GAME 2: BUCKET LIST
class _BucketListCanvas(QWidget):
    ROUND_SECONDS = 45.0
    MAX_SHOTS = 15
    GRAVITY = 980.0

    def __init__(self, on_tick_hud, on_finish):
        super().__init__()
        self.setMinimumSize(760, 420)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.on_tick_hud = on_tick_hud
        self.on_finish = on_finish

        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._step)
        self.reset_game()

    def reset_game(self):
        self.state = "playing"  # playing | done
        self.time_left = self.ROUND_SECONDS
        self.shots = 0
        self.scored = 0
        self.streak = 0
        self.best_streak = 0
        self.base_points = 0

        self.shooter_x = 125.0
        self.floor_y = 370.0
        self.hoop_x = 610.0
        self.hoop_y = 175.0
        self.rim_radius = 28.0

        self.charging = False
        self.power = 0.0
        self.power_dir = 1.0

        self.ball = None  # dict(x, y, prev_y, vx, vy, scored_this_shot)
        self.popup_text = "Hold SPACE or Click & Hold to charge shot!"
        self.popup_color = QColor("#cfd5e6")
        self.popup_timer = 3.0
        self.net_sway = 0.0

        self._emit_hud()
        self.timer.start()
        self.setFocus()

    def stop(self):
        self.timer.stop()

    def _emit_hud(self):
        self.on_tick_hud(self.time_left, self.shots, self.MAX_SHOTS, self.scored, self.streak, self.best_streak, self.base_points)

    def _reposition_court(self):
        # Slight variety after scores
        self.shooter_x = random.choice([105.0, 130.0, 165.0, 195.0])
        self.hoop_y = random.choice([150.0, 175.0, 200.0])

    def _begin_charge(self):
        if self.state != "playing" or self.ball is not None or self.shots >= self.MAX_SHOTS:
            return
        self.charging = True
        self.power = 0.15
        self.power_dir = 1.0

    def _release_shot(self):
        if not self.charging or self.state != "playing" or self.ball is not None:
            self.charging = False
            return
        self.charging = False
        self.shots += 1

        # Compute clean ballistic launch aimed toward the hoop based on charge power (0..1)
        dx = self.hoop_x - self.shooter_x
        # Ideal power around 0.62..0.78 depending on distance; power scales velocity cleanly
        speed = 540.0 + self.power * 430.0
        angle = math.radians(54.0)
        vx = speed * math.cos(angle)
        vy = -speed * math.sin(angle)
        # Slight horizontal boost for longer shots so sweet-spot stays consistent (~65% power)
        scale = math.sqrt(max(0.7, dx / 485.0))
        self.ball = {
            "x": self.shooter_x + 18,
            "y": self.floor_y - 52,
            "prev_y": self.floor_y - 52,
            "vx": vx * scale,
            "vy": vy * scale,
            "scored_this_shot": False,
        }
        self._emit_hud()

    def _step(self):
        dt = 0.016
        if self.state != "playing":
            return

        self.time_left = max(0.0, self.time_left - dt)
        if self.popup_timer > 0:
            self.popup_timer = max(0.0, self.popup_timer - dt)
        if self.net_sway > 0:
            self.net_sway = max(0.0, self.net_sway - dt * 2.5)

        if self.charging:
            self.power += self.power_dir * 1.15 * dt
            if self.power >= 1.0:
                self.power = 1.0
                self.power_dir = -1.0
            elif self.power <= 0.12:
                self.power = 0.12
                self.power_dir = 1.0

        if self.ball is not None:
            b = self.ball
            b["prev_y"] = b["y"]
            b["vy"] += self.GRAVITY * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt

            # Backboard bounce
            board_x = self.hoop_x + self.rim_radius + 8
            if board_x - 10 <= b["x"] <= board_x + 8 and self.hoop_y - 68 <= b["y"] <= self.hoop_y + 12 and b["vx"] > 0:
                b["x"] = board_x - 10
                b["vx"] = -abs(b["vx"]) * 0.55

            # Rim edge bounce (front & back rim posts)
            for rim_edge_x in (self.hoop_x - self.rim_radius, self.hoop_x + self.rim_radius):
                dist = math.hypot(b["x"] - rim_edge_x, b["y"] - self.hoop_y)
                if dist < 13:
                    nx = (b["x"] - rim_edge_x) / max(1e-4, dist)
                    ny = (b["y"] - self.hoop_y) / max(1e-4, dist)
                    dot = b["vx"] * nx + b["vy"] * ny
                    if dot < 0:
                        b["vx"] -= 1.55 * dot * nx
                        b["vy"] -= 1.55 * dot * ny
                        b["x"] = rim_edge_x + nx * 13.5
                        b["y"] = self.hoop_y + ny * 13.5

            # Check basket score (ball crosses hoop_y downward inside rim opening)
            if (
                not b["scored_this_shot"]
                and b["vy"] > 0
                and b["prev_y"] <= self.hoop_y <= b["y"]
                and (self.hoop_x - self.rim_radius + 4) <= b["x"] <= (self.hoop_x + self.rim_radius - 4)
            ):
                b["scored_this_shot"] = True
                self.scored += 1
                self.streak += 1
                self.best_streak = max(self.best_streak, self.streak)
                streak_bonus = min(self.streak - 1, 5) * 10
                earned = 25 + streak_bonus
                self.base_points += earned
                self.net_sway = 1.0
                self.popup_text = f"BUCKET! +{earned} pts" + (f" (Streak x{self.streak})" if self.streak > 1 else "")
                self.popup_color = QColor("#5cf28e")
                self.popup_timer = 1.4
                self._reposition_court()

            # Ball leaves court
            if b["y"] > self.floor_y + 20 or b["x"] > self.width() + 40 or b["x"] < -40:
                if not b["scored_this_shot"]:
                    self.streak = 0
                    self.popup_text = "Miss! Try adjusting power."
                    self.popup_color = QColor("#ffb347")
                    self.popup_timer = 1.0
                self.ball = None

        # Round completion check (time up or all shots landed)
        if (self.time_left <= 0.0 or self.shots >= self.MAX_SHOTS) and self.ball is None:
            self.state = "done"
            self.timer.stop()
            self._emit_hud()
            self.update()
            self.on_finish(self.shots, self.scored, self.best_streak, self.base_points)
            return

        self._emit_hud()
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._begin_charge()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._release_shot()
        else:
            super().keyReleaseEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._begin_charge()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._release_shot()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # Court background & floor
        p.fillRect(0, 0, w, h, QColor("#10131c"))
        p.fillRect(0, int(self.floor_y), w, h - int(self.floor_y), QColor("#1b2030"))
        p.setPen(QPen(QColor("#303750"), 2))
        p.drawLine(0, int(self.floor_y), w, int(self.floor_y))

        # Backboard pole & backboard
        board_x = self.hoop_x + self.rim_radius + 8
        p.setPen(QPen(QColor("#485270"), 6))
        p.drawLine(int(board_x + 14), int(self.hoop_y - 50), int(board_x + 14), int(self.floor_y))
        p.setPen(QPen(QColor("#e9ecf4"), 3))
        p.setBrush(QColor("#23283b"))
        p.drawRect(int(board_x), int(self.hoop_y - 68), 10, 80)

        # Hoop net
        sway = math.sin(self.net_sway * 10.0) * 6.0 * self.net_sway
        p.setPen(QPen(QColor("#cfd5e6"), 1.5))
        rim_l = self.hoop_x - self.rim_radius
        rim_r = self.hoop_x + self.rim_radius
        for i in range(5):
            t = i / 4.0
            top_x = rim_l + t * (2 * self.rim_radius)
            bot_x = (self.hoop_x - 16 + sway) + t * 32
            p.drawLine(int(top_x), int(self.hoop_y), int(bot_x), int(self.hoop_y + 36))
        p.drawLine(int(rim_l + 6 + sway * 0.5), int(self.hoop_y + 18), int(rim_r - 6 + sway * 0.5), int(self.hoop_y + 18))

        # Rim
        p.setPen(QPen(QColor("#ff5c38"), 5))
        p.drawLine(int(rim_l), int(self.hoop_y), int(rim_r), int(self.hoop_y))

        # Player character
        px, py = self.shooter_x, self.floor_y
        p.setPen(QPen(QColor("#ff8fa3"), 3))
        p.setBrush(QColor("#e6496b"))
        p.drawRoundedRect(QRectF(px - 12, py - 46, 24, 32), 6, 6)
        p.drawEllipse(QPointF(px, py - 58), 11, 11)
        p.setPen(QPen(QColor("#cfd5e6"), 3))
        p.drawLine(int(px - 5), int(py - 14), int(px - 7), int(py))
        p.drawLine(int(px + 5), int(py - 14), int(px + 7), int(py))

        # Ball (held or in flight)
        if self.ball is None:
            bx, by = px + 16, py - 42
        else:
            bx, by = self.ball["x"], self.ball["y"]
        p.setPen(QPen(QColor("#7a2e10"), 2))
        p.setBrush(QColor("#f97316"))
        p.drawEllipse(QPointF(bx, by), 11, 11)

        # Short dotted aim arc while charging
        if self.charging:
            dx = self.hoop_x - self.shooter_x
            speed = 540.0 + self.power * 430.0
            scale = math.sqrt(max(0.7, dx / 485.0))
            vx = speed * math.cos(math.radians(54.0)) * scale
            vy = -speed * math.sin(math.radians(54.0)) * scale
            p.setPen(QPen(QColor("#ff8fa3"), 2))
            for step_i in range(1, 9):
                t = step_i * 0.045
                ax = (px + 18) + vx * t
                ay = (py - 52) + vy * t + 0.5 * self.GRAVITY * t * t
                p.drawEllipse(QPointF(ax, ay), 2.5, 2.5)

        # Power Meter Bar on the left
        bar_x, bar_y, bar_w, bar_h = 24, 90, 22, 240
        p.setPen(QPen(QColor("#303750"), 2))
        p.setBrush(QColor("#1a1e2b"))
        p.drawRoundedRect(bar_x, bar_y, bar_w, bar_h, 6, 6)
        # Sweet spot marker (~58% to 75%)
        sweet_top = bar_y + int(bar_h * (1 - 0.76))
        sweet_h = int(bar_h * (0.76 - 0.56))
        p.fillRect(bar_x + 2, sweet_top, bar_w - 4, sweet_h, QColor(92, 242, 142, 65))
        if self.charging or self.power > 0:
            fill_h = int(bar_h * self.power)
            col = QColor("#5cf28e") if 0.56 <= self.power <= 0.76 else QColor("#ff4d6d")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(bar_x + 3, bar_y + bar_h - fill_h + 2, bar_w - 6, max(2, fill_h - 4), 4, 4)

        p.setPen(QColor("#9aa3b8"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(14, bar_y - 8, "POWER")

        # Floating feedback banner
        if self.popup_timer > 0 and self.popup_text:
            p.setPen(self.popup_color)
            p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            p.drawText(QRectF(0, 18, w, 34), Qt.AlignmentFlag.AlignCenter, self.popup_text)


class BucketListDialog(QDialog):
    """Playable Bucket List (arcade basketball) mini-game."""

    def __init__(self, customer_id, parent=None):
        super().__init__(parent)
        self.customer_id = customer_id
        self.setWindowTitle("Bucket List — Arcade Basketball")
        self.resize(820, 560)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        hud = QHBoxLayout()
        self.lbl_time = make_label("Time: 45s", role="kpi")
        self.lbl_shots = make_label("Shots: 0 / 15", role="title")
        self.lbl_scored = make_label("Buckets: 0", role="kpi")
        self.lbl_streak = make_label("Streak: 0", role="warn")
        self.lbl_pts = make_label("Points: 0", role="kpi")
        for w in (self.lbl_time, self.lbl_shots, self.lbl_scored, self.lbl_streak, self.lbl_pts):
            hud.addWidget(w)
            hud.addStretch()
        lay.addLayout(hud)

        self.canvas = _BucketListCanvas(self._update_hud, self._on_finish)
        lay.addWidget(self.canvas, 1)

        footer = make_label(
            "Hold SPACE or Left Mouse Button to charge power into the green zone, then release to shoot!",
            role="muted",
        )
        lay.addWidget(footer)

    def _update_hud(self, time_left, shots, max_shots, scored, streak, best_streak, pts):
        self.lbl_time.setText(f"Time: {int(math.ceil(time_left))}s")
        self.lbl_shots.setText(f"Shots: {shots} / {max_shots}")
        self.lbl_scored.setText(f"Buckets: {scored}")
        self.lbl_streak.setText(f"Streak: {streak} (Best: {best_streak})")
        self.lbl_pts.setText(f"Points: {pts:,}")

    def _on_finish(self, shots, scored, best_streak, base_points):
        summary = f"Scored {scored} of {shots} shots ({(scored / shots * 100):.0f}% accuracy)" if shots else "No shots taken"
        _save_and_show_summary(
            self, self.customer_id, "Bucket List", shots, scored, best_streak, base_points, summary
        )
        self.accept()

    def closeEvent(self, event):
        self.canvas.stop()
        super().closeEvent(event)
