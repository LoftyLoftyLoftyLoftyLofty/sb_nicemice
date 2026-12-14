#!/usr/bin/env python3
# Builds Vulpendium lore entry payloads for the mod's objects, for review before anything is posted.
import argparse, base64, glob, html, io, json, os, re, sys
from PIL import Image

VANILLA_SPECIES = ["apex", "avian", "floran", "glitch", "human", "hylotl", "novakid"]
NEVER = re.compile(r"(?!)")

# What differs between the mods this documents.
PROFILES = {
	"nicemice": {
		"MOD": os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
		"TITLE": "Nicemice",
		"SPECIES": VANILLA_SPECIES + ["nicemice"],
		"TILESET": "nicemice_objects.json",
		"SHIPS": "ships/nicemice",
		# Internal plumbing held back until it has been spot checked.
		"DEFERRED": re.compile(r"^nicemice_(byosdisablespacegen|delayedzerogspawner|shipconfirmupgrade|shipdungeonspawner|shipmetamaterialsremover|shipspaceboundary|shiphull_.*)$"),
		"DUNGEON_PLACES": [
			(r"nicemice_cargoship", "[[M.A.U.S. Cargo Ship]] space encounters"),
			(r"nicemice_T(\d+)ship.*", "the tier {0} Nicemice player ship"),
			(r"nicemice_byos", "the Nicemice BYOS ship"),
		],
		"GUESS_PLACES": False,
		# Player ship dungeons, which count as the ship tiers they build.
		"SHIP_DUNGEONS": [(r"nicemice_T(\d+)ship.*", "T{0}"), (r"nicemice_byos", "BYOS")],
		# Builder and developer objects nobody comes across in play: what their pages say instead of where they're found.
		"DEVELOPER": {
			"nicemice_avoidmarker": "Developer item.",
			"nicemice_avoidmarker_left": "Developer item.",
			"nicemice_avoidmarker_right": "Developer item.",
			"nicemice_configdrivenspawner": "Only available through admin commands.",
		},
		"CRAFTED": {
			"nicemice_flag": "Crafted from empty hands and most crafting stations, like any other Starbound flag.",
		},
		# Pictures picked by hand.
		"PICTURES": {"nicemice_redbluelight": "nicemice_redbluelightceiling.png"},
		"ON_ONLY": re.compile(r"nicemice_targetscreen_.*"),
		"CRAFTING_GROUPS": {"rail": "the Rail Station"},
		"SHOPS": {},
		"BIOMES": {},
		"RENAMED": {},
		"LINK_AS": {},
	},
	"irisil": {
		"MOD": os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "loftyloftyloftyloftylofty", "sb_irisil")),
		"TITLE": "Project Irisil",
		"SPECIES": VANILLA_SPECIES,
		"TILESET": "irisil.json",
		"SHIPS": None,
		"DEFERRED": NEVER,
		"DUNGEON_PLACES": [
			(r"lofty_irisil_irisamerchant", "the Outpost"),
			(r"lidv_shizu_.*", "Shizubelle villages"),
			(r"lidv_ruins1_.*", "village ruins"),
			(r"glitchvillage", "Glitch villages"),
			(r"challengerooms", "challenge rooms"),
			# Test and template maps nobody visits.
			(r"lofty_irisil_dynamicvillage_test.*|lidv_mostlyflat_\d+", ""),
			(r"hylotloceancity", "Hylotl underwater cities"),
			(r"dungeoncrawler|lofty_irisil_dungeoncrawler", "Glitch dungeon crawler castles"),
			(r"lofty_irisil_challengerooms_pickmeup", "the Pick Me Up challenge room"),
			(r"lofty_irisil_challengerooms_threadtheneedle", "the Thread The Needle challenge room"),
			(r"lofty_irisil_bastetdungeon", "the [[Grand Pyramid]]"),
			(r"lofty_irisil_alpacairisillair", "the Alpaca irisil lair"),
			(r"lofty_irisil_fleshlair", "the flesh irisil lair"),
			(r"lofty_irisil_eyehoard", "irisil eye hoards"),
			(r"lofty_irisil_techchallenge_irisamorph", "the [[Irisa Morph Tech Challenge Mission]]"),
			(r"lofty_irisil_fisheye", "the Fisheye space encounter"),
			(r"lofty_irisil_miniknoglab", "the Miniknog Asteroid"),
			(r"lofty_irisil_spacestation_exoticanimals", "Exotic Animal Goods space stations"),
		],
		"GUESS_PLACES": True,
		"SHIP_DUNGEONS": [],
		"DEVELOPER": {
			"lofty_irisil_modfriendlynpcspawner": "Developer item.",
			"lofty_irisil_villagebuildingspawner": "Developer item.",
		},
		"CRAFTED": {},
		"PICTURES": {},
		"ON_ONLY": NEVER,
		"CRAFTING_GROUPS": {},
		"SHOPS": {"lofty_irisil_irishop": "Traded for at the [[Irisa Merchant (Object)|Irisa Merchant]] in the Outpost.", "lofty_irisil_irishop_special": "Traded for at the [[Irisa Merchant (Object)|Irisa Merchant]] in the Outpost."},
		"BIOMES": {r".*corelayer": "planet core layers"},
		# Page names that would clash with the world's character pages.
		# Drops name the species by its plural, the name of its page.
		"LINK_AS": {"Irisa": "Irisil"},
		"RENAMED": {"lofty_irisil_bastetnpc": "Bastet (Object)", "lofty_irisil_irisamerchantv1": "Irisa Merchant (Object)", "lofty_irisil_scleramite": "Scleramite (Jar)"},
	},
}
globals().update(PROFILES["nicemice"])
CARGO_SHIP = "M.A.U.S. Cargo Ship"
VANILLA = os.environ.get("VANILLA_ASSETS")

# How long an on or off state, or an open or closed container, holds in an animated picture.
HOLD = 3.0
TICK = 1 / 60


# An empty place means the dungeon isn't mentioned.
def dungeon_place(name):
	return next((place.format(*m.groups()) for pattern, place in DUNGEON_PLACES if (m := re.fullmatch(pattern, name))), None)


# Dungeons with no name in the table are written as a readable version of their id, and flagged.
def guessed_place(name):
	words = re.sub(r"^lofty_irisil_|^lidv_", "", name)
	words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", words).replace("_", " ")
	return f"the {words} dungeon"

KINDS = {
	"decorative": "decorative object",
	"storage": "storage container",
	"fridgeStorage": "refrigerated storage container",
	"nicemice_heatedStorage": "heated storage container",
	"furniture": "furniture",
	"light": "light",
	"wire": "wired object",
	"spawner": "spawner",
	"trap": "trap",
	"teleportMarker": "teleport marker",
	"teleporter": "teleporter",
	"railPoint": "rail stop",
	"actionFigure": "figurine",
	"door": "door",
	"bug": "bug",
}

NAME_WORDS = {"bg": "Background", "fg": "Foreground", "npc": "NPC", "noanchor": "No Anchor"}


def strip_comments(text):
	out, i, n, quoted = [], 0, len(text), False
	while i < n:
		c = text[i]
		if quoted:
			out.append(c)
			if c == "\\":
				out.append(text[i + 1])
				i += 2
				continue
			if c == '"':
				quoted = False
		elif c == '"':
			quoted = True
			out.append(c)
		elif text.startswith("//", i):
			while i < n and text[i] != "\n":
				i += 1
			continue
		elif text.startswith("/*", i):
			i = text.index("*/", i) + 2
			continue
		else:
			out.append(c)
		i += 1
	return re.sub(r",(\s*[\]}])", r"\1", "".join(out))


def load(path):
	with open(path, encoding="utf-8-sig") as f:
		return json.loads(strip_comments(f.read()), strict=False)


def rel(path):
	return os.path.relpath(path, MOD)


def objects():
	found = []
	for path in sorted(glob.glob(os.path.join(MOD, "objects", "**", "*.object"), recursive=True)):
		found.append((path, load(path)))
	return found


# Which dungeons place each object, through the mod's own object tileset.
MAPS = {}


def part_file(dungeon, file):
	return os.path.normpath(os.path.join(MOD, file.lstrip("/")) if file.startswith("/") else os.path.join(os.path.dirname(dungeon), file))


def patch_ops(patch):
	for op in patch:
		yield from patch_ops(op) if isinstance(op, list) else [op]


def tileset_props():
	path = os.path.join(MOD, "tilesets", TILESET)
	tileset = load(path) if os.path.exists(path) else {}
	return tileset.get("tileproperties", {}) if isinstance(tileset.get("tileproperties"), dict) else {}, tileset.get("tiles") if isinstance(tileset.get("tiles"), dict) else {}


def placements():
	props_by_tile, _ = tileset_props()
	by_tile = {int(k): v.get("object") for k, v in props_by_tile.items() if v.get("object")}
	parts = {}
	for dungeon in glob.glob(os.path.join(MOD, "dungeons", "**", "*.dungeon"), recursive=True):
		meta = load(dungeon)
		name = meta["metadata"]["name"]
		for part in meta.get("parts", []):
			kind, file = part["def"]
			if kind == "tmx":
				for f in [file] if isinstance(file, str) else file:
					parts[part_file(dungeon, f)] = name
	for patch in glob.glob(os.path.join(MOD, "dungeons", "**", "*.dungeon.patch"), recursive=True):
		name = os.path.basename(patch)[:-len(".dungeon.patch")]
		for op in patch_ops(load(patch)):
			value = op.get("value")
			if isinstance(value, dict) and isinstance(value.get("def"), list) and value["def"][0] == "tmx":
				for f in [value["def"][1]] if isinstance(value["def"][1], str) else value["def"][1]:
					parts[part_file(patch, f)] = name
	MAPS.update(parts)
	placed = {}
	for path, dungeon in parts.items():
		if not os.path.exists(path):
			continue
		tmx = load(path)
		first = next((t["firstgid"] for t in tmx.get("tilesets", []) if t.get("source", "").replace("\\/", "/").endswith("tilesets/" + TILESET)), None)
		for layer in tmx.get("layers", []):
			for obj in layer.get("objects", []) or []:
				props = obj.get("properties") or {}
				props = {p["name"]: p.get("value") for p in props} if isinstance(props, list) else props
				gid = (obj.get("gid") or 0) & 0x1FFFFFFF
				name = props.get("object") or (by_tile.get(gid - first) if first is not None else None)
				if name:
					placed.setdefault(name, set()).add(dungeon)
	return placed


# Which player ship tiers build each object in, from the block key colours in each tier's blocks image.
def ship_tiers():
	tiers = {}
	if not SHIPS:
		return tiers
	ships = os.path.join(MOD, SHIPS)
	for structure in glob.glob(os.path.join(ships, "*.structure")):
		config = load(structure)
		key_file, _, key_path = config["blockKey"].partition(":")
		keys = load(os.path.join(ships, key_file))
		for part in filter(None, key_path.split(".")):
			keys = keys[part]
		by_colour = {tuple(k["value"]): k["object"] for k in keys if k.get("object")}
		raw = Image.open(os.path.join(ships, config["blockImage"])).convert("RGBA").tobytes()
		pixels = {tuple(raw[i:i + 4]) for i in range(0, len(raw), 4)}
		tier = re.sub(r"^nicemice", "", os.path.splitext(os.path.basename(structure))[0])
		for colour, name in by_colour.items():
			if colour in pixels:
				tiers.setdefault(name, set()).add(tier)
	return tiers


# The picture each object shows in the Tiled editor, where it has one made for that.
def previews():
	props_by_tile, tiles = tileset_props()
	shown = {}
	for tile, props in sorted(props_by_tile.items(), key=lambda t: int(t[0])):
		image = (tiles.get(tile) or {}).get("image")
		if props.get("object") and image and os.path.basename(image).startswith("tiled"):
			file = os.path.normpath(os.path.join(MOD, "tilesets", image))
			if not red_outlined(file):
				shown.setdefault(props["object"], file)
	return shown


# Tiled-only markers are outlined in pure red.
def red_outlined(file):
	image = Image.open(file).convert("RGBA")
	w, h = image.size
	edge = [image.getpixel((x, y)) for x in range(w) for y in (0, h - 1)] + [image.getpixel((x, y)) for y in range(h) for x in (0, w - 1)]
	edge = [p for p in edge if p[3]]
	return bool(edge) and sum(p[0] > 200 and p[1] < 60 and p[2] < 60 for p in edge) * 2 > len(edge)


def merchants():
	sold = {}
	for path in glob.glob(os.path.join(MOD, "npcs", "*merchantpools.config.patch")):
		for op in patch_ops(load(path)):
			if op.get("op") != "add" or not isinstance(op.get("value"), list):
				continue
			pool = op["path"].strip("/")
			for _, entries in op["value"]:
				for entry in entries:
					sold.setdefault(entry["item"]["name"], set()).add(pool)
	return sold


# Treasure pools holding each item, directly or through pools inside pools.
def treasure():
	pools = {}
	for path in glob.glob(os.path.join(MOD, "treasure", "*.treasurepools")):
		pools.update(load(path))
	contains = {}
	# Patches that add items or whole pools to the base game's pools.
	for path in glob.glob(os.path.join(MOD, "treasure", "*.treasurepools.patch")):
		for op in patch_ops(load(path)):
			if op.get("op") != "add":
				continue
			pool = op["path"].strip("/").split("/")[0]
			for entry in re.findall(r"""\{'item': (?:'([^']+)'|\['([^']+)'|\{'name': '([^']+)')""", repr(op.get("value"))):
				contains.setdefault(next(filter(None, entry)), set()).add(pool)
			for inner in re.findall(r"\{'pool': '([^']+)'", repr(op.get("value"))):
				contains.setdefault("pool:" + inner, set()).add(pool)
	for pool, levels in pools.items():
		for _, level in levels:
			for section in ("fill", "pool"):
				for entry in level.get(section, []):
					if "item" in entry:
						item = entry["item"]
						contains.setdefault(item if isinstance(item, str) else item[0] if isinstance(item, list) else item["name"], set()).add(pool)
					elif "pool" in entry:
						contains.setdefault("pool:" + entry["pool"], set()).add(pool)
	def up(key, seen):
		for pool in contains.get(key, ()):
			if pool not in seen:
				seen.add(pool)
				up("pool:" + pool, seen)
		return seen
	return {key: up(key, set()) for key in contains if not key.startswith("pool:")}


def recipes():
	made = {}
	for path in glob.glob(os.path.join(MOD, "recipes", "**", "*.recipe"), recursive=True):
		recipe = load(path)
		made.setdefault(recipe["output"]["item"], set()).update(g for g in recipe.get("groups", []) if g not in ("all", "plain"))
		COSTS.setdefault(recipe["output"]["item"], recipe.get("input", []))
	return made


COSTS = {}


# In-game names of the mod's own items; base game ones stay as their ids.
def item_names():
	names = {}
	for path in glob.glob(os.path.join(MOD, "**", "*.*"), recursive=True):
		if path.endswith((".object", ".item", ".activeitem", ".consumable", ".augment", ".thrownitem", ".currency", ".instrument", ".back", ".chest", ".legs", ".head", ".liqitem", ".matitem", ".beamaxe", ".flashlight", ".harvestingtool", ".miningtool", ".painttool", ".wiretool", ".inspectiontool", ".tillingtool", ".codex", ".monstertype")):
			try:
				data = load(path)
			except (ValueError, UnicodeDecodeError):
				continue
			key = data.get("itemName") or data.get("objectName") or data.get("type") or (data.get("id") and data["id"] + "-codex")
			if key and data.get("shortdescription") or (key and data.get("title")):
				names[key] = data.get("shortdescription") or data.get("title")
	return names


# Which monsters drop each treasure pool, and which dungeons hold containers filled from it.
def loot_sources(place_of_map, items):
	sources = {}
	for path in glob.glob(os.path.join(MOD, "monsters", "**", "*.monstertype"), recursive=True):
		monster = load(path)
		pools = set()
		for entry in monster.get("dropPools") or []:
			pools.update([entry] if isinstance(entry, str) else entry.values() if isinstance(entry, dict) else [])
		for pool in pools:
			sources.setdefault(pool, set()).add(("monster", monster.get("shortdescription") or items.get(monster["type"], monster["type"])))
	for path, dungeon in place_of_map.items():
		if os.path.exists(path):
			with open(path, encoding="utf-8-sig") as f:
				text = f.read().replace('\\"', '"')
			for listed in re.findall(r'treasurePools"\s*:\s*\[([^\]]*)\]', text):
				for pool in re.findall(r'"([^"]+)"', listed):
					sources.setdefault(pool, set()).add(("dungeon", dungeon))
	return sources


# Objects that biomes scatter about, by biome file.
def biome_objects():
	placed = {}
	for path in glob.glob(os.path.join(MOD, "biomes", "**", "*.biome*"), recursive=True):
		biome = re.sub(r"\.biome(\.patch)?$", "", os.path.basename(path))
		with open(path, encoding="utf-8-sig") as f:
			text = f.read()
		for name in re.findall(r'\[\s*[\d.]+\s*,\s*"([^"]+)"\s*\]', text):
			placed.setdefault(name, set()).add(biome)
	return placed


_sheets = {}


# A sprite sheet with its frame boxes by name, in sheet order.
def sheet(path):
	if path not in _sheets:
		image = Image.open(path).convert("RGBA")
		stem = os.path.splitext(path)[0]
		# Starbound looks for the sheet's own .frames, then default.frames in its folder and each folder above it.
		folders = [os.path.dirname(path)]
		while folders[-1] != MOD and os.path.dirname(folders[-1]) != folders[-1] and folders[-1].startswith(MOD):
			folders.append(os.path.dirname(folders[-1]))
		candidates = [stem + ".frames"] + [os.path.join(d, "default.frames") for d in folders]
		# Base-game assets mirrored at their own paths stand in for what the mod leaves to the base game.
		if VANILLA:
			candidates += [os.path.join(VANILLA, os.path.relpath(d, MOD), "default.frames") for d in folders]
		frames_file = next((f for f in candidates if os.path.exists(f)), None)
		boxes, aliases = {}, {}
		# Armour icon sheets use the base game's layout: head, chest, pants and back.
		if not frames_file and os.path.basename(path) == "icons.png" and image.size == (64, 16):
			boxes = {name: (x * 16, 0, x * 16 + 16, 16) for x, name in enumerate(("head", "chest", "pants", "back"))}
		if frames_file:
			frames = load(frames_file)
			aliases = frames.get("aliases") or {}
			grid = frames.get("frameGrid")
			if grid:
				w, h = grid["size"]
				cols, rows = grid.get("dimensions", [1, 1])
				names = grid.get("names") or []
				for y in range(rows):
					for x in range(cols):
						name = names[y][x] if y < len(names) and names[y] and x < len(names[y]) else None
						boxes[name if name is not None else str(y * cols + x)] = (x * w, y * h, x * w + w, y * h + h)
			for name, box in (frames.get("frameList") or {}).items():
				boxes[name] = tuple(box)
		_sheets[path] = (image, boxes, aliases)
	return _sheets[path]


def frame(path, name, notes):
	image, boxes, aliases = sheet(path)
	if not boxes and name:
		notes.append(f"{rel(path)} has no .frames file in the repo (the base game's applies), so the picture shows the whole sheet")
	if not boxes or not name:
		return image
	for candidate in (name, aliases.get(name), re.sub(r"\.0$", ".1", name), aliases.get(re.sub(r"\.0$", ".1", name)), aliases.get(name.rsplit(".", 1)[0] + ".default")):
		# An alias can name another alias.
		for _ in range(8):
			if candidate in boxes or candidate not in aliases:
				break
			candidate = aliases[candidate]
		if candidate in boxes:
			return image.crop(boxes[candidate])
	notes.append(f"No frame named {name!r} in {rel(path)}; used its first frame")
	return image.crop(next(iter(boxes.values())))


def sprite_ref(base, ref, index=0):
	ref = ref.split("?")[0].replace("<color>", "default").replace("<frame>", str(index))
	ref = re.sub(r"<[^>]+>", "default", ref)
	file, _, name = ref.partition(":")
	return resolve(base, file), name


# Layers drawn at the same spot, lined up at their bottom-left corners.
def stack(layers):
	w, h = max(l.width for l in layers), max(l.height for l in layers)
	canvas = Image.new("RGBA", (w, h))
	for layer in layers:
		canvas.alpha_composite(layer, (0, h - layer.height))
	return canvas


def resolve(base, file):
	found = on_disk(os.path.join(MOD, file.lstrip("/")) if file.startswith("/") else os.path.join(base, file))
	# What the mod leaves to the base game comes from the mirrored base-game assets, if they have it.
	if VANILLA and not os.path.exists(found) and found.startswith(MOD + os.sep):
		mirrored = os.path.join(VANILLA, os.path.relpath(found, MOD))
		if os.path.exists(mirrored):
			return mirrored
	return found


CASE_FIXES = []


# Windows finds a file whatever the case of its name, so a reference can differ in case from the file and still work there.
def on_disk(path):
	if os.path.exists(path) or not os.path.isdir(os.path.dirname(path)):
		return path
	match = next((f for f in os.listdir(os.path.dirname(path)) if f.lower() == os.path.basename(path).lower()), None)
	if not match:
		return path
	fixed = os.path.join(os.path.dirname(path), match)
	CASE_FIXES.append(f"{os.path.basename(path)} is {match} on disk, which only Windows finds")
	return fixed


# A sprite from the base game isn't in the repo, so the sheet named after the object's folder stands in for it.
def stand_in(base, ref, notes):
	file, _, rest = ref.partition(":")
	if os.path.exists(resolve(base, file.split("?")[0])):
		return ref
	local = os.path.basename(base) + ".png"
	if os.path.exists(os.path.join(base, local)):
		notes.append(f"Sprite {file} isn't in the repo; used {local}")
		return f"{local}:{rest}" if rest else local
	notes.append(f"Missing sprite {rel(resolve(base, file.split('?')[0]))}")
	return None


# Lights and wired objects whose animator switches on and off: on for a while, then off, with the switching frames between.
def switched(path, obj, orientation, notes):
	base = os.path.dirname(path)
	animation = obj.get("animation")
	if not animation or obj.get("category") not in ("light", "wire") or not os.path.exists(resolve(base, animation)):
		return None
	parts_images = orientation.get("animationParts") or obj.get("animationParts") or {}
	animated = load(resolve(base, animation)).get("animatedParts", {})
	state_type = next((t for t, spec in animated.get("stateTypes", {}).items() if {"on", "off"} <= set(spec.get("states", {}))), None)
	if not state_type:
		return None
	states = animated["stateTypes"][state_type]["states"]
	parts = sorted(animated.get("parts", {}).items(), key=lambda p: (p[1].get("properties") or {}).get("zLevel", 0))
	frames, durations = [], []
	for state in ("on",) if ON_ONLY.fullmatch(obj.get("objectName", "")) else ("on", "off"):
		count = states[state].get("frames", 1)
		cycle = states[state].get("cycle", 0.5)
		for k in range(1, count + 1):
			layers = []
			for part_name, part in parts:
				image = (((part.get("partStates") or {}).get(state_type) or {}).get(state) or {}).get("properties", {}).get("image") or (part.get("properties") or {}).get("image")
				if image and part_name in parts_images:
					file, name = sprite_ref(base, image.replace("<partImage>", parts_images[part_name]), k)
					if os.path.exists(file):
						layers.append(frame(file, name, notes))
			if layers:
				frames.append(stack(layers))
				durations.append(HOLD if k == count else cycle / count)
	if len(frames) == 1:
		return frames, [0]
	return (frames, durations) if frames else None


# Base-game-animated parts whose sheets have off.N and on.N runs loop each state for HOLD seconds, layers in animationParts order.
def part_states(path, obj, orientation, notes):
	base = os.path.dirname(path)
	parts = orientation.get("animationParts") or obj.get("animationParts") or {}
	animation = obj.get("animation")
	if not parts or not animation or os.path.exists(resolve(base, animation)):
		return None
	files = [resolve(base, image) for image in parts.values()]
	if not all(os.path.exists(f) for f in files):
		return None
	cycle = orientation.get("animationCycle") or obj.get("animationCycle")
	frames, durations = [], []
	for state in ("off", "on"):
		names = [f"{state}.{k}" for k in range(1, 65) if f"{state}.{k}" in sheet(files[0])[2]]
		if not names:
			return None
		step = (cycle or 0.1 * len(names)) / len(names)
		for k in range(max(1, round(HOLD / (step * len(names))))):
			for name in names:
				frames.append(stack([frame(f, name, notes) for f in files]))
				durations.append(step)
	if not cycle:
		notes.append("Plays its off and on loops at a guessed 0.1 s a frame, as its .animation file is from the base game")
	return frames, durations


# The object as placed: a list of frames and how long each shows, in seconds.
def pictures(path, obj, preview, notes):
	base = os.path.dirname(path)
	orientation = (obj.get("orientations") or [{}])[0]
	refs = [layer["image"] for layer in orientation.get("imageLayers", [])] or [orientation.get(k) for k in ("image", "dualImage", "rightImage", "leftImage") if orientation.get(k)][:1]
	if any("?" in r for r in refs):
		notes.append("Sprite has image directives that the picture leaves out")
	refs = [r for r in (stand_in(base, r, notes) for r in refs) if r]
	if not refs:
		if preview:
			return [Image.open(preview).convert("RGBA")], [0]
		notes.append("No picture")
		return [], []
	count = orientation.get("frames") or 1
	if count > 1 and any("<frame>" in r for r in refs):
		frames = [stack([frame(*sprite_ref(base, r, i), notes) for r in refs]) for i in range(count)]
		return frames, [(orientation.get("animationCycle") or 1) / count] * count
	# Containers show open, close a frame at a time, show closed, then open again.
	if obj.get("objectType") == "container" and any("<key>" in r for r in refs):
		keys = len([n for n in sheet(sprite_ref(base, refs[0])[0])[1] if re.fullmatch(r"default\.\d+", n)])
		if keys > 1:
			order = [keys - 1, *range(keys - 2, 0, -1), 0, *range(1, keys - 1)]
			step = (obj.get("frameCooldown") or 5) * TICK
			frames = [stack([frame(*sprite_ref(base, r.replace("<key>", str(k))), notes) for r in refs]) for k in order]
			return frames, [HOLD if k in (0, keys - 1) else step for k in order]
	if result := switched(path, obj, orientation, notes):
		return result
	if result := part_states(path, obj, orientation, notes):
		return result
	# A base-game animation file isn't here to say how it plays, so a numbered run of frames in the sheet stands in for it.
	animation = obj.get("animation")
	if animation and len(refs) == 1 and not os.path.exists(resolve(base, animation)):
		file, name = sprite_ref(base, refs[0])
		run = re.fullmatch(r"(.*)\.(\d+)", name)
		if run:
			boxes = sheet(file)[1]
			names = [f"{run[1]}.{k}" for k in range(int(run[2]), int(run[2]) + 64) if f"{run[1]}.{k}" in boxes]
			if len(names) > 1:
				cycle = orientation.get("animationCycle")
				if not cycle:
					notes.append(f"Plays frames {names[0]} to {names[-1]} at a guessed 0.1 s each, as its .animation file is from the base game")
				return [frame(file, n, notes) for n in names], [(cycle / len(names)) if cycle else 0.1] * len(names)
	if preview:
		return [Image.open(preview).convert("RGBA")], [0]
	return [stack([frame(*sprite_ref(base, r), notes) for r in refs])], [0]


def list_icon(path, obj, out_stem, notes):
	icon = obj.get("inventoryIcon")
	if not icon:
		notes.append("No inventory icon")
		return None
	file, name = sprite_ref(os.path.dirname(path), icon)
	if not os.path.exists(file):
		notes.append(f"Inventory icon {rel(file)} isn't in the repo")
		return None
	image = frame(file, name, notes)
	side = max(image.size)
	square = Image.new("RGBA", (side, side))
	square.paste(image, ((side - image.width) // 2, side - image.height))
	square.save(out_stem + ".icon.png")
	return out_stem + ".icon.png"


def pad(image):
	padded = Image.new("RGBA", (image.width + 2, image.height + 2))
	padded.paste(image, (1, 1))
	return padded


def save_pictures(frames, durations, out_stem, notes):
	boxes = [f.getbbox() for f in frames if f.getbbox()]
	if boxes:
		box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
		frames = [f.crop(box) for f in frames]
	# Browsers can draw a scaled picture's outermost pixels half see-through, so nothing touches the edge.
	frames = [pad(f) for f in frames]
	if len(frames) == 1:
		frames[0].save(out_stem + ".png")
		return out_stem + ".png"
	# GIF can only show a pixel fully solid or fully clear, so see-through animations are lossless WebP instead.
	if any(sum(f.getchannel("A").histogram()[1:255]) for f in frames):
		notes.append("Animated WebP rather than GIF, to keep its see-through pixels")
		frames[0].save(out_stem + ".webp", save_all=True, append_images=frames[1:], duration=[round(d * 1000) for d in durations], loop=0, lossless=True, quality=100, method=6)
		return out_stem + ".webp"
	strip = Image.new("RGB", (frames[0].width, frames[0].height * len(frames)))
	for i, f in enumerate(frames):
		strip.paste(f.convert("RGB"), (0, i * f.height))
	palette = strip.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
	indexed = []
	for f in frames:
		p = f.convert("RGB").quantize(palette=palette, dither=Image.Dither.NONE)
		p.paste(255, mask=f.getchannel("A").point(lambda a: 255 if a < 128 else 0))
		indexed.append(p)
	indexed[0].save(out_stem + ".gif", save_all=True, append_images=indexed[1:], duration=[round(d * 1000) for d in durations], loop=0, disposal=2, transparency=255, optimize=False)
	return out_stem + ".gif"


def tier_list(tiers):
	order = lambda t: (t == "BYOS", int(t[1:]) if t[1:].isdigit() else 99)
	numbered = sorted((t for t in tiers if t != "BYOS"), key=order)
	text = ""
	if numbered:
		text = f"tier {numbered[0][1:]}" if len(numbered) == 1 else f"tiers {', '.join(t[1:] for t in numbered[:-1])} and {numbered[-1][1:]}"
		if len(numbered) > 2 and [int(t[1:]) for t in numbered] == list(range(int(numbered[0][1:]), int(numbered[-1][1:]) + 1)):
			text = f"tiers {numbered[0][1:]} to {numbered[-1][1:]}"
	if "BYOS" in tiers:
		text = f"{text} and BYOS" if text else "BYOS"
	return text


def place_name(dungeon, notes):
	found = dungeon_place(dungeon)
	if found is not None:
		return found
	if GUESS_PLACES:
		guess = guessed_place(dungeon)
		notes.append(f"Place name guessed from dungeon {dungeon!r}: {guess}")
		return guess
	return None


def joined(items):
	items = list(items)
	return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def where(name, obj, placed, sold, looted, crafted, tiers, notes, sources=None, biomes=None, names=None):
	sources, biomes, names = sources or {}, biomes or {}, names or {}
	if name in DEVELOPER:
		return DEVELOPER[name]
	lines, linked = [], False
	# Only the first mention of the ship links to it.
	def place(text):
		nonlocal linked
		if linked:
			return text.replace(f"[[{CARGO_SHIP}]]", CARGO_SHIP)
		linked = f"[[{CARGO_SHIP}]]" in text
		return text
	what = KINDS.get(obj.get('category', ''), 'object')
	dungeons = sorted(placed.get(name, ()))
	ships = {tier.format(*m.groups()) for d in dungeons for pattern, tier in SHIP_DUNGEONS if (m := re.fullmatch(pattern, d))}
	dungeons = [d for d in dungeons if not any(re.fullmatch(pattern, d) for pattern, _ in SHIP_DUNGEONS)]
	tiers = {**tiers, name: set(tiers.get(name, ())) | ships} if ships else tiers
	known = list(dict.fromkeys(p for p in (place_name(d, notes) for d in dungeons) if p))
	if unknown := [d for d in dungeons if dungeon_place(d) is None and not GUESS_PLACES]:
		notes.append("Also placed in: " + ", ".join(unknown))
	if known:
		lines.append(place(f"This {what} can be found in {joined(known)}."))
	for biome in sorted(biomes.get(name, ())):
		found = next((text for pattern, text in BIOMES.items() if re.fullmatch(pattern, biome)), None)
		if found and f"Can appear in {found}." not in lines:
			lines.append(f"Can appear in {found}.")
		elif not found:
			notes.append(f"Placed by biome {biome!r}")
	if name in tiers:
		lines.append("Built into Nicemice BYOS ships." if tiers[name] == {"BYOS"} else f"Built into Nicemice player ships at {tier_list(tiers[name])}.")
	pools = looted.get(name, set())
	if not known and any("cargoship" in p for p in pools):
		lines.append(place(f"Can turn up as loot in the [[{CARGO_SHIP}]]."))
	if "nicemiceStarterShipLockerTreasure" in pools:
		lines.append("Found in the ship locker of new Nicemice characters.")
	other = sorted(p for p in pools if "cargoship" not in p and p != "nicemiceStarterShipLockerTreasure")
	monsters = sorted({who for p in other for kind, who in sources.get(p, ()) if kind == "monster"})
	if monsters and obj.get("category") == "bug":
		lines.append(f"Obtained by using a Bug Net on a {joined(monsters)}.")
	elif monsters:
		lines.append(f"Can drop from {joined(f'[[{LINK_AS.get(m, m)}]]' for m in monsters)}.")
	containers = list(dict.fromkeys(p for p in (place_name(d, notes) for pool in other for kind, d in sorted(sources.get(pool, ())) if kind == "dungeon") if p))
	if containers:
		lines.append(place(f"Can turn up as loot in {joined(containers)}."))
	if unsourced := [p for p in other if not sources.get(p)]:
		notes.append("Also in treasure pools: " + ", ".join(unsourced))
	if "nicemice_maus_quartermaster" in sold.get(name, ()):
		lines.append(place(f"Sold by M.A.U.S. Quartermasters on the [[{CARGO_SHIP}]]."))
	if other := sorted(p for p in sold.get(name, ()) if p != "nicemice_maus_quartermaster"):
		notes.append("Also sold by: " + ", ".join(other))
	shops = list(dict.fromkeys(SHOPS[g] for g in sorted(crafted.get(name, ())) if g in SHOPS))
	lines += shops
	if name in CRAFTED:
		lines += [CRAFTED[name]] if CRAFTED[name] else []
	elif shops:
		pass
	elif name in crafted:
		stations = [CRAFTING_GROUPS[g] for g in sorted(crafted[name]) if g in CRAFTING_GROUPS]
		lines.append(f"Crafted at {' or '.join(stations)}." if stations else "Can be crafted.")
		if not stations:
			notes.append("Crafting groups: " + (", ".join(sorted(crafted[name])) or "none") + "; say where it's crafted")
	if "nsfw" in (obj.get("colonyTags") or []):
		lines.append("Only available through admin commands.")
	if not lines:
		notes.append("Nowhere found: no placement, merchant, loot or recipe")
	return "\n".join(lines)


# The command that gives a player this item in game, for readers to copy.
def spawn_section(name, variants=False):
	text = f"**Spawn Command:**\n```\n/spawnitem {name}\n```"
	return text + ("\n\nEach variant spawns the same way, using its own Spawn ID from the Variants list." if variants else "")


def with_spawn(body, name, variants=False):
	return "\n\n---\n\n".join(filter(None, [body, spawn_section(name, variants)]))


def profile(obj, items=None):
	rows = [
		{"kind": "heading", "label": "Object Properties"},
		{"kind": "field", "label": "Spawn ID", "value": obj["objectName"]},
		{"kind": "field", "label": "Rarity", "value": str(obj.get("rarity", "Common"))},
		{"kind": "field", "label": "Price", "value": str(obj.get("price", 0))},
	]
	# What a shop that trades through a crafting window asks for it.
	if items is not None and COSTS.get(obj["objectName"]):
		rows.append({"kind": "field", "label": "Trade Cost", "value": ", ".join(f"{i.get('count', 1)} {items.get(i['item'], i['item'])}" for i in COSTS[obj["objectName"]])})
	rows += [
		{"kind": "heading", "label": "Descriptions"},
	]
	extra = sorted(k[:-len("Description")] for k in obj if k.endswith("Description") and k[:-len("Description")] not in SPECIES and k != "description")
	for species in SPECIES + extra:
		text = obj.get(species + "Description")
		if text:
			rows.append({"kind": "field", "label": f"{species[0].upper()}{species[1:]} Description", "value": text})
	rows.append({"kind": "field", "label": "Default Description", "value": obj.get("description", "")})
	tags = obj.get("colonyTags") or []
	if tags:
		rows.append({"kind": "heading", "label": "Colony Tags"})
		rows += [{"kind": "worldtag", "label": tag} for tag in tags]
	return rows


# Objects sharing an in-game name get the rest of their object name to tell them apart.
def page_names(found):
	by_name = {}
	for _, obj in found:
		by_name.setdefault(obj.get("shortdescription", obj["objectName"]), []).append(obj["objectName"])
	names = {}
	for title, ids in by_name.items():
		if len(ids) == 1:
			names[ids[0]] = (title, False)
			continue
		prefix = os.path.commonprefix(ids)
		# A shared prefix ending mid-word, like secretdoor_1x for 1x1 and 1x5, backs up to the last separator.
		if any(i != prefix and not (i[len(prefix)] in "_-" or i[len(prefix)].isupper()) for i in ids) and prefix[-1:] not in ("_", "-"):
			prefix = prefix[:max(prefix.rfind("_"), prefix.rfind("-")) + 1]
		for i in ids:
			rest = i[len(prefix):]
			words = [NAME_WORDS.get(w.lower(), re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[a-z]{2})(?=\d)", " ", w[0].upper() + w[1:])) for w in re.split(r"[_\-]+", rest) if w]
			names[i] = (f"{title} ({', '.join(words)})" if words else title, True)
	return names


def globals_from(mod, root=None):
	globals().update(PROFILES[mod])
	if root:
		globals()["MOD"] = os.path.abspath(root)


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("out", help="Folder for pages.json, the pictures and review.html")
	parser.add_argument("--mod", choices=PROFILES, default="nicemice")
	parser.add_argument("--root", help="The mod's folder, if not where the profile expects it")
	parser.add_argument("--deferred", action="store_true", help="Build only the objects held back for spot checks")
	args = parser.parse_args()
	globals_from(args.mod, args.root)
	os.makedirs(os.path.join(args.out, "pictures"), exist_ok=True)

	held = lambda o: bool(DEFERRED.match(o["objectName"]))
	found = [(p, o) for p, o in objects() if held(o) == args.deferred]
	deferred = [] if args.deferred else sorted(o["objectName"] for _, o in objects() if held(o))
	placed, sold, looted, crafted, tiers, shown = placements(), merchants(), treasure(), recipes(), ship_tiers(), previews()
	items = item_names()
	sources, biomes = loot_sources(MAPS, items), biome_objects()
	names = page_names(found)
	pages = []
	for path, obj in found:
		name = obj["objectName"]
		notes = []
		CASE_FIXES.clear()
		title, renamed = names[name]
		title = RENAMED.get(name, title)
		if renamed:
			game_name = obj.get("shortdescription", name)
			notes.append(f"In-game name {game_name!r} is used by other objects too; " + ("this page keeps the plain name" if title == game_name else "the page name adds the part in brackets"))
		if obj.get("price") is None:
			notes.append("No price in the object; shown as 0")
		missing = [s for s in SPECIES if not obj.get(s + "Description")]
		if missing and obj.get("category") != "actionFigure":
			notes.append("No description for: " + ", ".join(missing))
		frames, durations = pictures(path, obj, shown.get(name), notes) if name not in PICTURES else ([Image.open(os.path.join(os.path.dirname(path), PICTURES[name])).convert("RGBA")], [0])
		image_file = os.path.relpath(save_pictures(frames, durations, os.path.join(args.out, "pictures", name), notes), args.out) if frames else None
		icon = list_icon(path, obj, os.path.join(args.out, "pictures", name), notes)
		icon_file = os.path.relpath(icon, args.out) if icon else None
		notes += list(dict.fromkeys(CASE_FIXES))
		pages.append({
			"object": name,
			"source": rel(path),
			"picture": image_file,
			"icon": icon_file,
			"notes": notes,
			"payload": {
				"type": "item",
				"name": title,
				"summary": obj.get("description", ""),
				"body": with_spawn(where(name, obj, placed, sold, looted, crafted, tiers, notes, sources, biomes, items), name),
				"profile": profile(obj, items if any(g in SHOPS for g in crafted.get(name, ())) else None),
				"rating": "adult" if "nsfw" in (obj.get("colonyTags") or []) else "general",
			},
		})
	with open(os.path.join(args.out, "pages.json"), "w") as f:
		json.dump({"deferred": deferred, "pages": pages}, f, indent="\t", ensure_ascii=False)
	write_review(args.out, pages, deferred)
	print(f"{len(pages)} pages, {len(deferred)} deferred, {sum(1 for p in pages if p['notes'])} with notes")


STAR_COLORS = {"red": "#ff4942", "orange": "#ffb42f", "yellow": "#ffef1e", "green": "#4fe646", "blue": "#2660ff", "indigo": "#4b0082", "violet": "#a077ff", "black": "#000", "magenta": "#dd5cf9", "darkmagenta": "#8e2190", "cyan": "#00dce9", "darkcyan": "#0089a5", "cornflowerblue": "#6495ed", "gray": "#a0a0a0", "lightgray": "#c0c0c0", "darkgray": "#808080", "darkgreen": "#008000", "pink": "#ffa2bb", "clear": "transparent"}


# Escaped text with Starbound colour codes drawn as Vulpendium draws them.
def star_html(text):
	out, open_span = [], False
	for piece in re.split(r"(\^(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]+);)", text):
		code = re.fullmatch(r"\^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+);", piece)
		name = code[1].lower() if code else None
		if name and (name in STAR_COLORS or name in ("white", "reset") or (name.startswith("#") and len(name) - 1 in (3, 4, 6, 8))):
			out.append("</span>" if open_span else "")
			open_span = name not in ("white", "reset")
			out.append(f'<span style="color:{STAR_COLORS.get(name, name)}">' if open_span else "")
		elif name in ("shadow", "noshadow", "set"):
			continue
		else:
			out.append(html.escape(piece))
	return "".join(out) + ("</span>" if open_span else "")


def write_review(out, pages, deferred, kind="object"):
	def data_uri(file):
		with open(os.path.join(out, file), "rb") as f:
			return f'data:image/{file.rsplit(".", 1)[1]};base64,{base64.b64encode(f.read()).decode()}'
	def img(page):
		if not page["picture"]:
			return '<div class="noimg">no picture</div>'
		return f'<img src="{data_uri(page["picture"])}" alt="">'
	def rows(profile):
		cells, tags = [], []
		for r in profile:
			if r["kind"] == "worldtag":
				tags.append(f'<span class="tag">◆ {html.escape(r["label"])}</span>')
			elif r["kind"] == "heading":
				cells.append(f'<tr><th colspan="2">{html.escape(r["label"])}</th></tr>')
			else:
				cells.append(f'<tr><td class="k">{html.escape(r["label"])}</td><td>{star_html(r["value"])}</td></tr>')
		return "".join(cells) + (f'<tr><td colspan="2">{"".join(tags)}</td></tr>' if tags else "")
	cards = []
	for p in pages:
		pl = p["payload"]
		body = re.sub(r"\[\[([^\]|]+)\]\]", r'<a>\1</a>', html.escape(pl["body"])).replace("\n", "<br>")
		icon = f'<img class="icon" src="{data_uri(p["icon"])}" alt="">' if p.get("icon") else '<span class="icon none"></span>'
		notes = "".join(f"<li>{html.escape(n)}</li>" for n in p["notes"])
		cards.append(f'''<article{' class="flag"' if p["notes"] else ''}>
	<div class="pic">{img(p)}</div>
	<div class="info">
		<h2>{icon}{html.escape(pl["name"])}{' <span class="adult">Adult</span>' if pl["rating"] == "adult" else ''}</h2>
		<p class="id">{html.escape(p["object"])}</p>
		<p class="summary">{star_html(pl["summary"])}</p>
		<p class="body">{body or '<em>No location sentence</em>'}</p>
		{f'<ul class="notes">{notes}</ul>' if notes else ''}
		<details><summary>Profile</summary><table>{rows(pl["profile"])}</table></details>
	</div>
</article>''')
	doc = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(TITLE)} {kind} pages: dry run</title>
<style>
body {{ font: 15px/1.45 system-ui, sans-serif; background: #1d1316; color: #eadfd6; margin: 0; padding: 24px; }}
h1 {{ margin: 0 0 4px; }}
.lede {{ color: #b9a89c; margin: 0 0 20px; }}
article {{ display: grid; grid-template-columns: 160px 1fr; gap: 16px; padding: 14px; margin-bottom: 12px; border: 1px solid #5a4630; border-radius: 10px; background: #2a1a1e; }}
article.flag {{ border-color: #c9953b; }}
.pic {{ display: flex; align-items: center; justify-content: center; background: #140d0f; border-radius: 6px; min-height: 120px; }}
.pic img {{ image-rendering: pixelated; max-width: 150px; max-height: 220px; min-width: 64px; }}
.noimg {{ color: #b9a89c; font-size: 13px; }}
h2 {{ margin: 0; font-size: 17px; color: #e7b75f; display: flex; align-items: center; gap: 8px; }}
h2 .icon {{ width: 44px; height: 44px; image-rendering: pixelated; object-fit: cover; }}
h2 .icon.none {{ display: inline-block; border: 1px dashed #5a4630; }}
.id {{ margin: 0 0 6px; font: 12px ui-monospace, monospace; color: #9c8b80; }}
.summary {{ margin: 0 0 6px; }}
.body {{ margin: 0 0 6px; color: #d6c8bd; }}
.body a {{ color: #8fb8ff; }}
.notes {{ margin: 6px 0; padding-left: 18px; color: #f0c46a; font-size: 13px; }}
.adult {{ font-size: 11px; padding: 1px 6px; border-radius: 99px; background: #7a2a2a; color: #fff; vertical-align: middle; }}
details summary {{ cursor: pointer; color: #b9a89c; font-size: 13px; }}
table {{ border-collapse: collapse; margin-top: 6px; font-size: 13px; }}
th {{ text-align: left; color: #e7b75f; padding: 6px 0 2px; }}
td {{ padding: 1px 12px 1px 0; vertical-align: top; }}
td.k {{ color: #9c8b80; white-space: nowrap; }}
.tag {{ display: inline-block; margin: 2px 4px 2px 0; padding: 1px 8px; border: 1px solid #5a4630; border-radius: 99px; color: #8fb8ff; }}
</style></head><body>
<h1>{html.escape(TITLE)} {kind} pages: dry run</h1>
<p class="lede">{len(pages)} pages. Gold borders have notes to check.{f" Deferred, not included: {html.escape(', '.join(deferred))}." if deferred else ""}</p>
{"".join(cards)}
</body></html>'''
	with open(os.path.join(out, "review.html"), "w") as f:
		f.write(doc)


if __name__ == "__main__":
	main()
