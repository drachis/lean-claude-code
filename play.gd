extends SceneTree
## The Godot side of play.py, run from outside the game: godot --path GAME --script play.gd -- steps.json FOLDER
## The autoloads and the scene are loaded in the order of a normal start; then this does the steps.

const PICTURES := 6
const HEIGHT := 720
const BYTES := 100_000

var _todo: Array = []       # [seconds, verb, args...], in order of time
var _out := ""
var _time := -1.0           # not started: the main scene is not there yet
var _shots := 0
var _saving := 0

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	_todo = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	_out = args[1]
	_open(args[2] if args.size() > 2 else "")

func _open(main: String) -> void:
	if main == "":
		main = str(ProjectSettings.get_setting("application/run/main_scene", ""))
	var scene: PackedScene = load(main) if main != "" else null
	if scene == null:
		print("PLAY problem: the scene could not be loaded: '%s'" % main)
		quit(1)
		return
	# as in a normal start: the scene is there before the autoloads are ready, and some look at it to know how the game began
	var node := scene.instantiate()
	root.add_child(node)
	current_scene = node

func _process(_delta: float) -> bool:
	var now := Time.get_ticks_msec() / 1000.0
	if _time < 0:
		if current_scene == null:
			return false
		_time = now
		print("PLAY window %d %d" % [root.get_visible_rect().size.x, root.get_visible_rect().size.y])
		_controls()
	while _todo and _todo[0][0] <= now - _time:
		if _todo[0][1] == "quit" and _saving > 0:
			break
		var step: Array = _todo.pop_front()
		_do(step)
		if step[1] in ["click", "rightclick", "key"]:
			break       # one press a frame, and its release comes on a later one, so that a game that polls sees it
	return false

func _do(s: Array) -> void:
	var when := String.num(s[0])
	match s[1]:
		"click", "rightclick":
			var at := Vector2(s[2], s[3])
			_mouse(at)
			_button(at, true, s[1] == "rightclick")
			_todo.push_front([s[0], "unclick", s[2], s[3], s[1] == "rightclick"])      # let go on the next frame
			print("PLAY %s %s %d %d" % [when, s[1], at.x, at.y])
		"unclick": _button(Vector2(s[2], s[3]), false, s[4])
		"move":
			_mouse(Vector2(s[2], s[3]))
			print("PLAY %s move %d %d" % [when, s[2], s[3]])
		"key":
			if not _key(s[2], true):
				print("PLAY problem: %s: there is no key named '%s'" % [when, s[2]])
				return
			if s[3] > 0:
				_later([s[0] + s[3], "unkey", s[2]])
			else:
				_todo.push_front([s[0], "unkey", s[2]])
			print("PLAY %s key %s%s" % [when, s[2], " held %s s" % String.num(s[3]) if s[3] > 0 else ""])
		"unkey": _key(s[2], false)
		"look":
			print("PLAY %s look" % when)
			_look(root)
		"shot": _shot(when)
		"quit":
			print("PLAY done")
			quit()

## What the game itself says its keys are for, by the names the key step takes, so that nobody has to guess.
func _controls() -> void:
	var out: PackedStringArray = []
	for action in InputMap.get_actions():
		if action.begins_with("ui_"):
			continue        # the engine's own
		var by := _by(action)
		if by:
			out.append("%s: %s" % [action, " or ".join(by)])
	if out:
		print("PLAY controls: " + "; ".join(out).left(1500))

func _by(action: StringName) -> PackedStringArray:
	var by: PackedStringArray = []
	for e in InputMap.action_get_events(action):
		if e is InputEventKey:
			by.append("key " + OS.get_keycode_string(e.keycode if e.keycode != KEY_NONE else e.physical_keycode))
		elif e is InputEventMouseButton and e.button_index in [MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT]:
			by.append("click" if e.button_index == MOUSE_BUTTON_LEFT else "rightclick")
	return by

func _later(s: Array) -> void:
	var i := 0
	while i < _todo.size() and (_todo[i][0] <= s[0] and _todo[i][1] != "quit" or _todo[i][0] < s[0]):
		i += 1
	_todo.insert(i, s)

## Through Input, as the real mouse: a game may wait for the event or ask Input each frame. It takes places in the window's pixels.
func _send(e: InputEventMouse) -> void:
	e.position = root.get_final_transform() * e.position
	e.global_position = e.position
	Input.parse_input_event(e)

func _mouse(at: Vector2) -> void:
	var e := InputEventMouseMotion.new()
	e.position = at
	e.global_position = at
	_send(e)

func _button(at: Vector2, down: bool, right: bool) -> void:
	var e := InputEventMouseButton.new()
	e.button_index = MOUSE_BUTTON_RIGHT if right else MOUSE_BUTTON_LEFT
	e.button_mask = (MOUSE_BUTTON_MASK_RIGHT if right else MOUSE_BUTTON_MASK_LEFT) if down else 0
	e.pressed = down
	e.position = at
	e.global_position = at
	_send(e)

func _key(named: String, down: bool) -> bool:
	var e := InputEventKey.new()
	e.keycode = OS.find_keycode_from_string(named)
	e.physical_keycode = e.keycode
	e.pressed = down
	if e.keycode == KEY_NONE:
		return false
	Input.parse_input_event(e)
	return true

func _look(n: Node) -> void:
	if n is Control and n.is_visible_in_tree():
		var text: String = str(n.get("text")) if n.get("text") != null else ""
		if text != "" or n is BaseButton:
			var at: Vector2 = n.get_global_transform_with_canvas() * (n.size / 2)
			print("PLAY   %s %s at %d %d" % [n.get_class(), JSON.stringify(text.left(80)), at.x, at.y])
	for c in n.get_children():
		_look(c)

## The picture is the size of the window's coordinates, so that a place in it can be clicked, but not over HEIGHT high.
func _shot(when: String) -> void:
	if _shots == PICTURES:
		print("PLAY problem: %s: no picture, %d is the most for one run" % [when, PICTURES])
		return
	_shots += 1
	_saving += 1
	var n := _shots
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var size := root.get_visible_rect().size
	var scale := minf(1.0, HEIGHT / size.y)
	image.convert(Image.FORMAT_RGB8)
	image.resize(roundi(size.x * scale), roundi(size.y * scale), Image.INTERPOLATE_LANCZOS)
	var quality := 0.85
	var data := image.save_jpg_to_buffer(quality)
	while data.size() > BYTES and quality > 0.35:
		quality -= 0.1
		data = image.save_jpg_to_buffer(quality)
	FileAccess.open(_out.path_join("%d.jpg" % n), FileAccess.WRITE).store_buffer(data)
	print("PLAY %s shot: picture %d, %dx%d%s" % [when, n, image.get_width(), image.get_height(),
		"" if scale == 1.0 else ", multiply a place in it by %.3f to click there" % (1.0 / scale)])
	_saving -= 1
