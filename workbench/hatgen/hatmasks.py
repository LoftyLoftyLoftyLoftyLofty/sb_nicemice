#!/usr/bin/env python3
# Run from anywhere after hatshift.py: python3 workbench/armorconvert/hatmasks.py
import json, os, re, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hatgen"))
from buildpatches import MOD
from hatgen import FRAME, HUMANOID, species_lists, frame

HATS = os.path.join(MOD, "workbench", "hatgen", "hats.json")
VANILLAHATS = os.path.join(MOD, "items", "armors", "nicemice", "vanillahats")
MODE = "ears"
# vanilla hats were drawn for species without big ears, so hair goes under the hat unless the entry says "over"
HAIR = "under"


# hair pixels the hat would cover, drawn back over the hat
def overlap(hat, hair):
	out = Image.new("RGBA", (43, 43))
	op, hp, rp = out.load(), hat.load(), hair.load()
	count = 0
	for y in range(43):
		for x in range(43):
			if hp[x, y][3] and rp[x, y][3]:
				op[x, y] = (255, 255, 255, 255)
				count += 1
	return out, count


def build(hat_dir, hair_names, over, locked):
	hat = frame(os.path.join(hat_dir, "head.png"))
	written, stale, kept = [], [], []
	for hair in hair_names:
		name = "hairover_%s.png" % hair
		path = os.path.join(hat_dir, name)
		if name[:-4] in locked:
			if not os.path.exists(path):
				sys.exit("locked region has no png: " + path)
			kept.append(hair)
			continue
		region, count = overlap(hat, frame(os.path.join(HUMANOID, "hair", hair + ".png"))) if over else (None, 0)
		if count:
			region.save(path)
			written.append((hair, count))
		elif os.path.exists(path):
			os.remove(path)
			stale.append(hair)
	return written, stale, kept


def main():
	ear_names, hair_names = species_lists()
	hats = json.load(open(HATS, encoding="utf-8"))
	listed = {hat["dir"]: hat for hat in hats}
	added = 0

	for root, dirs, files in os.walk(VANILLAHATS):
		if "variants" in dirs:
			dirs.remove("variants")
		dirs.sort()
		for name in sorted(files):
			if not name.endswith(".head"):
				continue
			rel = os.path.relpath(root, MOD).replace(os.sep, "/")
			entry = listed.get(rel, {})
			over = entry.get("hair", HAIR) == "over"
			written, stale, kept = build(root, hair_names, over, entry.get("locked", []))
			print("%s: hair %s, %d hairover%s%s" % (rel, "over" if over else "under", len(written),
				", %d removed" % len(stale) if stale else "",
				", %d locked (%s)" % (len(kept), " ".join(kept)) if kept else ""))
			for hair, count in written:
				print("  %-8s %d px" % (hair, count))
			if rel not in listed:
				hats.append({"dir": rel, "head": name, "mode": MODE, "hair": HAIR, "locked": []})
				added += 1

	if added:
		with open(HATS, "w", encoding="utf-8") as f:
			json.dump(hats, f, indent="\t")
			f.write("\n")
	print("\n%d hats added to hats.json" % added)


if __name__ == "__main__":
	main()
