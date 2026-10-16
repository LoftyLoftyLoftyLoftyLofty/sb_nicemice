import http from "node:http";
import { WebSocketServer } from "ws";
import { openDb } from "./db.js";
import { createHub } from "./gateway.js";
import { createApi } from "./api.js";
import { serveStatic } from "./static.js";

export function createApp(config)
{
	const db = openDb(config.dbPath);
	const hub = createHub(db);
	const api = createApi(db, hub, config);

	const server = http.createServer((req, res) =>
	{
		if (req.url.startsWith("/api/"))
		{
			api(req, res);
		}
		else
		{
			serveStatic(req, res).catch((err) =>
			{
				console.error(err);
				res.destroy();
			});
		}
	});

	const wss = new WebSocketServer({ server, path: "/gateway", maxPayload: 16 * 1024 });
	hub.attach(wss);

	return {
		server,
		listen(port, host)
		{
			return new Promise((resolve) => server.listen(port, host, () => resolve(server.address().port)));
		},
		close()
		{
			hub.close();
			wss.close();
			return new Promise((resolve) => server.close(() =>
			{
				db.close();
				resolve();
			}));
		}
	};
}
