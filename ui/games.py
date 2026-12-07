import math
import random

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget
)

import db
from ui.theme import make_button, make_label


class BaseGameDialog(QDialog):
    """Base OOP dialog for TargetBites mini-games with shared HUD, timer cleanup, and DB recording."""

    def __init__(self, customer_id, title, parent=None):
        super().__init__(parent)
        self.customer_id = customer_id
        self.setWindowTitle(title)
        self.resize(840, 580)

        self.root_layout = QVBoxLayout(self)
        self.root_layout.setSpacing(10)

        self.hud_layout = QHBoxLayout()
        self.root_layout.addLayout(self.hud_layout)
        self._canvas = None

    def set_canvas(self, canvas):
        self._canvas = canvas
        self.root_layout.addWidget(canvas, 1)

    def finish_and_record(self, game_name, survival_time_sec, hoops_scored, base_points, summary_line):
        conn = db.connect()
        try:
            res = db.record_game_session(
                conn, self.customer_id, game_name, survival_time_sec, hoops_scored, base_points
            )
        except Exception as e:
            QMessageBox.warning(self, "Save Error", f"Could not save game session: {e}")
            return None
        finally:
            conn.close()

        lines = [
            f"Game: {game_name}",
            summary_line,
            f"Points Earned: +{res['points_earned']:,} pts ({res['multiplier']:g}x {res['new_tier']} bonus)",
            f"Wallet Balance: {res['new_wallet']:,} pts",
        ]
        if res["promoted"]:
            lines.append(f"Rank Up! {res['old_tier']} -> {res['new_tier']}")
        if res["unlocked_deal"]:
            lines.append(f"Voucher Unlocked: {res['unlocked_deal']} ({res['voucher_id']})")
        QMessageBox.information(self, f"{game_name} — Session Complete", "\n".join(lines))
        self.accept()
        return res

    def closeEvent(self, event):
        if self._canvas is not None and hasattr(self._canvas, "stop"):
            self._canvas.stop()
        super().closeEvent(event)


# ================================================================== GAME 1: STANDN'T (OOP + 2.5D)
class BreakableTile:
    """Single breakable tile on a platform layer with a 2.0-second decay timer."""

    LIFETIME = 2.0

    def __init__(self, layer_index, col_index):
        self.layer_index = layer_index
        self.col_index = col_index
        self.state = "intact"  # intact | cracking | gone
        self.age = 0.0

    def trigger(self):
        if self.state == "intact":
            self.state = "cracking"

    def update(self, dt):
        if self.state == "cracking":
            self.age += dt
            if self.age >= self.LIFETIME:
                self.state = "gone"

    def is_solid(self):
        return self.state != "gone"

    def progress(self):
        return min(1.0, self.age / self.LIFETIME) if self.state == "cracking" else 0.0


class PlatformLayer:
    """One horizontal 10-tile layer in Standn't's 3-layer stack."""

    NUM_TILES = 10

    def __init__(self, index, base_color):
        self.index = index
        self.base_color = QColor(base_color)
        self.tiles = [BreakableTile(index, c) for c in range(self.NUM_TILES)]

    def tile_at(self, col):
        if 0 <= col < self.NUM_TILES:
            return self.tiles[col]
        return None

    def update(self, dt):
        for tile in self.tiles:
            tile.update(dt)


class StandntCanvas(QWidget):
    """2.5D / isometric stacked 3-layer survival canvas for Standn't."""

    MAX_TIME = 60.0
    LAYER_COLORS = ("#38bdf8", "#a78bfa", "#34d399")

    def __init__(self, on_tick_hud, on_finish):
        super().__init__()
        self.setMinimumSize(780, 430)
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
        self.layers = [PlatformLayer(i, c) for i, c in enumerate(self.LAYER_COLORS)]
        self.player_layer = 0
        self.player_col = 4
        self.player_x = float(self.player_col)
        self.player_y = 0.0
        self.fall_target_layer = 0
        self.held_dir = 0
        self.move_cooldown = 0.0
        self.layers[0].tile_at(self.player_col).trigger()
        self._emit_hud()
        self.update()

    def start(self):
        if self.state == "ready":
            self.state = "playing"
            self._emit_hud()
            self.timer.start()
            self.setFocus()

    def stop(self):
        self.timer.stop()

    def _emit_hud(self):
        pts_preview = int(round(self.elapsed * 10)) + (150 if self.elapsed >= self.MAX_TIME else 0)
        layer_num = min(len(self.layers), self.player_layer + 1)
        self.on_tick_hud(self.elapsed, layer_num, pts_preview, self.state)

    def move_player(self, delta):
        if self.state == "ready":
            self.start()
        if self.state != "playing":
            return
        new_col = self.player_col + delta
        if 0 <= new_col < PlatformLayer.NUM_TILES:
            self.player_col = new_col
            tile = self.layers[self.player_layer].tile_at(self.player_col)
            if not tile.is_solid():
                self._begin_fall()
            else:
                tile.trigger()
            self.update()

    def _begin_fall(self):
        next_layer = self.player_layer + 1
        while next_layer < len(self.layers) and not self.layers[next_layer].tile_at(self.player_col).is_solid():
            next_layer += 1
        self.fall_target_layer = next_layer
        self.state = "falling"

    def _step(self):
        dt = 0.016
        if self.state not in ("playing", "falling"):
            return

        self.elapsed = min(self.MAX_TIME, self.elapsed + dt)

        if self.state == "playing" and self.held_dir != 0:
            self.move_cooldown -= dt
            if self.move_cooldown <= 0:
                self.move_player(self.held_dir)
                self.move_cooldown = 0.14

        for layer in self.layers:
            layer.update(dt)

        self.player_x += (self.player_col - self.player_x) * 0.35

        if self.state == "playing":
            if not self.layers[self.player_layer].tile_at(self.player_col).is_solid():
                self._begin_fall()
        elif self.state == "falling":
            self.player_y += 7.5 * dt
            if self.player_y >= self.fall_target_layer:
                if self.fall_target_layer >= len(self.layers):
                    self._finish(survived=False)
                    return
                self.player_layer = self.fall_target_layer
                self.player_y = float(self.player_layer)
                self.state = "playing"
                self.layers[self.player_layer].tile_at(self.player_col).trigger()

        if self.elapsed >= self.MAX_TIME:
            self._finish(survived=True)
            return

        self._emit_hud()
        self.update()

    def _finish(self, survived):
        self.state = "done"
        self.timer.stop()
        if survived:
            self.elapsed = self.MAX_TIME
        self._emit_hud()
        self.update()
        self.on_finish(self.elapsed, survived)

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

    def _layer_geometry(self, layer_idx, w, h):
        # Perspective depth: lower layers appear slightly narrower/shifted to accentuate 3D stacking
        base_ys = [h * 0.27, h * 0.51, h * 0.75]
        y = base_ys[layer_idx]
        left_x = 70 + layer_idx * 18
        right_x = w - 105 - layer_idx * 18
        slot_w = (right_x - left_x) / PlatformLayer.NUM_TILES
        depth_dx = 34 - layer_idx * 3
        depth_dy = -18 + layer_idx * 1.5
        thickness = 12
        return left_x, y, slot_w, depth_dx, depth_dy, thickness

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#0d1018"))
        bg.setColorAt(1.0, QColor("#171b29"))
        p.fillRect(0, 0, w, h, bg)

        # Draw bottom-to-top for proper 2.5D painter's overlap
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        for li in range(len(self.layers) - 1, -1, -1):
            layer = self.layers[li]
            left_x, ly, slot_w, ddx, ddy, thick = self._layer_geometry(li, w, h)
            tile_w = slot_w - 6

            p.setPen(QColor("#8e98b3"))
            p.drawText(14, int(ly + 8), f"Layer {li + 1}")

            for ci, tile in enumerate(layer.tiles):
                tx = left_x + ci * slot_w + 3
                top_poly = QPolygonF([
                    QPointF(tx, ly),
                    QPointF(tx + tile_w, ly),
                    QPointF(tx + tile_w + ddx, ly + ddy),
                    QPointF(tx + ddx, ly + ddy),
                ])

                if not tile.is_solid():
                    p.setPen(QPen(QColor("#252b3f"), 1, Qt.PenStyle.DashLine))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPolygon(top_poly)
                    continue

                if tile.state == "intact":
                    top_col = layer.base_color
                else:
                    ratio = tile.progress()
                    top_col = QColor(
                        int(251 + (239 - 251) * ratio),
                        int(146 + (68 - 146) * ratio),
                        int(60 + (68 - 60) * ratio),
                    )

                front_poly = QPolygonF([
                    QPointF(tx, ly),
                    QPointF(tx + tile_w, ly),
                    QPointF(tx + tile_w, ly + thick),
                    QPointF(tx, ly + thick),
                ])
                side_poly = QPolygonF([
                    QPointF(tx + tile_w, ly),
                    QPointF(tx + tile_w + ddx, ly + ddy),
                    QPointF(tx + tile_w + ddx, ly + ddy + thick),
                    QPointF(tx + tile_w, ly + thick),
                ])

                # Subtle shadow below tile
                if li < len(self.layers) - 1:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(0, 0, 0, 55))
                    p.drawRoundedRect(QRectF(tx + 4, ly + thick + 10, tile_w, 6), 3, 3)

                p.setPen(QPen(top_col.darker(150), 1))
                p.setBrush(top_col.darker(145))
                p.drawPolygon(front_poly)
                p.setBrush(top_col.darker(180))
                p.drawPolygon(side_poly)
                p.setPen(QPen(top_col.lighter(125), 1.3))
                p.setBrush(top_col)
                p.drawPolygon(top_poly)

                if tile.state == "cracking":
                    # Crack line on top face + decay bar on front bevel
                    p.setPen(QPen(QColor("#fff3e0"), 1.3))
                    p.drawLine(
                        QPointF(tx + tile_w * 0.25, ly + ddy * 0.25),
                        QPointF(tx + tile_w * 0.65 + ddx * 0.5, ly + ddy * 0.75),
                    )
                    rem = max(0.0, 1.0 - tile.progress())
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#ffffff"))
                    p.drawRect(QRectF(tx + 4, ly + thick - 4, (tile_w - 8) * rem, 2.5))

        # Drop zone line
        p.setPen(QPen(QColor("#8b2e3d"), 2, Qt.PenStyle.DashLine))
        p.drawLine(65, int(h * 0.89), w - 65, int(h * 0.89))

        # Compute player 2.5D position interpolated across layers
        l_clamped = min(float(len(self.layers)), max(0.0, self.player_y))
        base_li = min(len(self.layers) - 1, int(l_clamped))
        frac = l_clamped - base_li
        left_x0, ly0, slot_w0, ddx0, ddy0, _ = self._layer_geometry(base_li, w, h)
        if base_li < len(self.layers) - 1:
            left_x1, ly1, slot_w1, ddx1, ddy1, _ = self._layer_geometry(base_li + 1, w, h)
        else:
            left_x1, ly1, slot_w1, ddx1, ddy1 = left_x0, ly0 + 95, slot_w0, ddx0, ddy0

        left_x = left_x0 * (1 - frac) + left_x1 * frac
        ly = ly0 * (1 - frac) + ly1 * frac
        slot_w = slot_w0 * (1 - frac) + slot_w1 * frac
        ddx = ddx0 * (1 - frac) + ddx1 * frac
        ddy = ddy0 * (1 - frac) + ddy1 * frac

        px = left_x + (self.player_x + 0.5) * slot_w + ddx * 0.45
        py = ly + ddy * 0.45

        # Shadow on surface + 3D capsule avatar
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawEllipse(QPointF(px, py + 1), 13, 5)

        p.setPen(QPen(QColor("#ffffff"), 1.8))
        p.setBrush(QColor("#ff4d6d"))
        p.drawRoundedRect(QRectF(px - 11, py - 30, 22, 28), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(px - 4, py - 20), 2.3, 3.0)
        p.drawEllipse(QPointF(px + 4, py - 20), 2.3, 3.0)

        if self.state == "ready":
            p.setBrush(QColor(13, 16, 24, 185))
            p.setPen(QPen(QColor("#303750"), 1))
            p.drawRoundedRect(QRectF(w / 2 - 220, 14, 440, 38), 8, 8)
            p.setPen(QColor("#eef1f7"))
            p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            p.drawText(
                QRectF(w / 2 - 220, 14, 440, 38),
                Qt.AlignmentFlag.AlignCenter,
                "Press A / D or Arrow Keys to Start & Survive!",
            )


class StandntDialog(BaseGameDialog):
    """Playable Standn't 3-layer tile survival window."""

    def __init__(self, customer_id, parent=None):
        super().__init__(customer_id, "Standn't — 3-Layer Tile Survival", parent)

        self.lbl_time = make_label("Time: 0.0s / 60.0s", role="kpi")
        self.lbl_layer = make_label("Layer: 1 / 3", role="title")
        self.lbl_pts = make_label("Points: 0", role="kpi")
        self.hud_layout.addWidget(self.lbl_time)
        self.hud_layout.addStretch()
        self.hud_layout.addWidget(self.lbl_layer)
        self.hud_layout.addStretch()
        self.hud_layout.addWidget(self.lbl_pts)

        self.canvas = StandntCanvas(self._update_hud, self._on_finish)
        self.set_canvas(self.canvas)

        controls = QHBoxLayout()
        controls.addWidget(make_label("Move with A / D or Arrow Keys — tiles break 2.0s after stepping on them.", role="muted"))
        controls.addStretch()
        controls.addWidget(make_button("< Left", lambda: self.canvas.move_player(-1), variant="secondary"))
        controls.addWidget(make_button("Right >", lambda: self.canvas.move_player(1), variant="secondary"))
        self.start_btn = make_button("Start Run", self.canvas.start, variant="success")
        controls.addWidget(self.start_btn)
        self.root_layout.addLayout(controls)

    def _update_hud(self, elapsed, layer, pts, state):
        self.lbl_time.setText(f"Time: {elapsed:.1f}s / 60.0s")
        self.lbl_layer.setText(f"Layer: {layer} / 3")
        self.lbl_pts.setText(f"Points: {pts:,}")
        if hasattr(self, "start_btn"):
            self.start_btn.setEnabled(state == "ready")

    def _on_finish(self, survived_sec, survived_all):
        base_points = int(round(survived_sec * 10)) + (150 if survived_all else 0)
        summary = f"Survival Time: {survived_sec:.1f}s / 60.0s" + (" (+150 Completion Bonus!)" if survived_all else "")
        self.finish_and_record("Standn't", survived_sec, 0, base_points, summary)


# ================================================================== GAME 2: BUCKET LIST (OOP + 3D PERSPECTIVE)
class PerspectiveCourt:
    """Projects 3D court coordinates (x, y, z) onto a 2D pseudo-3D canvas."""

    def project(self, x, y, z, w, h):
        horizon_y = h * 0.27
        scale = 1.0 / (1.0 + max(0.0, z) * 1.45)
        sx = w * 0.5 + x * (w * 0.36) * scale
        floor_sy = horizon_y + (h * 0.65) * scale
        sy = floor_sy - y * (h * 0.13) * scale
        return sx, sy, scale

    def draw(self, p, w, h):
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#0d1018"))
        bg.setColorAt(0.32, QColor("#141927"))
        bg.setColorAt(1.0, QColor("#1b2133"))
        p.fillRect(0, 0, w, h, bg)

        # Court floor trapezoid
        fl = self.project(-1.35, 0.0, 0.0, w, h)
        fr = self.project(1.35, 0.0, 0.0, w, h)
        br = self.project(1.35, 0.0, 1.15, w, h)
        bl = self.project(-1.35, 0.0, 1.15, w, h)
        floor_poly = QPolygonF([QPointF(fl[0], fl[1]), QPointF(fr[0], fr[1]), QPointF(br[0], br[1]), QPointF(bl[0], bl[1])])
        p.setPen(QPen(QColor("#303854"), 2))
        p.setBrush(QColor("#1a2030"))
        p.drawPolygon(floor_poly)

        # Perspective key lane lines
        kl_f = self.project(-0.48, 0.0, 0.0, w, h)
        kr_f = self.project(0.48, 0.0, 0.0, w, h)
        kl_b = self.project(-0.48, 0.0, 1.15, w, h)
        kr_b = self.project(0.48, 0.0, 1.15, w, h)
        p.setPen(QPen(QColor("#2c344f"), 1.5))
        p.drawLine(QPointF(kl_f[0], kl_f[1]), QPointF(kl_b[0], kl_b[1]))
        p.drawLine(QPointF(kr_f[0], kr_f[1]), QPointF(kr_b[0], kr_b[1]))

        # Free-throw line in perspective
        ft_l = self.project(-0.48, 0.0, 0.45, w, h)
        ft_r = self.project(0.48, 0.0, 0.45, w, h)
        p.drawLine(QPointF(ft_l[0], ft_l[1]), QPointF(ft_r[0], ft_r[1]))


class Hoop:
    """3D-positioned backboard, foreshortened rim, and swaying net."""

    def __init__(self, x=0.0, y=2.45, z=1.0, rim_radius=0.25):
        self.x = x
        self.y = y
        self.z = z
        self.rim_radius = rim_radius
        self.net_sway = 0.0

    def trigger_swish(self):
        self.net_sway = 1.0

    def update(self, dt):
        if self.net_sway > 0:
            self.net_sway = max(0.0, self.net_sway - dt * 2.4)

    def shift_position(self):
        self.x = random.choice([-0.28, -0.14, 0.0, 0.14, 0.28])

    def collide_and_score(self, ball, prev_y):
        # Backboard collision plane behind rim
        board_z = self.z + self.rim_radius + 0.05
        if ball.vz > 0 and ball.z >= board_z - 0.04 and ball.z <= board_z + 0.12:
            if abs(ball.x - self.x) <= 0.58 and (self.y - 0.15) <= ball.y <= (self.y + 1.15):
                ball.z = board_z - 0.04
                ball.vz = -abs(ball.vz) * 0.55
                ball.vy *= 0.85

        # Rim ring collision when near rim height & depth
        dist_xz = math.hypot(ball.x - self.x, ball.z - self.z)
        if abs(ball.y - self.y) < 0.14 and abs(dist_xz - self.rim_radius) < 0.09:
            nx = (ball.x - self.x) / max(1e-4, dist_xz)
            nz = (ball.z - self.z) / max(1e-4, dist_xz)
            ball.vx += nx * 0.35
            ball.vz = -ball.vz * 0.45 + nz * 0.25
            ball.vy = abs(ball.vy) * 0.45

        # Score detection: crossing downward through rim plane inside opening
        if (
            not ball.scored_this_shot
            and ball.vy < 0
            and prev_y >= self.y >= ball.y
            and dist_xz <= self.rim_radius * 0.90
        ):
            ball.scored_this_shot = True
            self.trigger_swish()
            return True
        return False

    def draw(self, p, court, w, h):
        # Pole
        pole_top = court.project(self.x, self.y + 0.2, self.z + 0.34, w, h)
        pole_bot = court.project(self.x, 0.0, self.z + 0.34, w, h)
        p.setPen(QPen(QColor("#485270"), 6))
        p.drawLine(QPointF(pole_top[0], pole_top[1]), QPointF(pole_bot[0], pole_bot[1]))

        # Backboard
        board_z = self.z + self.rim_radius + 0.05
        tl = court.project(self.x - 0.56, self.y + 1.05, board_z, w, h)
        br = court.project(self.x + 0.56, self.y - 0.10, board_z, w, h)
        board_rect = QRectF(tl[0], tl[1], br[0] - tl[0], br[1] - tl[1])
        p.setPen(QPen(QColor("#e9ecf4"), 2.5))
        p.setBrush(QColor(30, 36, 54, 230))
        p.drawRoundedRect(board_rect, 4, 4)

        # Shooter's square
        sq_tl = court.project(self.x - 0.20, self.y + 0.58, board_z, w, h)
        sq_br = court.project(self.x + 0.20, self.y + 0.05, board_z, w, h)
        p.setPen(QPen(QColor("#ff6b87"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(sq_tl[0], sq_tl[1], sq_br[0] - sq_tl[0], sq_br[1] - sq_tl[1]))

        # Foreshortened elliptical rim
        rim_c = court.project(self.x, self.y, self.z, w, h)
        rim_edge = court.project(self.x + self.rim_radius, self.y, self.z, w, h)
        rx = abs(rim_edge[0] - rim_c[0])
        ry = max(5.0, rx * 0.34)

        # Swaying 3D net
        sway = math.sin(self.net_sway * 10.0) * 5.0 * self.net_sway
        net_bot_y = rim_c[1] + rx * 1.15
        p.setPen(QPen(QColor("#cfd5e6"), 1.3))
        for i in range(7):
            t = i / 6.0
            top_x = (rim_c[0] - rx) + t * (2 * rx)
            bot_x = (rim_c[0] - rx * 0.52 + sway) + t * (rx * 1.04)
            p.drawLine(QPointF(top_x, rim_c[1]), QPointF(bot_x, net_bot_y))
        p.drawLine(
            QPointF(rim_c[0] - rx * 0.72 + sway * 0.5, (rim_c[1] + net_bot_y) / 2),
            QPointF(rim_c[0] + rx * 0.72 + sway * 0.5, (rim_c[1] + net_bot_y) / 2),
        )

        # Rim ring
        p.setPen(QPen(QColor("#ff5c38"), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(rim_c[0], rim_c[1]), rx, ry)


class Ball:
    """3D projectile ball scaling smoothly with depth along a parabolic arc."""

    GRAVITY = 9.8

    def __init__(self, x=0.0, y=1.15, z=0.05):
        self.x = x
        self.y = y
        self.z = z
        self.vx = 0.0
        self.vy = 0.0
        self.vz = 0.0
        self.active = False
        self.scored_this_shot = False

    def launch(self, start_x, target_x, power):
        self.x = start_x
        self.y = 1.15
        self.z = 0.05
        scale = 0.68 + power * 0.48
        self.vx = ((target_x - start_x) / 0.95) * scale
        self.vy = 6.02 * scale
        self.vz = 1.00 * scale
        self.active = True
        self.scored_this_shot = False

    def step(self, dt):
        prev_y = self.y
        self.vy -= self.GRAVITY * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.z += self.vz * dt
        return prev_y

    def draw(self, p, court, w, h):
        # Floor shadow for 3D depth clarity
        sh = court.project(self.x, 0.0, self.z, w, h)
        sh_r = max(4.0, 17.0 * sh[2])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 95))
        p.drawEllipse(QPointF(sh[0], sh[1]), sh_r, sh_r * 0.35)

        bx, by, sc = court.project(self.x, self.y, self.z, w, h)
        r = max(5.5, 19.0 * sc)
        p.setPen(QPen(QColor("#7a2e10"), 1.6))
        p.setBrush(QColor("#f97316"))
        p.drawEllipse(QPointF(bx, by), r, r)
        # Basketball seam highlight
        p.setPen(QPen(QColor("#ffd2a8"), 1.0))
        p.drawArc(QRectF(bx - r * 0.65, by - r * 0.65, r * 1.3, r * 1.3), 35 * 16, 110 * 16)


class BucketListCanvas(QWidget):
    """Pseudo-3D arcade basketball shooting canvas for Bucket List (single try round)."""

    ROUND_SECONDS = 45.0

    def __init__(self, on_tick_hud, on_finish):
        super().__init__()
        self.setMinimumSize(780, 430)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.on_tick_hud = on_tick_hud
        self.on_finish = on_finish

        self.court = PerspectiveCourt()
        self.hoop = Hoop()
        self.ball = Ball()

        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._step)
        self.reset_game()

    def reset_game(self):
        self.state = "playing"
        self.time_left = self.ROUND_SECONDS
        self.hoops_scored = 0
        self.streak = 0
        self.base_points = 0
        self.shooter_x = 0.0
        self.aim_x = 0.0

        self.charging = False
        self.power = 0.0
        self.power_dir = 1.0

        self.popup_text = "Hold SPACE or Left Mouse Button to charge & shoot!"
        self.popup_color = QColor("#cfd5e6")
        self.popup_timer = 3.0

        self.ball.active = False
        self._emit_hud()
        self.timer.start()
        self.setFocus()

    def stop(self):
        self.timer.stop()

    def _emit_hud(self):
        self.on_tick_hud(self.time_left, self.hoops_scored, self.streak, self.base_points)

    def _begin_charge(self):
        if self.state != "playing" or self.ball.active:
            return
        self.charging = True
        self.power = 0.15
        self.power_dir = 1.0

    def _release_shot(self):
        if not self.charging or self.state != "playing" or self.ball.active:
            self.charging = False
            return
        self.charging = False
        self.ball.launch(self.shooter_x, self.hoop.x + self.aim_x, self.power)
        self._emit_hud()

    def _step(self):
        dt = 0.016
        if self.state != "playing":
            return

        self.time_left = max(0.0, self.time_left - dt)
        self.hoop.update(dt)
        if self.popup_timer > 0:
            self.popup_timer = max(0.0, self.popup_timer - dt)

        if self.charging:
            self.power += self.power_dir * 1.15 * dt
            if self.power >= 1.0:
                self.power = 1.0
                self.power_dir = -1.0
            elif self.power <= 0.12:
                self.power = 0.12
                self.power_dir = 1.0

        if self.ball.active:
            prev_y = self.ball.step(dt)
            if self.hoop.collide_and_score(self.ball, prev_y):
                self.hoops_scored += 1
                self.streak += 1
                bonus = min(self.streak - 1, 5) * 10
                earned = 30 + bonus
                self.base_points += earned
                self.popup_text = f"SWISH! +{earned} pts" + (f" (x{self.streak})" if self.streak > 1 else "")
                self.popup_color = QColor("#5cf28e")
                self.popup_timer = 1.3
                if self.hoops_scored >= 2:
                    self.hoop.shift_position()
                    self.shooter_x = random.choice([-0.22, 0.0, 0.22])
                    self.aim_x = 0.0

            if self.ball.y <= 0.0 or self.ball.z > 1.65 or self.ball.z < -0.2:
                if not self.ball.scored_this_shot:
                    self.streak = 0
                    self.popup_text = "Miss! Aim for the green zone."
                    self.popup_color = QColor("#ffb347")
                    self.popup_timer = 1.0
                self.ball.active = False

        if self.time_left <= 0.0 and not self.ball.active:
            self.state = "done"
            self.timer.stop()
            self._emit_hud()
            self.update()
            self.on_finish(self.hoops_scored, self.base_points)
            return

        self._emit_hud()
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._begin_charge()
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_A):
            self.aim_x = max(-0.25, self.aim_x - 0.06)
        elif event.key() in (Qt.Key.Key_Right, Qt.Key.Key_D):
            self.aim_x = min(0.25, self.aim_x + 0.06)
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

        self.court.draw(p, w, h)
        self.hoop.draw(p, self.court, w, h)

        # Dotted 3D arc preview while charging
        if self.charging:
            scale = 0.68 + self.power * 0.48
            vx = ((self.hoop.x + self.aim_x - self.shooter_x) / 0.95) * scale
            vy = 6.02 * scale
            vz = 1.00 * scale
            p.setPen(QPen(QColor("#ff8fa3"), 1.6))
            for i in range(1, 10):
                t = i * 0.055
                ax = self.shooter_x + vx * t
                ay = 1.15 + vy * t - 0.5 * Ball.GRAVITY * t * t
                az = 0.05 + vz * t
                sx, sy, sc = self.court.project(ax, ay, az, w, h)
                r = max(1.5, 4.0 * sc)
                p.drawEllipse(QPointF(sx, sy), r, r)

        # Foreground held ball or in-flight 3D ball
        if self.ball.active:
            self.ball.draw(p, self.court, w, h)
        else:
            idle_ball = Ball(self.shooter_x, 1.15, 0.05)
            idle_ball.draw(p, self.court, w, h)

        # Power Meter on left
        bar_x, bar_y, bar_w, bar_h = 24, 90, 22, 240
        p.setPen(QPen(QColor("#303750"), 2))
        p.setBrush(QColor("#1a1e2b"))
        p.drawRoundedRect(bar_x, bar_y, bar_w, bar_h, 6, 6)
        sweet_top = bar_y + int(bar_h * (1 - 0.74))
        sweet_h = int(bar_h * (0.74 - 0.60))
        p.fillRect(bar_x + 2, sweet_top, bar_w - 4, sweet_h, QColor(92, 242, 142, 70))
        if self.charging or self.power > 0:
            fill_h = int(bar_h * self.power)
            col = QColor("#5cf28e") if 0.60 <= self.power <= 0.74 else QColor("#ff4d6d")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(bar_x + 3, bar_y + bar_h - fill_h + 2, bar_w - 6, max(2, fill_h - 4), 4, 4)
        p.setPen(QColor("#9aa3b8"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(14, bar_y - 8, "POWER")

        if self.popup_timer > 0 and self.popup_text:
            p.setPen(self.popup_color)
            p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            p.drawText(QRectF(0, 16, w, 34), Qt.AlignmentFlag.AlignCenter, self.popup_text)


class BucketListDialog(BaseGameDialog):
    """Playable Bucket List 3D-perspective basketball window."""

    def __init__(self, customer_id, parent=None):
        super().__init__(customer_id, "Bucket List — 3D Arcade Hoops", parent)

        self.lbl_time = make_label("Time: 45s", role="kpi")
        self.lbl_hoops = make_label("Hoops Scored: 0", role="title")
        self.lbl_streak = make_label("Streak: 0", role="warn")
        self.lbl_pts = make_label("Points: 0", role="kpi")
        for w in (self.lbl_time, self.lbl_hoops, self.lbl_streak, self.lbl_pts):
            self.hud_layout.addWidget(w)
            self.hud_layout.addStretch()

        self.canvas = BucketListCanvas(self._update_hud, self._on_finish)
        self.set_canvas(self.canvas)

        self.root_layout.addWidget(
            make_label(
                "Hold SPACE or Left Mouse Button to charge power into the green zone, then release to shoot!",
                role="muted",
            )
        )

    def _update_hud(self, time_left, hoops_scored, streak, pts):
        self.lbl_time.setText(f"Time: {int(math.ceil(time_left))}s")
        self.lbl_hoops.setText(f"Hoops Scored: {hoops_scored}")
        self.lbl_streak.setText(f"Streak: {streak}")
        self.lbl_pts.setText(f"Points: {pts:,}")

    def _on_finish(self, hoops_scored, base_points):
        summary = f"Hoops Scored in One Try: {hoops_scored}"
        self.finish_and_record("Bucket List", 0.0, hoops_scored, base_points, summary)
