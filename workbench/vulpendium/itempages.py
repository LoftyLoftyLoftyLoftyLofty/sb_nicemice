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

# Modder and test items, conversions that are only a better fit for the base game's item, and items being removed, which get no page.
DEVELOPER = re.compile(r"^(nicemice_template_.*|nicemice_tail_testing|nicemice_bandithat1|nicemice_mooglepom_.*)$")

# Page names for items whose in-game name is made up when they're found.
TITLES = {
	"nicemice_generatedweapon_techstaff": "Nicemice Techstaff",
	"nicemice_generatedweapon_techstaff_medic": "Nicemice Medic Techstaff",
}

# Where items come from that the mod's files can't show plainly.
LINES = {
	"lofty_irisil_silvergoestothestore-codex": "Traded for at the [[Irisa Merchant (Object)|Irisa Merchant]] in the Outpost when the Betabound! mod is installed.",
	"nicemice_aichip": "Crafted through S.A.I.L. or M.A.U.S. when the Custom SAIL Chips mod is installed.",
	"nicemice_tail_mouse": "Given to new Nicemice characters.",
	**{name: "Currently unobtainable." for name in ("nicemice_officecasualchest_f", "nicemice_officecasualchest_m", "nicemice_officecasuallegs_f", "nicemice_officecasuallegs_m", "nicemice_gremlingoggles", "nicemice_afterdarktoken")},
	**{name: "Worn by serpentine NPCs, such as Sirenes and Mollopods, in the Hylotl Post Office microdungeons when their species' mods are installed. Not available to players under normal circumstances." for name in ("lofty_irisil_sirenecompatibilitychest", "lofty_irisil_sirenecompatibilitylegs")},
	**{name: "Worn by Sirene NPCs in the Hylotl Post Office microdungeons when the Sirenes mod is installed. Not available to players under normal circumstances." for name in ("lofty_irisil_sirenemaskhead", "lofty_irisil_sirenemaskchest", "lofty_irisil_sirenemasklegs")},
}

# Treasure pools that no dungeon file names, and where they're found.
POOLS = {pool: "Can turn up as loot from a breakable capsule in the [[Irisa Morph Tech Challenge Mission]]." for pool in ("lofty_irisil_irisamorphfieldguide", "lofty_irisil_irisamorphnet", "lofty_irisil_irisamorphclingy")}

GOODS_TRADERS = {"foodgoods": "Food Goods Traders", "medicalgoods": "Medical Goods Traders", "militarygoods": "Military Goods Traders", "electronicgoods": "Electronic Goods Traders"}


def plain(text):
	return re.sub(r"\^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+);", "", text or "").strip()


# Every crafting station, base game and mod, as (chain, stage, name, recipe groups it shows).
def stations():
	found = []
	paths = glob.glob(os.path.join(op.MOD, "objects", "**", "*.object"), recursive=True)
	if op.VANILLA:
		paths += glob.glob(os.path.join(op.VANILLA, "objects", "**", "*.object"), recursive=True)
	for path in sorted(paths):
		data = op.load(path)
		stages = data.get("upgradeStages") or [{"interactData": data.get("interactData")}]
		for i, stage in enumerate(stages):
			interact = stage.get("interactData")
			if not isinstance(interact, dict):
				continue
			name = plain((stage.get("itemSpawnParameters") or {}).get("shortdescription") or data.get("shortdescription"))
			groups = interact.get("filter") or [os.path.splitext(os.path.basename(interact.get("config") or ""))[0]]
			found.append((path, i, name, set(groups)))
			# A fully upgraded station takes addons, each a station of its own.
			for addon in (stage.get("addonConfig") or data.get("addonConfig") or {}).get("usesAddons") or []:
				extra = (addon.get("addonData") or {}).get("interactData") or {}
				title = plain((((extra.get("paneLayoutOverride") or {}).get("windowtitle") or {}).get("title")))
				if title and extra.get("filter"):
					found.append((path, i + 1, title, set(extra["filter"])))
	return found


def station_line(groups, all_stations):
	chains = {}
	for chain, stage, name, shown in all_stations:
		if shown & set(groups):
			chains.setdefault(chain, []).append((stage, name))
	parts = []
	for chain, matches in sorted(chains.items(), key=lambda c: (-len(c[1]), c[0])):
		matches.sort()
		parts.append(f"the {matches[0][1]}" + (" and its upgrades" if len(matches) > 1 else ""))
	return f"Crafted at {', or '.join(parts)}." if parts else None


# Base-game or mod gear that a Nicemice character's equipment turns into this.
def conversions():
	found = {}
	for path in glob.glob(os.path.join(op.MOD, "**", "*"), recursive=True):
		if "/.git/" in path or not os.path.isfile(path) or path.endswith(".png"):
			continue
		if path.endswith(".patch"):
			ops = op.load(path)
			ops = [o for group in ops for o in (group if isinstance(group, list) else [group])]
			for o in ops:
				if o.get("path") == "/nicemice_convertForNicemice":
					found.setdefault(o["value"], []).append((None, op.rel(path)[:-len(".patch")]))
		elif path.endswith(EXTENSIONS):
			data = op.load(path)
			if data.get("nicemice_convertForNicemice"):
				found.setdefault(data["nicemice_convertForNicemice"], []).append((data.get("itemName"), op.rel(path)))
	return found


def conversion_line(sources, page_title):
	mod_items = [n for n, _ in sources if n]
	if mod_items and len(mod_items) == len(sources):
		return f"A Nicemice character who equips {op.joined(f'[[{page_title(n)}]]' for n in mod_items)} gets this instead."
	return "Base-game gear turns into this when a Nicemice character equips it."


# Goods traders on space stations that sell this, and those that buy it.
def goods_traders():
	sells, buys = {}, {}
	for path in glob.glob(os.path.join(op.MOD, "npcs", "**", "*.npctype*"), recursive=True):
		data = op.load(path)
		stem = os.path.basename(path).split(".")[0]
		if path.endswith(".patch"):
			for o in data:
				if o.get("path") == "/scriptConfig/sellOptions/-":
					sells.setdefault(o["value"], []).append(GOODS_TRADERS.get(stem.replace("trader", ""), stem))
			continue
		gui = (data.get("scriptConfig") or {}).get("guiConfig") or {}
		title = plain(((gui.get("gui") or {}).get("windowtitle") or {}).get("title"))
		if gui.get("buyItem") and title:
			buys.setdefault(gui["buyItem"], []).append(title + "s")
	return sells, buys


# Icons bigger than the usual 16 by 16, like weapons', are cropped to what's drawn, with the 1px clear border, centred on a square so lists don't stretch them.
def trim_icon(file):
	image = Image.open(file).convert("RGBA")
	box = image.getbbox()
	if box and max(image.size) > 16 and box != (0, 0) + image.size:
		image = op.pad(image.crop(box))
		side = max(image.size)
		square = Image.new("RGBA", (side, side))
		square.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
		square.save(file)


# A generated weapon's icon is its parts drawn together, the first variant of each.
def weapon_icon(path, data, out_stem, notes):
	config = (data.get("builderConfig") or [None])[0]
	if data.get("inventoryIcon") or not config or not config.get("iconDrawables"):
		return None
	element = config.get("elementalType") or data.get("elementalType") or "physical"
	element = element[0] if isinstance(element, list) else element
	parts = config.get("animationParts") or {}

	def image(spec, suffix=""):
		ref = spec["path"].replace("<elementalType>", element).replace("<variant>", ("1" if spec.get("variants") else "") + suffix)
		file = op.resolve(os.path.dirname(path), ref)
		return Image.open(file).convert("RGBA") if os.path.exists(file) else None

	# Gun parts sit side by side in order; everything else is drawn centred on the same spot.
	centres, x = {}, 0
	for part in config.get("gunParts") or []:
		width = image(parts[part]).width
		centres[part] = x + width / 2
		x += width
	layers = []
	for part in config["iconDrawables"]:
		spec = parts[part]
		if spec.get("paletteSwap"):
			notes.append(f"Icon part {part!r} takes a random palette swap, which the picture leaves out")
		for layer in (image(spec), image(spec, "fullbright")):
			if layer:
				layers.append((centres.get(part, 0) - layer.width / 2, -layer.height / 2, layer))
	left, top = min(l for l, t, i in layers), min(t for l, t, i in layers)
	width = max(l + i.width for l, t, i in layers) - left
	height = max(t + i.height for l, t, i in layers) - top
	canvas = Image.new("RGBA", (round(width), round(height)))
	for l, t, layer in layers:
		canvas.alpha_composite(layer, (round(l - left), round(t - top)))
	side = max(canvas.size)
	square = Image.new("RGBA", (side, side))
	square.paste(canvas, ((side - canvas.width) // 2, side - canvas.height))
	square.save(out_stem + ".icon.png")
	return out_stem + ".icon.png"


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


# A codex's pages become the entry's text, one entry page each.
def codex_text(data):
	return "\n\n---page---\n\n".join(page.strip() for page in data.get("contentPages") or [])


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
	pages_of = [(p, d) for p, d in found if "/variants/" not in p and not DEVELOPER.match(d["itemName"])]
	op.placements()
	sold, looted = op.merchants(), op.treasure()
	CRAFTED.update(op.recipes())
	item_names = op.item_names()
	sources = op.loot_sources(op.MAPS, item_names)
	names = op.page_names([(p, {**d, "objectName": d["itemName"]}) for p, d in pages_of])
	names.update({n: (t, False) for n, t in TITLES.items() if n in names})
	all_stations = stations()
	converted = conversions()
	sells, buys = goods_traders()
	pages = []
	for path, data in pages_of:
		name = data["itemName"]
		notes = []
		op.CASE_FIXES.clear()
		title, renamed = names[name]
		if renamed:
			notes.append(f"In-game name {data.get('shortdescription')!r} is used by other items too; " + ("this page keeps the plain name" if title == data.get("shortdescription") else "the page name adds the part in brackets"))
		icon = weapon_icon(path, data, os.path.join(args.out, "pictures", name), notes) or op.list_icon(path, data, os.path.join(args.out, "pictures", name), notes)
		if icon:
			trim_icon(icon)
		picture = None
		if icon:
			still = Image.open(icon).convert("RGBA")
			box = still.getbbox()
			picture = op.save_pictures([still.crop(box) if box else still], [0], os.path.join(args.out, "pictures", name), notes)
		groups = CRAFTED.get(name, ())
		if name in LINES and groups:
			op.CRAFTED[name] = ""
		elif groups and not any(g in op.SHOPS or g in op.CRAFTING_GROUPS for g in groups) and name not in op.CRAFTED:
			if line := station_line(groups, all_stations):
				op.CRAFTED[name] = line
		body = op.where(name, {"category": None}, {}, sold, looted, CRAFTED, {}, notes, sources, {}, item_names)
		extra = list(dict.fromkeys(POOLS[p] for p in sorted(looted.get(name, ())) if p in POOLS))
		for n in list(notes):
			if n.startswith("Also in treasure pools: "):
				left = [p for p in n[len("Also in treasure pools: "):].split(", ") if p not in POOLS]
				notes.remove(n)
				if left:
					notes.append("Also in treasure pools: " + ", ".join(left))
		if name in LINES:
			extra.append(LINES[name])
		if name in sells:
			extra.append(f"Sold by {op.joined(sells[name])} on space stations.")
		if name in buys:
			extra.append(f"{op.joined(buys[name])} on space stations buy it.")
		if name in converted:
			extra.append(conversion_line(converted[name], lambda n: names[n][0] if n in names else n))
			notes.append("Converted from: " + ", ".join(src for _, src in converted[name]))
		body = "\n".join(filter(None, [body] + extra))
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
