extends "play.gd"
## The Godot side of bot.py: godot --path GAME --fixed-fps 60 --script bot.gd -- PORT FOLDER [SCENE]
## The game stands still until bot.py says how many frames to go on, so a run is the same however busy the computer is.

var _link := StreamPeerTCP.new()
var _said := ""
var _queue: Array = []      # what bot.py asked, one list of orders to a line
var _answers: Array = []
var _frames := 0
var _asked := false
var _hold := {}             # node name: {property: value}, set before the node is ready
var _held: Array = []

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	_out = args[1]
	_link.connect_to_host("127.0.0.1", int(args[0]))
	seed(1)         # what is left to chance falls the same way each time, as far as the game uses the common dice
	var hold := _out.path_join("hold.json")
	if FileAccess.file_exists(hold):
		_hold = JSON.parse_string(FileAccess.get_file_as_string(hold))
		node_added.connect(_on_added)
	_open(args[2] if args.size() > 2 else "")

func _on_added(n: Node) -> void:
	var wanted: Dictionary = _hold.get(String(n.name), {})
	for what: String in wanted:
		if what in n:
			var v: Variant = wanted[what]
			n.set(what, Vector2(v[0], v[1]) if v is Array else v)
			_held.append("%s.%s" % [n.name, what])

func _process(_delta: float) -> bool:
	if _frames > 0:
		_frames -= 1
		return false
	while true:
		if _queue.is_empty():
			if _asked:
				_link.put_data((JSON.stringify(_answers) + "\n").to_utf8_buffer())
				_answers = []
			if not _listen():
				quit()
				return false
			_asked = true
		var order: Array = _queue.pop_front()
		if order[0] == "frames":
			_frames = int(order[1]) - 1
			_answers.append(null)
			return false
		_answers.append(_obey(order))
	return false

## Goes to another scene, the way the game itself does if by names its autoload and method for that.
func _go(scene: String, by: Array) -> bool:
	var switcher := root.get_node_or_null(NodePath(by[0])) if by.size() == 2 else null
	if switcher and switcher.has_method(by[1]):
		switcher.call(by[1], scene)
		return true
	return change_scene_to_file(scene) == OK

func _listen() -> bool:
	while not _said.contains("\n"):
		_link.poll()
		if _link.get_status() in [StreamPeerTCP.STATUS_NONE, StreamPeerTCP.STATUS_ERROR]:
			return false
		if _link.get_status() == StreamPeerTCP.STATUS_CONNECTED and _link.get_available_bytes() > 0:
			_said += _link.get_utf8_string(_link.get_available_bytes())
		else:
			OS.delay_usec(100)
	_queue = JSON.parse_string(_said.get_slice("\n", 0))
	_said = _said.substr(_said.find("\n") + 1)
	return true

func _obey(o: Array) -> Variant:
	match o[0]:
		"down": return _key(o[1], true)
		"up": return _key(o[1], false)
		"mouse": _mouse(Vector2(o[1], o[2]))
		"button": _button(Vector2(o[1], o[2]), o[3], o[4])
		"state": return _state()
		"at": return o.slice(1).map(_at)
		"value":
			var n := root.get_node_or_null(o[1])
			return _plain(n.get_indexed(NodePath(o[2])) if n else null)
		"nodes": return _nodes(root, o[1], [])
		"stick": return _stick(o[1])
		"go": return _go(o[1], o[2])
		"rays": return _rays(int(o[1]), o[2])
		"pong": return _pong(int(o[1]), float(o[2]), o[3], float(o[4]), int(o[5]), o[6])
		"around": return _around(Vector2(o[1], o[2]), o[3])
		"held": return _held
		"axis":
			var way: PackedStringArray = o[1].split("/", true, 1)
			var n := root.find_child(way[0], true, false)
			if n and way.size() > 1:
				n = n.get_node_or_null(way[1])
			var v: Variant = n.get_indexed(NodePath(o[2])) if n else null
			return v if v is bool or v is float or v is int or v == null else str(v)
		"drawn": return _drawn(root, [])
		"grid": return _grid(o[1], Vector2(o[2], o[3]), int(o[4]), o[5])
		"shot", "calm":
			var back: Array = _calm(root, []) if o[0] == "calm" else []
			if back:
				RenderingServer.force_draw(false)
			var image := root.get_texture().get_image()
			for b: Array in back:
				b[0].set(b[1], b[2])
			var moods := {}
			for b: Array in back:
				moods[("%s/%s" % [b[0].owner.name, b[0].name] if b[0].owner else String(b[0].name)) if b[0] is Node else "the environment"] = true
			image.convert(Image.FORMAT_RGB8)
			image.resize(int(root.get_visible_rect().size.x), int(root.get_visible_rect().size.y))
			image.save_png(_out.path_join(o[1]))
			return moods.keys()
	return null

## Takes light, weather and other moods off the picture; gives [what, property, value] to put them back. No time passes in the game.
func _calm(n: Node, back: Array) -> Array:
	var set_to := func(on: Object, what: String, v: Variant) -> void:
		if on.get(what) != v:
			back.append([on, what, on.get(what)])
			on.set(what, v)
	if n is CanvasModulate:
		set_to.call(n, "color", Color.WHITE)
	elif n is WorldEnvironment and n.environment:
		for what: String in ["adjustment_enabled", "glow_enabled", "fog_enabled"]:
			set_to.call(n.environment, what, false)
	elif n is Light2D:
		set_to.call(n, "enabled", false)
	elif n is GPUParticles2D or n is CPUParticles2D or _drifts(n):
		set_to.call(n, "visible", false)
	for c in n.get_children():
		_calm(c, back)
	return back

## Lies over most of the screen and moves by itself: clouds, fog, rain.
func _drifts(n: Node) -> bool:
	if not (n is ColorRect or n is TextureRect or n is Sprite2D) or not n.is_visible_in_tree() or not n.material is ShaderMaterial:
		return false
	var by: Shader = n.material.shader
	if by == null or not by.code.contains("TIME"):
		return false
	if n.get_parent() is Parallax2D and n.get_parent().repeat_size != Vector2.ZERO:       # a tile, laid out over the whole screen
		return true
	var screen := root.get_visible_rect()
	var box: Rect2 = n.get_global_transform_with_canvas() * (n.get_rect() if n is Sprite2D else Rect2(Vector2.ZERO, n.size))
	return box.intersection(screen).get_area() > screen.get_area() * 0.6

## A value of the game as JSON can hold it: a node as its path.
func _plain(v: Variant) -> Variant:
	if v is Vector2 or v is Vector2i:
		return [v.x, v.y]
	if v is Node:
		return str(v.get_path())
	if v is Array or typeof(v) >= TYPE_PACKED_BYTE_ARRAY:
		return Array(v).map(_plain)
	return v if v is bool or v is float or v is int or v == null else str(v)

## For each line, x1, y1, x2, y2 in one long list: 1 if something in those collision layers is in the way.
func _rays(layers: int, lines: Array) -> String:
	var space := root.world_2d.direct_space_state
	var ask := PhysicsRayQueryParameters2D.new()
	ask.collision_mask = layers
	var out := PackedStringArray()
	for i in range(0, lines.size(), 4):
		ask.from = Vector2(lines[i], lines[i + 1])
		ask.to = Vector2(lines[i + 2], lines[i + 3])
		out.append("1" if space.intersect_ray(ask) else "0")
	return "".join(out)

## Tilts a stick of a game controller as far as each action says, from 0 to 1. False if no stick does these actions.
func _stick(actions: Dictionary) -> bool:
	var tilt := {}
	for action: String in actions:
		for e in InputMap.action_get_events(action) if InputMap.has_action(action) else []:
			if e is InputEventJoypadMotion:
				tilt[e.axis] = tilt.get(e.axis, 0.0) + signf(e.axis_value) * actions[action]
				break
	for axis: int in tilt:
		var e := InputEventJoypadMotion.new()
		e.axis = axis as JoyAxis
		e.axis_value = tilt[axis]
		Input.parse_input_event(e)
	return not tilt.is_empty()

## What the game has at a place, seen or not: walls, areas that hurt or trigger something, bodies.
func _around(at: Vector2, reach: float) -> Array:
	var circle := CircleShape2D.new()
	circle.radius = reach
	var ask := PhysicsShapeQueryParameters2D.new()
	ask.shape = circle
	ask.transform = Transform2D(0, at)
	ask.collide_with_areas = true
	ask.collision_mask = 0xFFFFFFFF
	var out := []
	for hit: Dictionary in root.world_2d.direct_space_state.intersect_shape(ask, 24):
		var n: Node = hit.collider
		if not n.is_in_group("player"):
			out.append({"path": str(n.get_path()), "class": n.get_class(), "layers": n.get("collision_layer"), "made_by": _made_by(n)})
	return out

## Where a square of this size flies that bounces off everything on these layers: for each start [x, y, its way x, y] the points where it turns,
## [x, y, which box or -1]. boxes: [x, y, half] of what it also hits, though it is on no layer; one with a fourth value ends the flight.
## No flight between two bounces is longer than far. Where it ends without hitting anything is the last point, with -2.
func _pong(layers: int, size: float, starts: Array, far: float, most: int, boxes: Array) -> Array:
	var space := root.world_2d.direct_space_state
	var ask := PhysicsShapeQueryParameters2D.new()
	var square := RectangleShape2D.new()
	square.size = Vector2(size, size)
	ask.shape = square
	ask.collision_mask = layers
	var out := []
	for st: Array in starts:
		var at := Vector2(st[0], st[1])
		var way := Vector2(st[2], st[3]).normalized()
		var turns := []
		for _i in most:
			ask.transform = Transform2D(0.0, at)
			ask.motion = way * far
			var part := space.cast_motion(ask)
			var gone := part[0] * far
			var normal := Vector2.ZERO
			var met: Object = null      # what stopped it
			if part[1] < 1.0:
				ask.transform = Transform2D(0.0, at + way * (part[1] * far + 0.5))
				ask.motion = Vector2.ZERO
				var rest := space.get_rest_info(ask)
				normal = rest.normal if rest else -way
				met = instance_from_id(rest.collider_id) if rest else null
			var which := -1
			for k in boxes.size():
				var b: Array = boxes[k]
				var d := at - Vector2(b[0], b[1])
				var into := -INF
				var past := INF
				var side := Vector2.ZERO
				for axis in 2:
					var half: float = b[2] + size / 2.0
					if absf(way[axis]) < 0.0001:
						if absf(d[axis]) >= half:
							past = -INF
						continue
					var t: float = (-signf(way[axis]) * half - d[axis]) / way[axis]
					if t > into:
						into = t
						side = Vector2.ZERO
						side[axis] = -signf(way[axis])
					past = minf(past, (signf(way[axis]) * half - d[axis]) / way[axis])
				if into >= 0.0 and into < past and into < gone:
					gone = into
					normal = side
					which = k
			if which < 0 and met is Node2D:      # a target may be solid itself, and wider than its box
				for k in boxes.size():
					if (met as Node2D).global_position.distance_to(Vector2(boxes[k][0], boxes[k][1])) < boxes[k][2]:
						which = k
			at += way * gone
			if normal == Vector2.ZERO:
				turns.append([at.x, at.y, -2])
				break
			turns.append([at.x, at.y, which])
			if which >= 0 and boxes[which].size() > 3:
				break
			if way.dot(normal) < 0.0:
				way = way.bounce(normal)
			at += normal * 0.5
		out.append(turns)
	return out

## The nodes of a class, or with a script of this name, whether they can be seen or not.
func _nodes(n: Node, what: String, out: Array) -> Array:
	var by: Script = n.get_script()
	var is_one := n.is_class(what)
	while by and not is_one:
		is_one = by.get_global_name() == what or by.resource_path.get_file() == what
		by = by.get_base_script()
	if is_one:
		out.append(str(n.get_path()))
	for c in n.get_children():
		_nodes(c, what, out)
	return out

func _at(path: String) -> Variant:
	var n := root.get_node_or_null(path) as Node2D
	return [n.global_position.x, n.global_position.y] if n else null

## What there is: things of the game with where they are, and what can be read.
func _state() -> Dictionary:
	var things := []
	var texts := []
	_gather(root, things, texts)
	var controls := {}
	for action in InputMap.get_actions():
		var by := _by(action)
		if by and not action.begins_with("ui_"):
			controls[action] = by
	return {"scene": current_scene.scene_file_path if current_scene else "", "things": things, "texts": texts, "controls": controls,
		"size": [root.get_visible_rect().size.x, root.get_visible_rect().size.y], "paused": paused}

func _gather(n: Node, things: Array, texts: Array) -> void:
	if n is CanvasItem and not n.is_visible_in_tree():
		return
	if n is Node2D and n != current_scene and (n.scene_file_path != "" or n.get_script() or n is CollisionObject2D):
		var at: Vector2 = n.get_global_transform_with_canvas().origin
		things.append({"name": str(n.name), "path": str(n.get_path()), "class": n.get_class(), "groups": n.get_groups().map(func(g): return str(g)),
			"at": [n.global_position.x, n.global_position.y], "screen": [at.x, at.y], "made_by": _made_by(n),
			"of": str(n.owner.get_path()) if n.owner and n.owner != current_scene and n.scene_file_path == "" else str(n.get_path())})
	elif n is Control and n.get("text"):
		var at: Vector2 = n.get_global_transform_with_canvas() * (n.size / 2)
		if root.get_visible_rect().has_point(at) and n.modulate.a > 0.1:
			texts.append({"text": str(n.get("text")), "screen": [at.x, at.y], "button": n is BaseButton, "path": str(n.get_path())})
	for c in n.get_children():
		_gather(c, things, texts)

## The files a thing comes from: its own script and scene, or those of what it is part of.
func _made_by(n: Node) -> Array:
	var out := []
	while n and n != root and out.size() < 3:
		for path in [n.get_script().resource_path if n.get_script() else "", n.scene_file_path]:
			if path.begins_with("res://") and path.trim_prefix("res://") not in out:
				out.append(path.trim_prefix("res://"))
		n = n.get_parent()
	return out

## Everything that is drawn, with its box on the screen, to tell what a changed place in the picture belongs to.
func _drawn(n: Node, out: Array) -> Array:
	if n is CanvasItem and not n.is_visible_in_tree():
		return out
	var box := Rect2()
	if n is Control and n is not Container and n.get_class() != "Control":        # those only hold others
		box = Rect2(Vector2.ZERO, n.size)
	elif n is AnimatedSprite2D and n.sprite_frames and n.sprite_frames.has_animation(n.animation) and n.sprite_frames.get_frame_count(n.animation) > 0:
		var picture: Texture2D = n.sprite_frames.get_frame_texture(n.animation, n.frame)
		if picture:
			box = Rect2(n.offset - (picture.get_size() / 2 if n.centered else Vector2.ZERO), picture.get_size())
	elif n is Node2D and n.has_method("get_rect"):
		box = n.get_rect()
	if box.has_area():
		box = n.get_global_transform_with_canvas() * box
		if box.intersects(root.get_visible_rect()):
			out.append({"path": str(n.get_path()), "class": n.get_class(), "box": [box.position.x, box.position.y, box.size.x, box.size.y], "made_by": _made_by(n)})
	for c in n.get_children():
		_drawn(c, out)
	return out

## Where a body fits, asked of the game's own physics: rows of 0 and 1 (blocked) around a place.
func _grid(path: String, middle: Vector2, reach: int, cell: float) -> Array:
	var body := root.get_node_or_null(path) as CollisionObject2D
	var out := []
	if body == null or body.get_shape_owners().is_empty():
		return out
	var owner_id := body.get_shape_owners()[0]
	var ask := PhysicsShapeQueryParameters2D.new()
	ask.shape = body.shape_owner_get_shape(owner_id, 0)
	ask.collision_mask = body.collision_mask
	ask.exclude = [body.get_rid()]
	var offset := body.global_transform.basis_xform(body.shape_owner_get_transform(owner_id).origin)
	var space := body.get_world_2d().direct_space_state
	for y in range(-reach, reach + 1):
		var row := ""
		for x in range(-reach, reach + 1):
			ask.transform = Transform2D(0, middle + Vector2(x, y) * cell + offset)
			row += "1" if space.intersect_shape(ask, 1) else "0"
		out.append(row)
	return out
