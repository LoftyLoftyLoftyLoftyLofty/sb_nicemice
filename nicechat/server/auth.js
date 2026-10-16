import { scrypt, randomBytes, timingSafeEqual, createHash } from "node:crypto";
import { promisify } from "node:util";

const scryptAsync = promisify(scrypt);

export const USERNAME = /^[A-Za-z0-9_.-]{2,32}$/;

export async function hashPassword(password)
{
	const salt = randomBytes(16);
	const hash = await scryptAsync(password, salt, 64);
	return `scrypt$${salt.toString("base64")}$${hash.toString("base64")}`;
}

export async function verifyPassword(password, stored)
{
	const [kind, salt, hash] = stored.split("$");
	if (kind !== "scrypt" || !salt || !hash)
	{
		return false;
	}
	const expected = Buffer.from(hash, "base64");
	const actual = await scryptAsync(password, Buffer.from(salt, "base64"), expected.length);
	return timingSafeEqual(expected, actual);
}

export function randomPassword()
{
	return randomBytes(12).toString("base64url");
}

export function hashToken(token)
{
	return createHash("sha256").update(token).digest("hex");
}

export function createSession(db, userId)
{
	const token = randomBytes(32).toString("base64url");
	db.run("INSERT INTO sessions (token_hash, user_id, created_at) VALUES (?, ?, ?)", hashToken(token), userId, Date.now());
	return token;
}

export function userFromToken(db, token)
{
	if (typeof token !== "string" || !token)
	{
		return null;
	}
	return db.get("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND u.disabled = 0", hashToken(token)) ?? null;
}

export function publicUser(user)
{
	return { id: user.id, username: user.username, display_name: user.display_name };
}
