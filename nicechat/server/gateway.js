import { userFromToken, publicUser } from "./auth.js";

const HEARTBEAT_MS = 30000;
const AUTH_TIMEOUT_MS = 10000;
const TYPING_THROTTLE_MS = 2000;

export const CLOSE_BAD_PAYLOAD = 4000;
export const CLOSE_INVALID_SESSION = 4001;
export const CLOSE_AUTH_TIMEOUT = 4002;

export function createHub(db)
{
	const sockets = new Map();
	let wss = null;
	let heartbeat = null;

	function toUsers(userIds, event)
	{
		const data = JSON.stringify(event);
		for (const id of userIds)
		{
			for (const ws of sockets.get(id) ?? [])
			{
				if (ws.readyState === ws.OPEN)
				{
					ws.send(data);
				}
			}
		}
	}

	function toUser(userId, event)
	{
		toUsers([userId], event);
	}

	function guildMemberIds(guildId)
	{
		return db.all("SELECT user_id FROM members WHERE guild_id = ?", guildId).map((r) => r.user_id);
	}

	function toGuild(guildId, event, exceptUserId = null)
	{
		toUsers(guildMemberIds(guildId).filter((id) => id !== exceptUserId), event);
	}

	// Everyone who shares at least one server with the user, including the user.
	function peerIds(userId)
	{
		const ids = db.all("SELECT DISTINCT b.user_id FROM members a JOIN members b ON b.guild_id = a.guild_id WHERE a.user_id = ?", userId).map((r) => r.user_id);
		return ids.includes(userId) ? ids : ids.concat(userId);
	}

	function toPeers(userId, event)
	{
		toUsers(peerIds(userId), event);
	}

	function isOnline(userId)
	{
		return sockets.has(userId);
	}

	function onConnection(ws)
	{
		ws.alive = true;
		ws.on("pong", () =>
		{
			ws.alive = true;
		});

		let user = null;
		let lastTyping = 0;
		const authTimer = setTimeout(() => ws.close(CLOSE_AUTH_TIMEOUT, "Authentication timed out"), AUTH_TIMEOUT_MS);

		ws.on("message", (raw) =>
		{
			let msg;
			try
			{
				msg = JSON.parse(raw);
			}
			catch
			{
				ws.close(CLOSE_BAD_PAYLOAD, "Bad payload");
				return;
			}

			if (!user)
			{
				clearTimeout(authTimer);
				user = msg?.op === "auth" ? userFromToken(db, msg.token) : null;
				if (!user)
				{
					ws.close(CLOSE_INVALID_SESSION, "Invalid session");
					return;
				}
				const first = !sockets.has(user.id);
				if (first)
				{
					sockets.set(user.id, new Set());
				}
				sockets.get(user.id).add(ws);
				const peers = peerIds(user.id);
				ws.send(JSON.stringify({ t: "ready", d: { user: publicUser(user), online: peers.filter(isOnline) } }));
				if (first)
				{
					toUsers(peers.filter((id) => id !== user.id), { t: "presence", d: { user_id: user.id, online: true } });
				}
				return;
			}

			if (msg?.op === "typing" && Date.now() - lastTyping > TYPING_THROTTLE_MS)
			{
				const channelId = Number(msg.channel_id);
				const channel = db.get("SELECT c.guild_id FROM channels c JOIN members m ON m.guild_id = c.guild_id AND m.user_id = ? WHERE c.id = ?", user.id, channelId);
				if (channel)
				{
					lastTyping = Date.now();
					toGuild(channel.guild_id, { t: "typing", d: { channel_id: channelId, user_id: user.id } }, user.id);
				}
			}
		});

		ws.on("close", () =>
		{
			clearTimeout(authTimer);
			const set = user && sockets.get(user.id);
			if (!set)
			{
				return;
			}
			set.delete(ws);
			if (set.size === 0)
			{
				sockets.delete(user.id);
				toUsers(peerIds(user.id).filter((id) => id !== user.id), { t: "presence", d: { user_id: user.id, online: false } });
			}
		});
	}

	function attach(server)
	{
		wss = server;
		wss.on("connection", onConnection);
		heartbeat = setInterval(() =>
		{
			for (const ws of wss.clients)
			{
				if (!ws.alive)
				{
					ws.terminate();
					continue;
				}
				ws.alive = false;
				ws.ping();
			}
		}, HEARTBEAT_MS);
	}

	function close()
	{
		clearInterval(heartbeat);
		for (const ws of wss?.clients ?? [])
		{
			ws.terminate();
		}
	}

	return { attach, close, toUser, toUsers, toGuild, toPeers, guildMemberIds, isOnline };
}
