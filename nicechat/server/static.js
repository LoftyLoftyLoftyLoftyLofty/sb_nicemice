import { createReadStream } from "node:fs";
import { stat } from "node:fs/promises";
import { join, normalize, extname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../client/", import.meta.url));

const TYPES = {
	".html": "text/html; charset=utf-8",
	".js": "text/javascript; charset=utf-8",
	".css": "text/css; charset=utf-8",
	".svg": "image/svg+xml",
	".png": "image/png",
	".ico": "image/x-icon",
	".json": "application/json"
};

const HEADERS = {
	"content-security-policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
	"x-content-type-options": "nosniff",
	"referrer-policy": "no-referrer",
	"cache-control": "no-cache"
};

export async function serveStatic(req, res)
{
	if (req.method !== "GET" && req.method !== "HEAD")
	{
		res.writeHead(405, HEADERS);
		res.end();
		return;
	}

	let pathname;
	try
	{
		pathname = decodeURIComponent(new URL(req.url, "http://localhost").pathname);
	}
	catch
	{
		res.writeHead(400, HEADERS);
		res.end();
		return;
	}

	let file = normalize(join(ROOT, pathname));
	let info = file.startsWith(ROOT) ? await stat(file).catch(() => null) : null;
	if (!info?.isFile())
	{
		// Unknown asset paths 404; anything else (like /invite/abc) gets the app shell.
		if (extname(pathname))
		{
			res.writeHead(404, HEADERS);
			res.end();
			return;
		}
		file = join(ROOT, "index.html");
		info = await stat(file);
	}

	res.writeHead(200, { ...HEADERS, "content-type": TYPES[extname(file)] ?? "application/octet-stream", "content-length": info.size });
	if (req.method === "HEAD")
	{
		res.end();
		return;
	}
	createReadStream(file).pipe(res);
}
