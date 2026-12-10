#!/usr/bin/env python3
# Builds Vulpendium lore entry payloads for the mod's items, for review before anything is posted.
import argparse, glob, json, os, re
from PIL import Image
import objectpages as op

EXTENSIONS = (".head", ".chest", ".legs", ".back", ".item", ".activeitem", ".matitem", ".consumable", ".augment", ".codex", ".instrument", ".thrownitem", ".liqitem", ".currency", ".beamaxe", ".flashlight", ".harvestingtool", ".miningtool", ".painttool", ".wiretool", ".inspectiontool", ".tillingtool")

CATEGORIES = {
	"headwear": "Head (Cosmetic)", "chestwear": "Chest (Cosmetic)", "legwear": "Legs (Cosmetic)", "backwear": "Back (Cosmetic)",
	"headarmour": "Head Armour", "chestarmour": "Chest Armour", "legarmour": "Leg Armour",
	"craftingMaterial": "Crafting Material", "preparedFood": "Prepared Food", "tradeGoods": "Trade Goods",
	"mediumFossil": "Medium Fossil", "musicalInstrument": "Musical Instrument", "eppAugment": "EPP Augment",
	"fishingLure": "Fishing Lure", "fishingRod": "Fishing Rod", "mechPart": "Mech Part", "railPlatform": "Rail Platform",
	"block": "Block", "codex": "Codex",
}

# Modder and test items, which say this instead of where they're found.
DEVELOPER = re.compile(r"^(nicemice_template_.*|nicemice_tail_testing)$")


def items():
	found = []
	for path in sorted(glob.glob(os.path.join(op.MOD, "**", "*"), recursive=True)):
		if path.endswith(EXTENSIONS) and "/objects/" not in path and "/.git/" not in path:
			data = op.load(path)
			if path.endswith(".codex"):
				data = {**(data.get("itemConfig") or {}), **data, "itemName": data["id"] + "-codex", "shortdescription": data.get("title"), "inventoryIcon": data.get("icon"), "category": "codex"}
			found.append((path, data))
	return found


# Hairstyle and ear variants share their base item's page, listed by Spawn ID.
def variants(found):
	bases = {d["itemName"]: [] for p, d in found if "/variants/" not in p}
	orphans = []
	for path, data in found:
		if "/variants/" in path:
			name = data["itemName"]
			base = max((b for b in bases if name.startswith(b + "_")), key=len, default=None)
			(bases[base] if base else orphans).append(name)
	return bases, orphans


def rarity(value):
	return str(value or "Common")[:1].upper() + str(value or "Common")[1:]


def profile(data, variant_ids, item_names):
	rows = [
		{"kind": "heading", "label": "Item Properties"},
		{"kind": "field", "label": "Spawn ID", "value": data["itemName"]},
		{"kind": "field", "label": "Category", "value": CATEGORIES.get(data.get("category"), str(data.get("category") or "Item"))},
		{"kind": "field", "label": "Rarity", "value": rarity(data.get("rarity"))},
		{"kind": "field", "label": "Price", "value": str(data.get("price", 0))},
	]
	if data.get("level"):
		rows.append({"kind": "field", "label": "Level", "value": str(data["level"])})
	if data.get("foodValue"):
		rows.append({"kind": "field", "label": "Food Value", "value": str(data["foodValue"])})
	if str(data.get("maxStack", "")) not in ("", "1000"):
		rows.append({"kind": "field", "label": "Max Stack", "value": str(data["maxStack"])})
	if any(g in op.SHOPS for g in CRAFTED.get(data["itemName"], ())) and op.COSTS.get(data["itemName"]):
		rows.append({"kind": "field", "label": "Trade Cost", "value": ", ".join(f"{i.get('count', 1)} {item_names.get(i['item'], i['item'])}" for i in op.COSTS[data["itemName"]])})
	if variant_ids:
		rows.append({"kind": "heading", "label": "Variants"})
		rows += [{"kind": "field", "label": "Spawn ID", "value": v} for v in variant_ids]
	species = [{"kind": "field", "label": f"{s[0].upper()}{s[1:]} Description", "value": data[s + "Description"]} for s in op.SPECIES if data.get(s + "Description")]
	rows.append({"kind": "heading", "label": "Descriptions"})
	rows += species
	rows.append({"kind": "field", "label": "Default Description", "value": data.get("description", "")})
	tags = data.get("itemTags") or []
	if tags:
		rows.append({"kind": "heading", "label": "Item Tags"})
		rows += [{"kind": "worldtag", "label": tag} for tag in tags]
	return rows


# A codex's pages become the entry's text, without colour codes.
def codex_text(data):
	pages = data.get("contentPages") or []
	# Each page's closing ">>" is the game's own page-turn mark, which the pager replaces.
	return "\n\n---page---\n\n".join(re.sub(r"\s*>>\s*$", "", re.sub(r"\^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+);", "", page)).strip() for page in pages)


CRAFTED = {}


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("out", help="Folder for pages.json, the pictures and review.html")
	parser.add_argument("--mod", choices=op.PROFILES, default="nicemice")
	parser.add_argument("--root", help="The mod's folder, if not where the profile expects it")
	args = parser.parse_args()
	op.globals_from(args.mod, args.root)
	os.makedirs(os.path.join(args.out, "pictures"), exist_ok=True)

	found = items()
	bases, orphans = variants(found)
	pages_of = [(p, d) for p, d in found if "/variants/" not in p]
	op.placements()
	sold, looted = op.merchants(), op.treasure()
	CRAFTED.update(op.recipes())
	item_names = op.item_names()
	sources = op.loot_sources(op.MAPS, item_names)
	names = op.page_names([(p, {**d, "objectName": d["itemName"]}) for p, d in pages_of])
	pages = []
	for path, data in pages_of:
		name = data["itemName"]
		notes = []
		op.CASE_FIXES.clear()
		title, renamed = names[name]
		if renamed:
			notes.append(f"In-game name {data.get('shortdescription')!r} is used by other items too; " + ("this page keeps the plain name" if title == data.get("shortdescription") else "the page name adds the part in brackets"))
		icon = op.list_icon(path, data, os.path.join(args.out, "pictures", name), notes)
		picture = None
		if icon:
			still = Image.open(icon).convert("RGBA")
			box = still.getbbox()
			picture = op.save_pictures([still.crop(box) if box else still], [0], os.path.join(args.out, "pictures", name), notes)
		if DEVELOPER.match(name):
			body = "Developer item."
		else:
			body = op.where(name, {"category": None}, {}, sold, looted, CRAFTED, {}, notes, sources, {}, item_names)
			notes[:] = [n for n in notes if not n.startswith("Nowhere found")] + (["Nowhere found: no merchant, loot, drop or recipe"] if not body else [])
		if data.get("category") == "codex":
			body = (body + "\n\n---\n\n" if body else "") + codex_text(data)
		notes += list(dict.fromkeys(op.CASE_FIXES))
		tags = (data.get("itemTags") or []) + (data.get("colonyTags") or [])
		pages.append({
			"object": name,
			"source": op.rel(path),
			"picture": os.path.relpath(picture, args.out) if picture else None,
			"icon": os.path.relpath(icon, args.out) if icon else None,
			"notes": notes,
			"payload": {
				"type": "item",
				"name": title,
				"summary": data.get("description", ""),
				"body": body,
				"profile": profile(data, bases.get(name, []), item_names),
				"rating": "adult" if "nsfw" in tags else "general",
			},
		})
	with open(os.path.join(args.out, "pages.json"), "w") as f:
		json.dump({"deferred": [], "orphan_variants": orphans, "pages": pages}, f, indent="\t", ensure_ascii=False)
	op.write_review(args.out, pages, [], kind="item")
	print(f"{len(pages)} pages, {sum(len(v) for v in bases.values())} variants folded in, {len(orphans)} variants without a base, {sum(1 for p in pages if p['notes'])} with notes")


if __name__ == "__main__":
	main()
