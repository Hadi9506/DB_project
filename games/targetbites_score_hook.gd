extends Node
# Optional Godot 4 helper script: call TargetBitesBridge.write_score(survival_time_sec, hoops_scored, base_points)
# when a run finishes so the PyQt6 app automatically reads the score and saves it to SQLite.

func write_score(survival_time_sec: float, hoops_scored: int, base_points: int = -1) -> void:
	var out_path := OS.get_environment("TARGETBITES_RESULT_FILE")
	if out_path.is_empty():
		for arg in OS.get_cmdline_user_args():
			if arg.begins_with("--tb-result-file="):
				out_path = arg.substr("--tb-result-file=".length())

	if out_path.is_empty():
		var args := OS.get_cmdline_args()
		for i in range(args.size() - 1):
			if args[i] == "--tb-result-file":
				out_path = args[i + 1]

	if out_path.is_empty():
		out_path = ProjectSettings.globalize_path("user://targetbites_last_result.json")

	var computed_pts := base_points
	if computed_pts < 0:
		computed_pts = int(round(survival_time_sec * 10.0)) if hoops_scored == 0 else hoops_scored * 120

	var payload := {
		"survival_time_sec": survival_time_sec,
		"hoops_scored": hoops_scored,
		"base_points": computed_pts,
	}
	var file := FileAccess.open(out_path, FileAccess.WRITE)
	if file:
		file.store_string(JSON.stringify(payload))
		file.close()
