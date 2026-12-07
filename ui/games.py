import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QMessageBox, QVBoxLayout
)

import db
from ui.theme import make_button, make_label


PROJECT_ROOT = Path(__file__).resolve().parent.parent
GAMES_DIR = PROJECT_ROOT / "games"


def detect_platform_key() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _candidate_filenames(game_key: str, platform_key: str):
    if game_key == "standnt":
        bases = ["Standnt", "Standn't", "standnt"]
    else:
        bases = ["BucketList", "Bucket List", "bucketlist", "bucket_list"]

    names = []
    if platform_key == "windows":
        for b in bases:
            names.append(f"{b}.exe")
            names.append(b)
    else:
        for b in bases:
            names.append(f"{b}.x86_64")
            names.append(f"{b}.x86")
            names.append(b)
    return names


def find_game_executable(game_key: str, platform_key: str | None = None) -> Path | None:
    """Locate the platform-appropriate Godot binary for Standn't or Bucket List."""
    plat = platform_key or detect_platform_key()
    sub = "standnt" if game_key == "standnt" else "bucketlist"
    names = _candidate_filenames(game_key, plat)

    search_dirs = [
        GAMES_DIR / sub,
        GAMES_DIR,
        PROJECT_ROOT / sub,
        PROJECT_ROOT,
        Path.home() / "Games" / sub,
        Path.home() / "Games",
    ]

    for directory in search_dirs:
        if not directory.exists() or not directory.is_dir():
            continue
        for name in names:
            candidate = directory / name
            if candidate.exists() and candidate.is_file():
                return candidate

    return None


def _godot_userdata_dirs() -> list[Path]:
    """Candidate Godot user:// directories across Linux and Windows."""
    dirs: list[Path] = []
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        if appdata:
            base = Path(appdata) / "Godot" / "app_userdata"
            if base.exists():
                dirs.append(base)
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        base = Path(xdg_data) / "godot" / "app_userdata"
        if base.exists():
            dirs.append(base)

    expanded: list[Path] = []
    for base in dirs:
        try:
            for sub in base.iterdir():
                if sub.is_dir():
                    expanded.append(sub)
        except OSError:
            pass
    return expanded


def _parse_cfg_file(cfg_path: Path) -> dict[str, str]:
    """Parse simple key=value lines from a Godot ConfigFile (.cfg)."""
    values: dict[str, str] = {}
    try:
        with open(cfg_path, "r", encoding="utf-8", errors="replace") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith(";") or line.startswith("#") or line.startswith("["):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    values[k.strip()] = v.strip().strip('"')
    except OSError:
        pass
    return values


class ExternalGodotGameDialog(QDialog):
    """Launches the Godot executable and records high-score progress directly into SQLite."""

    def __init__(self, customer_id: str, game_key: str, db_game_name: str, title: str, parent=None):
        super().__init__(parent)
        self.customer_id = customer_id
        self.game_key = game_key
        self.db_game_name = db_game_name
        self.platform_key = detect_platform_key()
        self.exe_path: Path | None = find_game_executable(self.game_key, self.platform_key)
        self.process: subprocess.Popen | None = None
        self.recorded = False
        self.launch_timestamp = time.time()

        fd, tmp_name = tempfile.mkstemp(prefix="targetbites_score_", suffix=".json")
        os.close(fd)
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        self.result_file = Path(tmp_name)

        self.setWindowTitle(title)
        self.resize(560, 260)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        plat_label = "Windows (.exe)" if self.platform_key == "windows" else "Linux (.x86_64 / binary)"
        lay.addWidget(make_label(f"{title}  [{plat_label}]", role="title"))

        self.lbl_path = make_label("", role="muted")
        self.lbl_path.setWordWrap(True)
        lay.addWidget(self.lbl_path)

        self.lbl_status = make_label("Ready to launch external Godot executable.", role="kpi")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        self.btn_browse = make_button("Locate Executable...", self._browse_executable, variant="secondary")
        self.btn_launch = make_button("Launch Game", self._launch_process, variant="success")
        self.btn_close = make_button("Close", self.reject, variant="secondary")
        btn_row.addWidget(self.btn_browse)
        btn_row.addWidget(self.btn_launch)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)

        self._refresh_path_label()

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(350)
        self.poll_timer.timeout.connect(self._poll_process)

        if self.exe_path and self.exe_path.exists():
            QTimer.singleShot(120, self._launch_process)

    def _refresh_path_label(self):
        if self.exe_path and self.exe_path.exists():
            self.lbl_path.setText(f"Executable: {self.exe_path}")
        else:
            sub = "standnt" if self.game_key == "standnt" else "bucketlist"
            if self.game_key == "bucketlist":
                expected = f"games/{sub}/" + ("BucketList.exe" if self.platform_key == "windows" else "BucketList.x86_64")
            else:
                expected = f"games/{sub}/" + ("Standnt.exe" if self.platform_key == "windows" else "Standnt.x86_64")
            self.lbl_path.setText(
                f"Executable not found yet for {self.platform_key}. Place it at: {PROJECT_ROOT / expected}"
            )

    def _browse_executable(self):
        start_dir = str(GAMES_DIR if GAMES_DIR.exists() else PROJECT_ROOT)
        chosen, _ = QFileDialog.getOpenFileName(self, f"Select {self.db_game_name} Executable", start_dir)
        if chosen:
            self.exe_path = Path(chosen)
            self._refresh_path_label()
            self._launch_process()

    def _launch_process(self):
        if not self.exe_path or not self.exe_path.exists():
            msg = (
                f"Could not find the {self.platform_key} executable for {self.db_game_name}.\n"
                f"Place it in {GAMES_DIR} or click 'Locate Executable...'."
            )
            QMessageBox.warning(self, "Executable Missing", msg)
            return

        if self.process and self.process.poll() is None:
            return

        if self.platform_key == "linux":
            try:
                os.chmod(self.exe_path, 0o755)
            except OSError:
                pass

        if self.result_file.exists():
            try:
                self.result_file.unlink()
            except OSError:
                pass

        self.launch_timestamp = time.time()
        env = os.environ.copy()
        env["TARGETBITES_RESULT_FILE"] = str(self.result_file)
        env["TARGETBITES_CUSTOMER_ID"] = str(self.customer_id)
        env["TARGETBITES_GAME_NAME"] = self.db_game_name

        cmd = [str(self.exe_path), "--tb-result-file", str(self.result_file)]
        print(f"[GODOT LAUNCH] game={self.db_game_name!r} exe={self.exe_path} cmd={cmd}", flush=True)
        try:
            self.process = subprocess.Popen(cmd, cwd=str(self.exe_path.parent), env=env)
        except Exception as exc:
            print(f"[GODOT LAUNCH ERROR] {exc}", flush=True)
            QMessageBox.critical(self, "Launch Error", f"Failed to start {self.exe_path.name}:\n{exc}")
            return

        self.btn_launch.setEnabled(False)
        self.lbl_status.setText(f"{self.db_game_name} is running (PID {self.process.pid})...")
        self.poll_timer.start()

    def _poll_process(self):
        if self.process is None:
            self.poll_timer.stop()
            return
        code = self.process.poll()
        if code is not None:
            self.poll_timer.stop()
            self.btn_launch.setEnabled(True)
            self.lbl_status.setText(f"{self.db_game_name} exited. Syncing high score to SQLite...")
            self._sync_score_to_sqlite()

    def _read_bridge_result(self):
        """Read explicit result JSON written by Godot hook if present."""
        if not self.result_file.exists():
            return None
        try:
            with open(self.result_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            survival = float(data.get("survival_time_sec", data.get("survival_time", 0.0)))
            hoops = int(data.get("hoops_scored", data.get("buckets_scored", data.get("score", 0))))
            base_pts = data.get("base_points", None)
            if base_pts is None:
                if self.db_game_name == "Standn't":
                    base_pts = int(round(survival * 10.0))
                else:
                    base_pts = hoops * 120
            return max(0.0, round(survival, 1)), max(0, hoops), max(0, int(base_pts))
        except Exception:
            return None

    def _read_godot_highscore_cfg(self):
        """Read high-score data saved by Godot ConfigFile (e.g. user://bucketlist_highscore.cfg)."""
        candidates: list[Path] = []
        if self.exe_path:
            candidates.append(self.exe_path.parent / "bucketlist_highscore.cfg")
            candidates.append(self.exe_path.parent / "standnt_highscore.cfg")
        for app_dir in _godot_userdata_dirs():
            candidates.append(app_dir / "bucketlist_highscore.cfg")
            candidates.append(app_dir / "standnt_highscore.cfg")

        best_buckets = 0
        best_time = 0.0
        found_any = False

        for cfg in candidates:
            if not cfg.exists() or not cfg.is_file():
                continue
            kv = _parse_cfg_file(cfg)
            if not kv:
                continue
            found_any = True
            for k, v in kv.items():
                kl = k.lower()
                try:
                    if "bucket" in kl or "hoop" in kl or "best" in kl or "score" in kl:
                        val_i = int(float(v))
                        if val_i > best_buckets:
                            best_buckets = val_i
                    if "time" in kl or "survival" in kl:
                        val_f = float(v)
                        if val_f > best_time:
                            best_time = val_f
                except ValueError:
                    continue

        if not found_any:
            return None

        if self.db_game_name == "Standn't":
            return round(best_time, 1), 0, int(round(best_time * 10.0))
        return 0.0, best_buckets, best_buckets * 120

    def _sync_score_to_sqlite(self):
        self._debug_score_sources()
        if self.recorded:
            self.accept()
            return

        parsed = self._read_bridge_result()
        if parsed is None:
            parsed = self._read_godot_highscore_cfg()
        print(
            f"[GAME SESSION END] customer={self.customer_id} game={self.db_game_name!r} "
            f"exe={self.exe_path} parsed={parsed}",
            flush=True,
        )

        conn = db.connect()
        try:
            existing_recs = db.customer_records(conn, self.customer_id)
            if parsed is not None:
                survival_time_sec, hoops_scored, base_points = parsed
            else:
                elapsed_sec = max(1.0, round(time.time() - self.launch_timestamp, 1))
                if self.db_game_name == "Standn't":
                    survival_time_sec = elapsed_sec
                    hoops_scored = 0
                    base_points = int(round(survival_time_sec * 10.0))
                else:
                    survival_time_sec = 0.0
                    hoops_scored = max(0, int(existing_recs["max_hoops"]))
                    base_points = hoops_scored * 120

            res = db.record_game_session(
                conn,
                self.customer_id,
                self.db_game_name,
                survival_time_sec,
                hoops_scored,
                base_points,
            )
            updated_recs = db.customer_records(conn, self.customer_id)
            print(
                f"[GAME SESSION RECORDED] session_id={res['session_id']} "
                f"survival={survival_time_sec} hoops={hoops_scored} base_points={base_points} "
                f"points_earned={res['points_earned']} wallet={res['new_wallet']}",
                flush=True,
            )
        except Exception as exc:
            QMessageBox.warning(self, "SQLite Sync Error", f"Could not save game score to SQLite:\n{exc}")
            return
        finally:
            conn.close()

        self.recorded = True
        if self.db_game_name == "Standn't":
            summary = f"Survival Time: {survival_time_sec:.1f}s  |  High Score: {updated_recs['max_time']:.1f}s"
        else:
            summary = f"Buckets Scored: {hoops_scored}  |  High Score: {updated_recs['max_hoops']} buckets"

        lines = [
            f"Game: {self.db_game_name}",
            summary,
            f"Points Earned: +{res['points_earned']:,} pts ({res['multiplier']:g}x {res['new_tier']} bonus)",
            f"Wallet Balance: {res['new_wallet']:,} pts",
        ]
        if res.get("promoted"):
            lines.append(f"Rank Up! {res['old_tier']} -> {res['new_tier']}")
        if res.get("unlocked_deal"):
            lines.append(f"Voucher Unlocked: {res['unlocked_deal']} ({res['voucher_id']})")

        QMessageBox.information(self, f"{self.db_game_name} — Recorded to SQLite", "\n".join(lines))
        self.accept()

    def closeEvent(self, event):
        self.poll_timer.stop()
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
            except OSError:
                pass
        if self.result_file.exists():
            try:
                self.result_file.unlink()
            except OSError:
                pass
        super().closeEvent(event)

    def _debug_score_sources(self):
        print(f"[DEBUG] game={self.db_game_name!r} exe={self.exe_path}", flush=True)
        print(f"[DEBUG] result_file={self.result_file} exists={self.result_file.exists()}", flush=True)
        if self.result_file.exists():
            try:
                print("[DEBUG] result_file content:", self.result_file.read_text(encoding="utf-8"), flush=True)
            except Exception as e:
                print("[DEBUG] result_file read error:", e, flush=True)

        candidates = []
        if self.exe_path:
            candidates.append(self.exe_path.parent / "bucketlist_highscore.cfg")
            candidates.append(self.exe_path.parent / "standnt_highscore.cfg")
        for app_dir in _godot_userdata_dirs():
            candidates.append(app_dir / "bucketlist_highscore.cfg")
            candidates.append(app_dir / "standnt_highscore.cfg")

        for cfg in candidates:
            if cfg.exists():
                print(f"[DEBUG] found cfg={cfg} parsed_kv={_parse_cfg_file(cfg)}", flush=True)


class StandntDialog(ExternalGodotGameDialog):
    """Launches Standn't for the active platform and syncs score to SQLite."""

    def __init__(self, customer_id, parent=None):
        super().__init__(
            customer_id=customer_id,
            game_key="standnt",
            db_game_name="Standn't",
            title="Standn't — External Godot Build",
            parent=parent,
        )


class BucketListDialog(ExternalGodotGameDialog):
    """Launches Bucket List for the active platform and syncs score to SQLite."""

    def __init__(self, customer_id, parent=None):
        super().__init__(
            customer_id=customer_id,
            game_key="bucketlist",
            db_game_name="Bucket List",
            title="Bucket List — External Godot Build",
            parent=parent,
        )


