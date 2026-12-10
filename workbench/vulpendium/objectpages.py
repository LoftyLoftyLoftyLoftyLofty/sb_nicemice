#!/usr/bin/env python3
# Builds Vulpendium lore entry payloads for the mod's objects, for review before anything is posted.
import argparse, base64, glob, html, io, json, os, re, sys
from PIL import Image

MOD = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SPECIES = ["apex", "avian", "floran", "glitch", "human", "hylotl", "novakid", "nicemice"]
CARGO_SHIP = "M.A.U.S. Cargo Ship"

# Internal plumbing held back until it has been spot checked.
DEFERRED = re.compile(r"^nicemice_(byosdisablespacegen|delayedzerogspawner|shipconfirmupgrade|shipdungeonspawner|shipmetamaterialsremover|shipspaceboundary|shiphull_.*)$")

DUNGEON_PLACES = [
	(r"nicemice_cargoship", f"[[{CARGO_SHIP}]] space encounters"),
	(r"nicemice_T(\d+)ship.*", "the tier {0} Nicemice player ship"),
	(r"nicemice_byos", "the build-your-own Nicemice player ship"),
]


def dungeon_place(name):
	return next((place.format(*m.groups()) for pattern, place in DUNGEON_PLACES if (m := re.fullmatch(pattern, name))), None)

KINDS = {
	"decorative": "decorative object",
	"storage": "storage container",
	"fridgeStorage": "refrigerated storage container",
	"nicemice_heatedStorage": "heated storage container",
	"furniture": "piece of furniture",
	"light": "light",
	"wire": "wired object",
	"spawner": "spawner",
	"trap": "trap",
	"teleportMarker": "teleport marker",
	"teleporter": "teleporter",
	"railPoint": "rail stop",
}

ANCHORS = {
	"background": "background-anchored",
	"bottom": "floor-standing",
	"top": "ceiling-hung",
	"left": "wall-mounted",
	"right": "wall-mounted",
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
		return json.loads(strip_comments(f.read()))


def rel(path):
	return os.path.relpath(path, MOD)


def objects():
	found = []
	for path in sorted(glob.glob(os.path.join(MOD, "objects", "**", "*.object"), recursive=True)):
		found.append((path, load(path)))
	return found


# Which dungeons place each object, through the mod's own object tileset.
def placements():
	tileset = load(os.path.join(MOD, "tilesets", "nicemice_objects.json"))
	by_tile = {int(k): v.get("object") for k, v in tileset.get("tileproperties", {}).items() if v.get("object")}
	parts = {}
	for dungeon in glob.glob(os.path.join(MOD, "dungeons", "**", "*.dungeon"), recursive=True):
		meta = load(dungeon)
		name = meta["metadata"]["name"]
		for part in meta.get("parts", []):
			kind, file = part["def"]
			if kind == "tmx" and not file.startswith("/"):
				parts[os.path.normpath(os.path.join(os.path.dirname(dungeon), file))] = name
	placed = {}
	for path, dungeon in parts.items():
		if not os.path.exists(path):
			continue
		tmx = load(path)
		first = next((t["firstgid"] for t in tmx.get("tilesets", []) if t.get("source", "").endswith("tilesets/nicemice_objects.json")), None)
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
	ships = os.path.join(MOD, "ships", "nicemice")
	tiers = {}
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


def merchants():
	sold = {}
	for op in load(os.path.join(MOD, "npcs", "merchantpools.config.patch")):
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
	return made


_sheets = {}


# A sprite sheet with its frame boxes by name, in sheet order.
def sheet(path):
	if path not in _sheets:
		image = Image.open(path).convert("RGBA")
		stem = os.path.splitext(path)[0]
		frames_file = next((f for f in (stem + ".frames", os.path.join(os.path.dirname(path), "default.frames")) if os.path.exists(f)), None)
		boxes, aliases = {}, {}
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
	if not boxes:
		return image
	if not name:
		return image.crop(next(iter(boxes.values())))
	for candidate in (name, aliases.get(name), re.sub(r"\.0$", ".1", name), aliases.get(re.sub(r"\.0$", ".1", name)), aliases.get(name.rsplit(".", 1)[0] + ".default")):
		if candidate in boxes:
			return image.crop(boxes[candidate])
	notes.append(f"No frame named {name!r} in {rel(path)}; used its first frame")
	return image.crop(next(iter(boxes.values())))


def sprite_ref(base, ref, index=0):
	ref = ref.split("?")[0].replace("<color>", "default").replace("<frame>", str(index))
	ref = re.sub(r"<[^>]+>", "default", ref)
	file, _, name = ref.partition(":")
	path = os.path.join(MOD, file.lstrip("/")) if file.startswith("/") else os.path.join(base, file)
	return path, name


# Layers drawn at the same spot, lined up at their bottom-left corners.
def stack(layers):
	w, h = max(l.width for l in layers), max(l.height for l in layers)
	canvas = Image.new("RGBA", (w, h))
	for layer in layers:
		canvas.alpha_composite(layer, (0, h - layer.height))
	return canvas


# The object as placed: a list of frames and how long each shows, in seconds.
def pictures(path, obj, notes):
	base = os.path.dirname(path)
	orientation = (obj.get("orientations") or [{}])[0]
	refs = [layer["image"] for layer in orientation.get("imageLayers", [])] or [orientation.get(k) for k in ("image", "dualImage", "rightImage", "leftImage") if orientation.get(k)][:1]
	if any("?" in r for r in refs):
		notes.append("Sprite has image directives that the picture leaves out")
	refs = [r for r in refs if os.path.exists(sprite_ref(base, r)[0]) or notes.append(f"Missing sprite {rel(sprite_ref(base, r)[0])}")]
	if not refs:
		icon, name = sprite_ref(base, obj.get("inventoryIcon") or "")
		if obj.get("inventoryIcon") and os.path.exists(icon):
			notes.append("No placed sprite found; using the inventory icon")
			return [frame(icon, name, notes)], 0
		notes.append("No picture")
		return [], 0
	count = orientation.get("frames") or 1
	if count > 1 and any("<frame>" in r for r in refs):
		frames = [stack([frame(*sprite_ref(base, r, i), notes) for r in refs]) for i in range(count)]
		return frames, (orientation.get("animationCycle") or 1) / count
	# A base-game animation file isn't here to say how it plays, so a numbered run of frames in the sheet stands in for it.
	animation = obj.get("animation")
	if animation and len(refs) == 1:
		file, name = sprite_ref(base, refs[0])
		run = re.fullmatch(r"(.*)\.(\d+)", name)
		if run and not os.path.exists(os.path.join(MOD, animation.lstrip("/")) if animation.startswith("/") else os.path.join(base, animation)):
			boxes = sheet(file)[1]
			names = [f"{run[1]}.{k}" for k in range(int(run[2]), int(run[2]) + 64) if f"{run[1]}.{k}" in boxes]
			if len(names) > 1:
				notes.append(f"Animated from frames {names[0]} to {names[-1]}; the speed is a guess, as its .animation file is from the base game")
				return [frame(file, n, notes) for n in names], 0.1
	if animation:
		notes.append(f"Has an animator ({animation}); the picture is a still")
	return [stack([frame(*sprite_ref(base, r), notes) for r in refs])], 0


def save_pictures(frames, seconds, out_stem, notes):
	boxes = [f.getbbox() for f in frames if f.getbbox()]
	if boxes:
		box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
		frames = [f.crop(box) for f in frames]
	if len(frames) == 1:
		frames[0].save(out_stem + ".png")
		return out_stem + ".png"
	# GIF can only show a pixel fully solid or fully clear, so see-through animations are lossless WebP instead.
	if any(sum(f.getchannel("A").histogram()[1:255]) for f in frames):
		notes.append("Animated WebP rather than GIF, to keep its see-through pixels")
		frames[0].save(out_stem + ".webp", save_all=True, append_images=frames[1:], duration=round(seconds * 1000), loop=0, lossless=True, quality=100, method=6)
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
	indexed[0].save(out_stem + ".gif", save_all=True, append_images=indexed[1:], duration=round(seconds * 1000), loop=0, disposal=2, transparency=255, optimize=False)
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
		text = f"{text} and the build-your-own ship" if text else "the build-your-own ship"
	return text


def where(name, obj, placed, sold, looted, crafted, tiers, notes):
	sentences, linked = [], False
	# Only the first mention of the ship links to it.
	def place(text):
		nonlocal linked
		if linked:
			return text.replace(f"[[{CARGO_SHIP}]]", CARGO_SHIP)
		linked = f"[[{CARGO_SHIP}]]" in text
		return text
	anchors = ((obj.get("orientations") or [{}])[0]).get("anchors") or []
	what = " ".join(filter(None, [ANCHORS.get(anchors[0]) if anchors else None, KINDS.get(obj.get("category", ""), "object")]))
	dungeons = sorted(placed.get(name, ()))
	known = list(dict.fromkeys(p for p in map(dungeon_place, dungeons) if p))
	if unknown := [d for d in dungeons if not dungeon_place(d)]:
		notes.append("Also placed in: " + ", ".join(unknown))
	if known:
		sentences.append(place(f"This {what} can be found in {' and '.join(known)}."))
	if name in tiers:
		sentences.append(f"It comes built into Nicemice player ships at {tier_list(tiers[name])}.")
	if "nicemice_maus_quartermaster" in sold.get(name, ()):
		sentences.append(place(f"The M.A.U.S. Quartermaster aboard the [[{CARGO_SHIP}]] sells it."))
	if other := sorted(p for p in sold.get(name, ()) if p != "nicemice_maus_quartermaster"):
		notes.append("Also sold by: " + ", ".join(other))
	pools = looted.get(name, set())
	if any("cargoship" in p for p in pools):
		sentences.append(place(f"It can turn up as loot aboard the [[{CARGO_SHIP}]]."))
	if "nicemiceStarterShipLockerTreasure" in pools:
		sentences.append("New Nicemice characters find it in their ship locker.")
	if other := sorted(p for p in pools if "cargoship" not in p and p != "nicemiceStarterShipLockerTreasure"):
		notes.append("Also in treasure pools: " + ", ".join(other))
	if name in crafted:
		sentences.append("It can be crafted.")
		notes.append("Crafting groups: " + (", ".join(sorted(crafted[name])) or "none") + "; say where it's crafted")
	if "nsfw" in (obj.get("colonyTags") or []):
		sentences.append("It is only available through admin commands.")
	if not sentences:
		notes.append("Nowhere found: no placement, merchant, loot or recipe")
	return " ".join(sentences)


def profile(obj):
	rows = [
		{"kind": "heading", "label": "Object Properties"},
		{"kind": "field", "label": "Rarity", "value": str(obj.get("rarity", "Common"))},
		{"kind": "field", "label": "Price", "value": str(obj.get("price", 0))},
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
		for i in ids:
			rest = i[len(prefix):]
			words = [NAME_WORDS.get(w.lower(), re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[a-z]{2})(?=\d)", " ", w[0].upper() + w[1:])) for w in re.split(r"[_\-]+", rest) if w]
			names[i] = (f"{title} ({', '.join(words)})" if words else title, True)
	return names


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("out", help="Folder for pages.json, the pictures and review.html")
	args = parser.parse_args()
	os.makedirs(os.path.join(args.out, "pictures"), exist_ok=True)

	found = [(p, o) for p, o in objects() if not DEFERRED.match(o["objectName"])]
	deferred = sorted(o["objectName"] for _, o in objects() if DEFERRED.match(o["objectName"]))
	placed, sold, looted, crafted, tiers = placements(), merchants(), treasure(), recipes(), ship_tiers()
	names = page_names(found)
	pages = []
	for path, obj in found:
		name = obj["objectName"]
		notes = []
		title, renamed = names[name]
		if renamed:
			game_name = obj.get("shortdescription", name)
			notes.append(f"In-game name {game_name!r} is used by other objects too; " + ("this page keeps the plain name" if title == game_name else "the page name adds the part in brackets"))
		if obj.get("price") is None:
			notes.append("No price in the object; shown as 0")
		missing = [s for s in SPECIES if not obj.get(s + "Description")]
		if missing:
			notes.append("No description for: " + ", ".join(missing))
		frames, seconds = pictures(path, obj, notes)
		image_file = os.path.relpath(save_pictures(frames, seconds, os.path.join(args.out, "pictures", name), notes), args.out) if frames else None
		pages.append({
			"object": name,
			"source": rel(path),
			"picture": image_file,
			"notes": notes,
			"payload": {
				"type": "item",
				"name": title,
				"summary": obj.get("description", ""),
				"body": where(name, obj, placed, sold, looted, crafted, tiers, notes),
				"profile": profile(obj),
				"rating": "adult" if "nsfw" in (obj.get("colonyTags") or []) else "general",
			},
		})
	with open(os.path.join(args.out, "pages.json"), "w") as f:
		json.dump({"deferred": deferred, "pages": pages}, f, indent="\t", ensure_ascii=False)
	write_review(args.out, pages, deferred)
	print(f"{len(pages)} pages, {len(deferred)} deferred, {sum(1 for p in pages if p['notes'])} with notes")


def write_review(out, pages, deferred):
	def img(page):
		if not page["picture"]:
			return '<div class="noimg">no picture</div>'
		with open(os.path.join(out, page["picture"]), "rb") as f:
			data = base64.b64encode(f.read()).decode()
		return f'<img src="data:image/{page["picture"].rsplit(".", 1)[1]};base64,{data}" alt="">'
	def rows(profile):
		cells, tags = [], []
		for r in profile:
			if r["kind"] == "worldtag":
				tags.append(f'<span class="tag">◆ {html.escape(r["label"])}</span>')
			elif r["kind"] == "heading":
				cells.append(f'<tr><th colspan="2">{html.escape(r["label"])}</th></tr>')
			else:
				cells.append(f'<tr><td class="k">{html.escape(r["label"])}</td><td>{html.escape(r["value"])}</td></tr>')
		return "".join(cells) + (f'<tr><td colspan="2">{"".join(tags)}</td></tr>' if tags else "")
	cards = []
	for p in pages:
		pl = p["payload"]
		body = re.sub(r"\[\[([^\]|]+)\]\]", r'<a>\1</a>', html.escape(pl["body"]))
		notes = "".join(f"<li>{html.escape(n)}</li>" for n in p["notes"])
		cards.append(f'''<article{' class="flag"' if p["notes"] else ''}>
	<div class="pic">{img(p)}</div>
	<div class="info">
		<h2>{html.escape(pl["name"])}{' <span class="adult">Adult</span>' if pl["rating"] == "adult" else ''}</h2>
		<p class="id">{html.escape(p["object"])}</p>
		<p class="summary">{html.escape(pl["summary"])}</p>
		<p class="body">{body or '<em>No location sentence</em>'}</p>
		{f'<ul class="notes">{notes}</ul>' if notes else ''}
		<details><summary>Profile</summary><table>{rows(pl["profile"])}</table></details>
	</div>
</article>''')
	doc = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Nicemice object pages: dry run</title>
<style>
body {{ font: 15px/1.45 system-ui, sans-serif; background: #1d1316; color: #eadfd6; margin: 0; padding: 24px; }}
h1 {{ margin: 0 0 4px; }}
.lede {{ color: #b9a89c; margin: 0 0 20px; }}
article {{ display: grid; grid-template-columns: 160px 1fr; gap: 16px; padding: 14px; margin-bottom: 12px; border: 1px solid #5a4630; border-radius: 10px; background: #2a1a1e; }}
article.flag {{ border-color: #c9953b; }}
.pic {{ display: flex; align-items: center; justify-content: center; background: #140d0f; border-radius: 6px; min-height: 120px; }}
.pic img {{ image-rendering: pixelated; max-width: 150px; max-height: 220px; min-width: 64px; }}
.noimg {{ color: #b9a89c; font-size: 13px; }}
h2 {{ margin: 0; font-size: 17px; color: #e7b75f; }}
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
<h1>Nicemice object pages: dry run</h1>
<p class="lede">{len(pages)} pages. Gold borders have notes to check. Deferred, not included: {html.escape(", ".join(deferred))}.</p>
{"".join(cards)}
</body></html>'''
	with open(os.path.join(out, "review.html"), "w") as f:
		f.write(doc)


if __name__ == "__main__":
	main()
