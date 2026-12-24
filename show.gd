extends "play.gd"
## The Godot side of show.py: a person plays, and what they did and what changed goes into a file, a row for a change:
## godot --path GAME --script show.gd -- FILE SCENE [SECONDS]

const EVERY := 6            # frames between two looks: a tenth of a second
const NOISE := 25           # a value that changes more often than this is a clock or a wobble, not something that happened

var _file: FileAccess
var _n := 0
var _end := 0.0
var _known := {}            # instance id: [node, its name for people, {property: value}]
var _changes := {}          # "script.property": how often
var _me: Node2D
var _was: Array = [null, null]
var _scene := ""

func _initialize() -> void:
	var a := OS.get_cmdline_user_args()
	_file = FileAccess.open(a[0], FileAccess.WRITE)
	_end = float(a[2]) if a.size() > 2 else 0.0
	root.title = "Your turn: %s (recorded; close the window when you are done)" % a[1].get_file().get_basename()
	_open(a[1])

func _process(_delta: float) -> bool:
	return false

func _physics_process(_delta: float) -> bool:
	_n += 1
	if _n == 5 and not _end:    # a person needs the keyboard once they click it; it still does not jump to the front
		DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_NO_FOCUS, false)
	if _end and _n > _end * 60:
		quit()
	if _n % EVERY == 0 and current_scene:
		_watch()
	return false

func _row(row: Dictionary) -> void:
	row["t"] = snappedf(_n / 60.0, 0.1)
	_file.store_line(JSON.stringify(row))
	_file.flush()

func _watch() -> void:
	if current_scene.scene_file_path != _scene:
		_scene = current_scene.scene_file_path
		_known = {}
		_row({"scene": _scene.trim_prefix("res://")})
	if not is_instance_valid(_me) or not _me.is_inside_tree():
		_me = get_first_node_in_group("player") as Node2D
		if _me == null:
			_me = current_scene.find_child("Player", true, false) as Node2D
	var keys: Array = []
	for action: StringName in InputMap.get_actions():
		if not String(action).begins_with("ui_") and Input.is_action_pressed(action):
			keys.append(String(action))
	var me: Variant = _where(_me) if _me else null
	if [me, keys] != _was:
		_was = [me, keys]
		_row({"me": me, "keys": keys})
	var there := {}
	if _n % 30 == 0:            # what is new or gone, twice a second, as it takes a walk through everything
		_walk(root, there)
		for id: int in _known.keys():
			if not there.has(id):
				if not _known[id][1].contains("@"):         # what the game makes and throws away by itself is no loss
					_row({"gone": _known[id][1], "script": _known[id][3]})
				_known.erase(id)
	for id: int in _known:
		var n: Variant = _known[id][0]
		if is_instance_valid(n):
			_compare(n, _known[id])

func _walk(n: Node, there: Dictionary) -> void:
	var s: Script = n.get_script()
	if s and s.resource_path.begins_with("res://") and not s.resource_path.begins_with("res://addons/"):
		there[n.get_instance_id()] = true
		if not _known.has(n.get_instance_id()):
			var name := String(current_scene.get_path_to(n)) if current_scene.is_ancestor_of(n) else String(n.get_path())
			_known[n.get_instance_id()] = [n, name, _values(n, s), s.resource_path.trim_prefix("res://")]
	for c in n.get_children():
		_walk(c, there)

func _values(n: Node, s: Script) -> Dictionary:
	var out := {}
	for p: Dictionary in s.get_script_property_list():
		if p.usage & PROPERTY_USAGE_SCRIPT_VARIABLE and p.type in [TYPE_BOOL, TYPE_INT, TYPE_FLOAT, TYPE_STRING, TYPE_STRING_NAME]:
			out[p.name] = n.get(p.name)
	return out

func _compare(n: Node, known: Array) -> void:
	for p: String in known[2]:
		var now: Variant = n.get(p)
		if now == known[2][p] or typeof(now) == typeof(known[2][p]) and now is float and is_equal_approx(now, known[2][p]):
			continue
		var often := "%s.%s" % [known[3], p]
		_changes[often] = _changes.get(often, 0) + 1
		if _changes[often] <= NOISE + 1:
			_row({"of": known[1], "script": known[3], "what": p, "was": known[2][p], "now": now, "at": _where(n) if n is Node2D else null})
		known[2][p] = now

func _where(n: Node2D) -> Array:
	return [roundi(n.global_position.x), roundi(n.global_position.y)]
