#!/usr/bin/env python3
# Publishes objectpages.py output to Vulpendium: python3 publish.py <outdir> [--go]. Without --go it only lists what it would do.
import json
import os
import sys
import time
import urllib.error
import urllib.request

# The environment overrides are for trying it on a local server.
SITE = os.environ.get("VULPENDIUM_API", "https://vulpendium.com/api")
TOKEN = os.environ.get("VULPENDIUM_TOKEN")
WORLD = os.environ.get("VULPENDIUM_WORLD", "nicemice")
SECTION = os.environ.get("VULPENDIUM_SECTION", "01a25dd4-737e-7000-945f-84081e6a3e98")
PACE = float(os.environ.get("VULPENDIUM_PACE", 2.1))


def call(method, path, body=None, raw=None):
	headers = {"authorization": f"Bearer {TOKEN}"} if TOKEN else {}
	data = None
	if raw is not None:
		data = raw
	elif body is not None:
		data = json.dumps(body).encode()
		headers["content-type"] = "application/json"
	for attempt in range(6):
		request = urllib.request.Request(SITE + path, data=data, method=method, headers=headers)
		try:
			with urllib.request.urlopen(request) as response:
				return json.loads(response.read() or b"null")
		except urllib.error.HTTPError as error:
			if error.code == 429 and attempt < 5:
				time.sleep(10 * (attempt + 1))
				continue
			raise SystemExit(f"{method} {path}: {error.code} {error.read().decode(errors='replace')}")


def upload(outdir, relative):
	with open(os.path.join(outdir, relative), "rb") as f:
		hash = call("POST", "/files", raw=f.read())["hash"]
	time.sleep(PACE)
	return hash


def main():
	outdir = sys.argv[1]
	go = "--go" in sys.argv[2:]
	pages = json.load(open(os.path.join(outdir, "pages.json")))["pages"]
	existing = {e["name"]: e for e in call("GET", f"/worlds/{WORLD}/lore")}
	for page in pages:
		payload = dict(page["payload"])
		old = existing.get(payload["name"])
		# Only ever update a page of the same kind, never a character or setting that shares the name.
		if old and old.get("type") != payload["type"]:
			raise SystemExit(f"{payload['name']!r} is already a {old.get('type')} page in this world; rename the object page first")
		print(("update " if old else "create ") + payload["name"])
		if not go:
			continue
		# A page that already has pictures keeps them.
		if not (old and old.get("images")) and page.get("picture"):
			payload["images"] = [{"hash": upload(outdir, page["picture"]), "pixel_art": True, "caption": ""}]
		if not (old and old.get("list_icon")) and page.get("icon"):
			payload["list_icon"] = upload(outdir, page["icon"])
		if old:
			call("PATCH", f"/lore/{old['id']}", payload)
		else:
			entry = call("POST", f"/worlds/{WORLD}/lore", {**payload, **({"section_id": SECTION} if SECTION else {})})
			for tag in ["franchise:Starbound"] + (["content:pixel art"] if payload.get("images") else []):
				time.sleep(PACE)
				call("POST", f"/content-tags/lore/{entry['id']}", {"tag": tag})
		time.sleep(PACE)


main()
