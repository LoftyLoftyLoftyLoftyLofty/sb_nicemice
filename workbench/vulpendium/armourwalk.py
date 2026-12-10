#!/usr/bin/env python3
# Walk cycle GIFs of a Nicemice character wearing one armour piece: python3 armourwalk.py <out> <item file>...
# The colorGenerator walk cycle, with armour drawn in the game's humanoid order.
import argparse, glob, json, os, re, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.abspath(os.path.join(HERE, "..", ".."))
HUMANOID = os.path.join(MOD, "humanoid", "nicemice")
sys.path.insert(0, HERE)
import objectpages as op

CELL = 43
HEAD = (43, 0)
CHEST = (43, 0)
WALK_BOB = [0, -1, 0, 1, 0, -1, 0, 1]
ARM_WALK_SEQ = [2, 1, 2, 3, 4, 5, 4, 3]
# The pace of the walk cycle on the Nicemice species page.
FRAME_TIME = 0.13
# The C# tool's eyes: the art's own sea green, with the off-by-one dark eye pixels made one colour.
EYES = {"313241": "333241", "323241": "333241"}


def load(path):
	return op.load(path)


def cell(sheet, x, y):
	return sheet.crop((x, y, x + CELL, y + CELL))


def walk(sheet, frame):
	return cell(sheet, CELL * (frame + 1), CELL)


def arm(sheet, frame):
	return cell(sheet, CELL * (ARM_WALK_SEQ[frame] + 1), CELL)


def replace(image, mapping):
	# Six hex digits match only solid pixels; eight match that exact alpha too.
	table = {}
	for key, value in mapping.items():
		key, value = key.lower(), value.lower()
		rgba = tuple(int(key[i:i + 2], 16) for i in range(0, 8, 2)) if len(key) == 8 else tuple(int(key[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
		out = tuple(int(value[i:i + 2], 16) for i in range(0, len(value), 2))
		table[rgba] = out if len(out) == 4 else out + (rgba[3],)
	image = image.copy()
	image.putdata([table.get(p, p) for p in image.getdata()])
	return image


def recolor(image, *mappings):
	for mapping in mappings:
		if mapping:
			image = replace(image, mapping)
	return image


def masked(layer, mask):
	out = layer.copy()
	alpha = [a * m // 255 for a, m in zip(layer.getchannel("A").getdata(), mask.getchannel("A").getdata())]
	out.putalpha(Image.frombytes("L", layer.size, bytes(alpha)))
	return out


def species():
	data = load(os.path.join(MOD, "species", "nicemice.species"))
	return data["bodyColor"]


def sheet(base, ref):
	return Image.open(op.resolve(base, ref.split(":")[0])).convert("RGBA")


def heads_by_name():
	found = {}
	for path in glob.glob(os.path.join(MOD, "items", "**", "*.head"), recursive=True):
		found[load(path)["itemName"]] = path
	return found


# The hat a Nicemice character's ears and hair swap this one for, as nicemice_findHatVariant picks it.
def hat_variant(name, ears, hair):
	table = json.load(open(os.path.join(MOD, "scripts", "nicemice_hat_variants.config"))).get(name)
	if not table:
		return name
	for_ears = table.get(ears) or {}
	return for_ears.get(hair) or for_ears.get("any") or (table.get("any") or {}).get(hair) or name


def render(path, skin, ears, hair):
	data = load(path)
	base = os.path.dirname(path)
	kind = os.path.splitext(path)[1][1:]
	colour = (data.get("colorOptions") or [None])[0]
	body_sheet = Image.open(os.path.join(HUMANOID, "femalebody.png")).convert("RGBA")
	front_arm = Image.open(os.path.join(HUMANOID, "frontarm.png")).convert("RGBA")
	back_arm = Image.open(os.path.join(HUMANOID, "backarm.png")).convert("RGBA")
	head = cell(Image.open(os.path.join(HUMANOID, "femalehead.png")).convert("RGBA"), *HEAD)
	ear_layer = cell(Image.open(os.path.join(HUMANOID, "ears", ears + ".png")).convert("RGBA"), *HEAD)
	hair_layer = cell(Image.open(os.path.join(HUMANOID, "hair", hair + ".png")).convert("RGBA"), *HEAD)
	armour = {}
	hat_mask = None
	if kind == "head":
		variant = hat_variant(data["itemName"], ears, hair)
		if variant != data["itemName"]:
			path = heads_by_name()[variant]
			base = os.path.dirname(path)
			# A variant has the skin baked in, so it takes the skin directives after its colour.
			armour["head"] = recolor(cell(sheet(base, load(path)["femaleFrames"]), *HEAD), colour, skin)
			data = load(path)
		else:
			armour["head"] = recolor(cell(sheet(base, data["femaleFrames"]), *HEAD), colour)
		if data.get("mask"):
			mask = sheet(base, data["mask"])
			hat_mask = mask if mask.size == (CELL, CELL) else cell(mask, *HEAD)
	frames_of = data.get("femaleFrames")
	if kind == "chest":
		armour["chest"] = recolor(cell(sheet(base, frames_of["body"]), *CHEST), colour)
		armour["fsleeve"] = sheet(base, frames_of["frontSleeve"])
		armour["bsleeve"] = sheet(base, frames_of["backSleeve"])
	if kind == "legs":
		armour["legs"] = sheet(base, frames_of)
	# Recolourable tails take the wearer's fur after their colour option.
	tail = "nicemice_recolorable_tail" in (data.get("itemTags") or [])
	if kind == "back":
		armour["back"] = sheet(base, frames_of)
	else:
		# Every Nicemice wears the mouse tail in the back slot unless the piece takes that slot.
		armour["back"] = Image.open(os.path.join(MOD, "items", "armors", "nicemice", "tails", "mouse", "back.png")).convert("RGBA")
		tail = True
	frames = []
	for f in range(8):
		bob = WALK_BOB[f]
		canvas = Image.new("RGBA", (CELL, CELL + 2))
		up = lambda layer, dy: canvas.alpha_composite(layer, (0, 1 - dy))
		if "back" in armour:
			up(recolor(walk(armour["back"], f), colour if kind == "back" else None, skin if tail else None), 0)
		up(recolor(arm(back_arm, f), skin), 0)
		if "bsleeve" in armour:
			up(recolor(arm(armour["bsleeve"], f), colour), 0)
		up(recolor(head, skin), bob)
		up(recolor(masked(ear_layer, hat_mask) if hat_mask else ear_layer, skin), bob)
		up(recolor(walk(body_sheet, f), skin), 0)
		if "legs" in armour:
			up(recolor(walk(armour["legs"], f), colour), 0)
		if "chest" in armour:
			up(armour["chest"], bob)
		up(recolor(masked(hair_layer, hat_mask) if hat_mask else hair_layer, skin), bob)
		if "head" in armour:
			up(armour["head"], bob)
		up(recolor(arm(front_arm, f), skin), 0)
		if "fsleeve" in armour:
			up(recolor(arm(armour["fsleeve"], f), colour), 0)
		frames.append(canvas)
	return frames


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("out")
	parser.add_argument("items", nargs="+")
	parser.add_argument("--fur", type=int, default=0, help="bodyColor index; 0 is white")
	parser.add_argument("--ears", default="mouse")
	parser.add_argument("--hair", default="whisk")
	args = parser.parse_args()
	op.globals_from("nicemice")
	skin = {**species()[args.fur], **EYES}
	os.makedirs(args.out, exist_ok=True)
	for path in args.items:
		name = load(path)["itemName"]
		notes = []
		file = op.save_pictures(render(path, skin, args.ears, args.hair), [FRAME_TIME] * 8, os.path.join(args.out, name + ".walk"), notes)
		print(name, os.path.basename(file), *notes)


if __name__ == "__main__":
	main()
