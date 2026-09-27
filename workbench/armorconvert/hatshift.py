#!/usr/bin/env python3
# Run from anywhere: python3 workbench/armorconvert/hatshift.py <unpacked vanilla assets> <vanilla .head path> ...
import argparse, os, re, shutil, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from census import load_json
from buildpatches import PATCH, MOD

OUT = "items/armors/nicemice/vanillahats"
SHIFT = 6
CELL = 43


def shift_down(image, rows):
	out = image.copy()
	px = out.load()
	w, h = out.size
	for y in range(h - 1, -1, -1):
		for x in range(w):
			px[x, y] = px[x, y - rows] if y >= rows else px[x, 0]
	return out


def asset_path(assets, hat_dir, ref):
	ref = ref.split(":")[0]
	return os.path.join(assets, ref.lstrip("/")) if ref.startswith("/") else os.path.join(hat_dir, ref)


# items/armors/decorative/hats/tophat/tophat.head -> decorative/hats/tophat
def mirror_dir(rel):
	parts = os.path.dirname(rel).split("/")
	if parts[:2] == ["items", "armors"]:
		parts = parts[2:]
	return os.path.join(*parts)


def head_text(text, item_name, asset_dir):
	text = re.sub(r'("itemName"\s*:\s*)"[^"]*"', r'\1"%s"' % item_name, text, count=1)
	text = re.sub(r'("maleFrames"\s*:\s*)"[^"]*"', r'\1"head.png"', text, count=1)
	text = re.sub(r'("femaleFrames"\s*:\s*)"[^"]*"', r'\1"head.png"', text, count=1)
	text = re.sub(r'("mask"\s*:\s*)"[^"]*"', r'\1"mask.png"', text, count=1)
	text = re.sub(r'("inventoryIcon"\s*:\s*)"([^/"][^"]*)"', r'\1"%s/\2"' % asset_dir, text, count=1)
	return text


def build(assets, rel, eol):
	src = os.path.join(assets, rel)
	hat_dir = os.path.dirname(src)
	asset_dir = "/" + os.path.dirname(rel).strip("/")
	text = open(src, encoding="utf-8", newline="").read()
	config = load_json(src)
	vanilla_name = config["itemName"]
	item_name = "nicemice_" + vanilla_name
	out_dir = os.path.join(MOD, OUT, mirror_dir(rel))

	frames = asset_path(assets, hat_dir, config["maleFrames"])
	mask = asset_path(assets, hat_dir, config["mask"])

	os.makedirs(out_dir, exist_ok=True)
	shift_down(Image.open(frames).convert("RGBA"), SHIFT).save(os.path.join(out_dir, "head.png"))
	shift_down(Image.open(mask).convert("RGBA"), SHIFT).save(os.path.join(out_dir, "mask.png"))
	for name in os.listdir(hat_dir):
		if name.endswith(".frames"):
			shutil.copyfile(os.path.join(hat_dir, name), os.path.join(out_dir, name))

	head = head_text(text, item_name, asset_dir)
	conversion = '%s\t"nicemice_otherSpeciesConversion" :%s\t{%s\t\t"default" : "%s"%s\t},%s' % (
		eol, eol, eol, vanilla_name, eol, eol)
	anchor = re.search(r'^[ \t]*"itemName"[^\n]*\r?\n', head, re.M)
	head = head[:anchor.end()] + conversion + head[anchor.end():]
	with open(os.path.join(out_dir, os.path.basename(rel)), "w", encoding="utf-8", newline="") as f:
		f.write(head)

	patch = os.path.join(MOD, rel + ".patch")
	os.makedirs(os.path.dirname(patch), exist_ok=True)
	with open(patch, "w", encoding="utf-8", newline="") as f:
		f.write(PATCH % item_name)

	return item_name, out_dir


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("assets", help="root of unpacked vanilla assets (the folder containing items/)")
	parser.add_argument("heads", nargs="+", help="vanilla .head paths, relative to the assets root")
	args = parser.parse_args()

	for rel in args.heads:
		rel = rel.replace(os.sep, "/").lstrip("/")
		item_name, out_dir = build(args.assets, rel, "\r\n")
		print("%-40s -> %s" % (rel, os.path.relpath(out_dir, MOD).replace(os.sep, "/")))
		print("  item %s, patched %s.patch" % (item_name, rel))


if __name__ == "__main__":
	main()
