import { DatabaseSync } from "node:sqlite";
import { mkdirSync } from "node:fs";
import { dirname } from "node:path";

const SCHEMA = `
CREATE TABLE IF NOT EXISTS users (
	id INTEGER PRIMARY KEY,
	username TEXT NOT NULL UNIQUE COLLATE NOCASE,
	display_name TEXT NOT NULL,
	password_hash TEXT NOT NULL,
	disabled INTEGER NOT NULL DEFAULT 0,
	created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
	token_hash TEXT PRIMARY KEY,
	user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS guilds (
	id INTEGER PRIMARY KEY,
	name TEXT NOT NULL,
	owner_id INTEGER NOT NULL REFERENCES users(id),
	created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
	guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
	user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	joined_at INTEGER NOT NULL,
	PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS members_user ON members(user_id);
CREATE TABLE IF NOT EXISTS channels (
	id INTEGER PRIMARY KEY,
	guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
	name TEXT NOT NULL,
	position INTEGER NOT NULL,
	created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS channels_guild ON channels(guild_id);
CREATE TABLE IF NOT EXISTS messages (
	id INTEGER PRIMARY KEY,
	channel_id INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
	author_id INTEGER NOT NULL REFERENCES users(id),
	content TEXT NOT NULL,
	created_at INTEGER NOT NULL,
	edited_at INTEGER
);
CREATE INDEX IF NOT EXISTS messages_channel ON messages(channel_id, id);
CREATE TABLE IF NOT EXISTS invites (
	code TEXT PRIMARY KEY,
	guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
	creator_id INTEGER NOT NULL REFERENCES users(id),
	uses INTEGER NOT NULL DEFAULT 0,
	created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS invites_guild ON invites(guild_id);
`;

export function openDb(file)
{
	if (file !== ":memory:")
	{
		mkdirSync(dirname(file), { recursive: true });
	}
	const db = new DatabaseSync(file);
	db.exec("PRAGMA journal_mode = WAL");
	db.exec("PRAGMA foreign_keys = ON");
	db.exec(SCHEMA);

	const cache = new Map();
	function stmt(sql)
	{
		let s = cache.get(sql);
		if (!s)
		{
			s = db.prepare(sql);
			cache.set(sql, s);
		}
		return s;
	}

	return {
		get: (sql, ...args) => stmt(sql).get(...args),
		all: (sql, ...args) => stmt(sql).all(...args),
		run(sql, ...args)
		{
			const result = stmt(sql).run(...args);
			return { changes: Number(result.changes), id: Number(result.lastInsertRowid) };
		},
		tx(fn)
		{
			db.exec("BEGIN");
			try
			{
				const result = fn();
				db.exec("COMMIT");
				return result;
			}
			catch (err)
			{
				db.exec("ROLLBACK");
				throw err;
			}
		},
		close: () => db.close()
	};
}
