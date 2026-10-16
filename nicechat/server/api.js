import { randomBytes } from "node:crypto";
import { USERNAME, hashPassword, verifyPassword, createSession, hashToken, userFromToken, publicUser } from "./auth.js";
import { createLimiter } from "./limiter.js";

const MAX_BODY = 64 * 1024;
const MAX_MESSAGE = 4000;
const PAGE_SIZE = 50;

class HttpError extends Error
{
	constructor(status, message)
	{
		super(message);
		this.status = status;
	}
}

function fail(status, message)
{
	throw new HttpError(status, message);
}

function text(value, field, min, max)
{
	if (typeof value !== "string")
	{
		fail(400, `${field} is required`);
	}
	const v = value.trim();
	if (v.length < min || v.length > max)
	{
		fail(400, `${field} must be ${min}-${max} characters`);
	}
	return v;
}

function password(value)
{
	if (typeof value !== "string" || value.length < 8 || value.length > 256)
	{
		fail(400, "Password must be 8-256 characters");
	}
	return value;
}

function channelName(value)
{
	const name = text(value, "Channel name", 1, 32).toLowerCase().replace(/\s+/g, "-").replace(/[^a-z0-9_-]/g, "");
	if (!name)
	{
		fail(400, "Channel name needs at least one letter or number");
	}
	return name;
}

function messageContent(value)
{
	if (typeof value !== "string" || !value.trim())
	{
		fail(400, "Message can't be empty");
	}
	const content = value.replace(/\s+$/, "");
	if (content.length > MAX_MESSAGE)
	{
		fail(400, `Messages are limited to ${MAX_MESSAGE} characters`);
	}
	return content;
}

function id(value)
{
	const n = Number(value);
	if (!Number.isSafeInteger(n) || n < 1)
	{
		fail(404, "Not found");
	}
	return n;
}

function readJson(req)
{
	return new Promise((resolve, reject) =>
	{
		const chunks = [];
		let size = 0;
		req.on("data", (chunk) =>
		{
			size += chunk.length;
			if (size <= MAX_BODY)
			{
				chunks.push(chunk);
			}
		});
		req.on("end", () =>
		{
			if (size > MAX_BODY)
			{
				reject(new HttpError(413, "Request too large"));
				return;
			}
			if (size === 0)
			{
				resolve({});
				return;
			}
			try
			{
				const value = JSON.parse(Buffer.concat(chunks).toString("utf8"));
				resolve(value && typeof value === "object" ? value : {});
			}
			catch
			{
				reject(new HttpError(400, "Invalid JSON"));
			}
		});
		req.on("error", reject);
	});
}

function send(res, status, body)
{
	res.writeHead(status, { "content-type": "application/json", "cache-control": "no-store" });
	res.end(body === undefined ? undefined : JSON.stringify(body));
}

export function createApi(db, hub, config)
{
	const routes = [];
	const authLimit = createLimiter(10, 10 / 60);
	const messageLimit = createLimiter(10, 2);
	const actionLimit = createLimiter(20, 0.5);
	const dummyHash = hashPassword(randomBytes(16).toString("hex"));

	function route(method, path, handler, requireAuth = true)
	{
		const keys = [];
		const pattern = new RegExp("^" + path.replace(/:(\w+)/g, (_, key) =>
		{
			keys.push(key);
			return "([^/]+)";
		}) + "$");
		routes.push({ method, pattern, keys, handler, requireAuth });
	}

	function clientIp(req)
	{
		if (config.trustProxy && req.headers["x-forwarded-for"])
		{
			return req.headers["x-forwarded-for"].split(",")[0].trim();
		}
		return req.socket.remoteAddress;
	}

	function limit(limiter, key)
	{
		if (!limiter(key))
		{
			fail(429, "Slow down a little");
		}
	}

	function memberGuild(guildId, userId)
	{
		return db.get("SELECT g.* FROM guilds g JOIN members m ON m.guild_id = g.id AND m.user_id = ? WHERE g.id = ?", userId, guildId) ?? fail(404, "Server not found");
	}

	function memberChannel(channelId, userId)
	{
		return db.get("SELECT c.*, g.owner_id FROM channels c JOIN guilds g ON g.id = c.guild_id JOIN members m ON m.guild_id = c.guild_id AND m.user_id = ? WHERE c.id = ?", userId, channelId) ?? fail(404, "Channel not found");
	}

	function requireOwner(row, user)
	{
		if (row.owner_id !== user.id)
		{
			fail(403, "Only the server owner can do that");
		}
	}

	function guildPayload(guild)
	{
		return {
			id: guild.id,
			name: guild.name,
			owner_id: guild.owner_id,
			channels: db.all("SELECT id, guild_id, name, position FROM channels WHERE guild_id = ? ORDER BY position, id", guild.id)
		};
	}

	const MESSAGE_SELECT = "SELECT m.*, c.guild_id, u.username, u.display_name FROM messages m JOIN channels c ON c.id = m.channel_id JOIN users u ON u.id = m.author_id";

	function messagePayload(row)
	{
		return {
			id: row.id,
			channel_id: row.channel_id,
			guild_id: row.guild_id,
			author: { id: row.author_id, username: row.username, display_name: row.display_name },
			content: row.content,
			created_at: row.created_at,
			edited_at: row.edited_at
		};
	}

	function messageFor(messageId, userId)
	{
		const row = db.get(`${MESSAGE_SELECT} JOIN members mem ON mem.guild_id = c.guild_id AND mem.user_id = ? WHERE m.id = ?`, userId, messageId) ?? fail(404, "Message not found");
		return { row, owner_id: db.get("SELECT owner_id FROM guilds WHERE id = ?", row.guild_id).owner_id };
	}

	// Accounts

	route("POST", "/api/register", async ({ body, ip }) =>
	{
		if (config.registration !== "open")
		{
			fail(403, "Registration is closed on this server. Ask the admin for an account.");
		}
		limit(authLimit, ip);
		const username = text(body.username, "Username", 2, 32);
		if (!USERNAME.test(username))
		{
			fail(400, "Usernames can only use letters, numbers, dots, dashes and underscores");
		}
		const hash = await hashPassword(password(body.password));
		if (db.get("SELECT 1 FROM users WHERE username = ?", username))
		{
			fail(409, "That username is taken");
		}
		const { id: userId } = db.run("INSERT INTO users (username, display_name, password_hash, created_at) VALUES (?, ?, ?, ?)", username, username, hash, Date.now());
		const user = db.get("SELECT * FROM users WHERE id = ?", userId);
		return { token: createSession(db, user.id), user: publicUser(user) };
	}, false);

	route("POST", "/api/login", async ({ body, ip }) =>
	{
		limit(authLimit, ip);
		const user = typeof body.username === "string" ? db.get("SELECT * FROM users WHERE username = ?", body.username.trim()) : null;
		const pw = typeof body.password === "string" ? body.password : "";
		const ok = await verifyPassword(pw, user?.password_hash ?? await dummyHash);
		if (!user || !ok)
		{
			fail(401, "Wrong username or password");
		}
		if (user.disabled)
		{
			fail(403, "This account has been disabled by the server admin");
		}
		return { token: createSession(db, user.id), user: publicUser(user) };
	}, false);

	route("POST", "/api/logout", ({ token }) =>
	{
		db.run("DELETE FROM sessions WHERE token_hash = ?", hashToken(token));
	});

	route("GET", "/api/me", ({ user }) =>
	{
		const guilds = db.all("SELECT g.* FROM guilds g JOIN members m ON m.guild_id = g.id WHERE m.user_id = ? ORDER BY m.joined_at, g.id", user.id);
		return { user: publicUser(user), guilds: guilds.map(guildPayload) };
	});

	route("PATCH", "/api/me", ({ user, body }) =>
	{
		const displayName = text(body.display_name, "Display name", 1, 32);
		db.run("UPDATE users SET display_name = ? WHERE id = ?", displayName, user.id);
		const updated = publicUser({ ...user, display_name: displayName });
		hub.toPeers(user.id, { t: "user_update", d: updated });
		return updated;
	});

	route("POST", "/api/me/password", async ({ user, body, token, ip }) =>
	{
		limit(authLimit, ip);
		if (typeof body.current !== "string" || !await verifyPassword(body.current, user.password_hash))
		{
			fail(400, "Current password is wrong");
		}
		const hash = await hashPassword(password(body.password));
		db.run("UPDATE users SET password_hash = ? WHERE id = ?", hash, user.id);
		db.run("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", user.id, hashToken(token));
	});

	// Servers

	route("POST", "/api/guilds", ({ user, body }) =>
	{
		limit(actionLimit, user.id);
		const name = text(body.name, "Server name", 1, 100);
		const guild = db.tx(() =>
		{
			const now = Date.now();
			const { id: guildId } = db.run("INSERT INTO guilds (name, owner_id, created_at) VALUES (?, ?, ?)", name, user.id, now);
			db.run("INSERT INTO members (guild_id, user_id, joined_at) VALUES (?, ?, ?)", guildId, user.id, now);
			db.run("INSERT INTO channels (guild_id, name, position, created_at) VALUES (?, 'general', 0, ?)", guildId, now);
			return guildPayload(db.get("SELECT * FROM guilds WHERE id = ?", guildId));
		});
		hub.toUser(user.id, { t: "guild_create", d: guild });
		return guild;
	});

	route("PATCH", "/api/guilds/:guild", ({ user, params, body }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		requireOwner(guild, user);
		const name = text(body.name, "Server name", 1, 100);
		db.run("UPDATE guilds SET name = ? WHERE id = ?", name, guild.id);
		const payload = { id: guild.id, name };
		hub.toGuild(guild.id, { t: "guild_update", d: payload });
		return payload;
	});

	route("DELETE", "/api/guilds/:guild", ({ user, params }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		requireOwner(guild, user);
		const memberIds = hub.guildMemberIds(guild.id);
		db.run("DELETE FROM guilds WHERE id = ?", guild.id);
		hub.toUsers(memberIds, { t: "guild_delete", d: { id: guild.id } });
	});

	route("POST", "/api/guilds/:guild/leave", ({ user, params }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		if (guild.owner_id === user.id)
		{
			fail(400, "Owners can't leave their own server. Delete it instead.");
		}
		db.run("DELETE FROM members WHERE guild_id = ? AND user_id = ?", guild.id, user.id);
		hub.toUser(user.id, { t: "guild_delete", d: { id: guild.id } });
		hub.toGuild(guild.id, { t: "member_leave", d: { guild_id: guild.id, user_id: user.id } });
	});

	route("GET", "/api/guilds/:guild/members", ({ user, params }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		const rows = db.all("SELECT u.id, u.username, u.display_name FROM members m JOIN users u ON u.id = m.user_id WHERE m.guild_id = ? ORDER BY u.display_name COLLATE NOCASE", guild.id);
		return rows.map((u) => ({ ...publicUser(u), online: hub.isOnline(u.id) }));
	});

	route("DELETE", "/api/guilds/:guild/members/:user", ({ user, params }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		requireOwner(guild, user);
		const targetId = id(params.user);
		if (targetId === user.id)
		{
			fail(400, "You can't kick yourself");
		}
		if (db.run("DELETE FROM members WHERE guild_id = ? AND user_id = ?", guild.id, targetId).changes === 0)
		{
			fail(404, "That user isn't in this server");
		}
		hub.toUser(targetId, { t: "guild_delete", d: { id: guild.id } });
		hub.toGuild(guild.id, { t: "member_leave", d: { guild_id: guild.id, user_id: targetId } });
	});

	// Channels

	route("POST", "/api/guilds/:guild/channels", ({ user, params, body }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		requireOwner(guild, user);
		limit(actionLimit, user.id);
		const name = channelName(body.name);
		const { position } = db.get("SELECT COALESCE(MAX(position), -1) + 1 AS position FROM channels WHERE guild_id = ?", guild.id);
		const { id: channelId } = db.run("INSERT INTO channels (guild_id, name, position, created_at) VALUES (?, ?, ?, ?)", guild.id, name, position, Date.now());
		const channel = { id: channelId, guild_id: guild.id, name, position };
		hub.toGuild(guild.id, { t: "channel_create", d: channel });
		return channel;
	});

	route("PATCH", "/api/channels/:channel", ({ user, params, body }) =>
	{
		const channel = memberChannel(id(params.channel), user.id);
		requireOwner(channel, user);
		const name = channelName(body.name);
		db.run("UPDATE channels SET name = ? WHERE id = ?", name, channel.id);
		const payload = { id: channel.id, guild_id: channel.guild_id, name, position: channel.position };
		hub.toGuild(channel.guild_id, { t: "channel_update", d: payload });
		return payload;
	});

	route("DELETE", "/api/channels/:channel", ({ user, params }) =>
	{
		const channel = memberChannel(id(params.channel), user.id);
		requireOwner(channel, user);
		if (db.get("SELECT COUNT(*) AS n FROM channels WHERE guild_id = ?", channel.guild_id).n <= 1)
		{
			fail(400, "A server needs at least one channel");
		}
		db.run("DELETE FROM channels WHERE id = ?", channel.id);
		hub.toGuild(channel.guild_id, { t: "channel_delete", d: { id: channel.id, guild_id: channel.guild_id } });
	});

	// Messages

	route("GET", "/api/channels/:channel/messages", ({ user, params, query }) =>
	{
		const channel = memberChannel(id(params.channel), user.id);
		const before = query.has("before") ? id(query.get("before")) : Number.MAX_SAFE_INTEGER;
		const size = Math.min(100, Math.max(1, Number(query.get("limit")) || PAGE_SIZE));
		const rows = db.all(`${MESSAGE_SELECT} WHERE m.channel_id = ? AND m.id < ? ORDER BY m.id DESC LIMIT ?`, channel.id, before, size);
		return rows.reverse().map(messagePayload);
	});

	route("POST", "/api/channels/:channel/messages", ({ user, params, body }) =>
	{
		const channel = memberChannel(id(params.channel), user.id);
		limit(messageLimit, user.id);
		const content = messageContent(body.content);
		const { id: messageId } = db.run("INSERT INTO messages (channel_id, author_id, content, created_at) VALUES (?, ?, ?, ?)", channel.id, user.id, content, Date.now());
		const message = messagePayload(db.get(`${MESSAGE_SELECT} WHERE m.id = ?`, messageId));
		hub.toGuild(channel.guild_id, { t: "message_create", d: message });
		return message;
	});

	route("PATCH", "/api/messages/:message", ({ user, params, body }) =>
	{
		const { row } = messageFor(id(params.message), user.id);
		if (row.author_id !== user.id)
		{
			fail(403, "You can only edit your own messages");
		}
		const content = messageContent(body.content);
		const editedAt = Date.now();
		db.run("UPDATE messages SET content = ?, edited_at = ? WHERE id = ?", content, editedAt, row.id);
		const message = messagePayload({ ...row, content, edited_at: editedAt });
		hub.toGuild(row.guild_id, { t: "message_update", d: message });
		return message;
	});

	route("DELETE", "/api/messages/:message", ({ user, params }) =>
	{
		const { row, owner_id } = messageFor(id(params.message), user.id);
		if (row.author_id !== user.id && owner_id !== user.id)
		{
			fail(403, "You can't delete that message");
		}
		db.run("DELETE FROM messages WHERE id = ?", row.id);
		hub.toGuild(row.guild_id, { t: "message_delete", d: { id: row.id, channel_id: row.channel_id, guild_id: row.guild_id } });
	});

	// Invites

	route("POST", "/api/guilds/:guild/invites", ({ user, params }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		const existing = db.get("SELECT code FROM invites WHERE guild_id = ? AND creator_id = ?", guild.id, user.id);
		if (existing)
		{
			return { code: existing.code };
		}
		limit(actionLimit, user.id);
		const code = randomBytes(6).toString("base64url");
		db.run("INSERT INTO invites (code, guild_id, creator_id, created_at) VALUES (?, ?, ?, ?)", code, guild.id, user.id, Date.now());
		return { code };
	});

	route("DELETE", "/api/guilds/:guild/invites", ({ user, params }) =>
	{
		const guild = memberGuild(id(params.guild), user.id);
		requireOwner(guild, user);
		db.run("DELETE FROM invites WHERE guild_id = ?", guild.id);
	});

	function inviteGuild(code)
	{
		return db.get("SELECT g.* FROM invites i JOIN guilds g ON g.id = i.guild_id WHERE i.code = ?", String(code)) ?? fail(404, "That invite is invalid or has been reset");
	}

	route("GET", "/api/invites/:code", ({ user, params }) =>
	{
		const guild = inviteGuild(params.code);
		const { n } = db.get("SELECT COUNT(*) AS n FROM members WHERE guild_id = ?", guild.id);
		const joined = !!db.get("SELECT 1 FROM members WHERE guild_id = ? AND user_id = ?", guild.id, user.id);
		return { code: params.code, guild: { id: guild.id, name: guild.name }, member_count: n, joined };
	});

	route("POST", "/api/invites/:code", ({ user, params }) =>
	{
		const guild = inviteGuild(params.code);
		const joined = db.run("INSERT OR IGNORE INTO members (guild_id, user_id, joined_at) VALUES (?, ?, ?)", guild.id, user.id, Date.now()).changes > 0;
		const payload = guildPayload(guild);
		if (joined)
		{
			db.run("UPDATE invites SET uses = uses + 1 WHERE code = ?", params.code);
			hub.toUser(user.id, { t: "guild_create", d: payload });
			hub.toGuild(guild.id, { t: "member_join", d: { guild_id: guild.id, user: { ...publicUser(user), online: hub.isOnline(user.id) } } }, user.id);
		}
		return payload;
	});

	return async function handle(req, res)
	{
		const url = new URL(req.url, "http://localhost");
		let match = null;
		let found = null;
		for (const r of routes)
		{
			const m = r.pattern.exec(url.pathname);
			if (m && r.method === req.method)
			{
				match = m;
				found = r;
				break;
			}
		}
		if (!found)
		{
			send(res, 404, { error: "Not found" });
			return;
		}

		try
		{
			const ctx = { req, ip: clientIp(req), query: url.searchParams, params: {}, body: {}, user: null, token: null };
			found.keys.forEach((key, i) =>
			{
				ctx.params[key] = decodeURIComponent(match[i + 1]);
			});
			if (found.requireAuth)
			{
				const header = req.headers.authorization ?? "";
				ctx.token = header.startsWith("Bearer ") ? header.slice(7) : null;
				ctx.user = userFromToken(db, ctx.token) ?? fail(401, "Not logged in");
			}
			if (req.method === "POST" || req.method === "PATCH")
			{
				ctx.body = await readJson(req);
			}
			const result = await found.handler(ctx);
			send(res, result === undefined ? 204 : 200, result);
		}
		catch (err)
		{
			if (err instanceof HttpError)
			{
				send(res, err.status, { error: err.message });
			}
			else if (err instanceof URIError)
			{
				send(res, 400, { error: "Bad URL" });
			}
			else if (err?.code === "ERR_SQLITE_ERROR" && /UNIQUE/.test(err.message))
			{
				send(res, 409, { error: "That already exists" });
			}
			else
			{
				console.error(err);
				send(res, 500, { error: "Something went wrong on the server" });
			}
		}
	};
}
