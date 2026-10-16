import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import WebSocket from "ws";
import { createApp } from "../server/app.js";

let app;
let base;

before(async () =>
{
	app = createApp({ dbPath: ":memory:", registration: "open", trustProxy: false });
	const port = await app.listen(0, "127.0.0.1");
	base = `http://127.0.0.1:${port}`;
});

after(() => app.close());

async function call(method, path, token, body)
{
	const res = await fetch(base + "/api" + path, {
		method,
		headers: { "content-type": "application/json", ...(token ? { authorization: `Bearer ${token}` } : {}) },
		body: body ? JSON.stringify(body) : undefined
	});
	return { status: res.status, data: res.status === 204 ? null : await res.json() };
}

function gateway(token)
{
	return new Promise((resolve, reject) =>
	{
		const ws = new WebSocket(base.replace("http", "ws") + "/gateway");
		const events = [];
		const waiters = [];
		ws.on("message", (raw) =>
		{
			const ev = JSON.parse(raw);
			events.push(ev);
			for (const w of waiters.splice(0))
			{
				w();
			}
			if (ev.t === "ready")
			{
				resolve(socket);
			}
		});
		ws.on("open", () => ws.send(JSON.stringify({ op: "auth", token })));
		ws.on("close", (code) => reject(new Error(`closed ${code}`)));
		const socket = {
			ws,
			events,
			async next(type)
			{
				for (;;)
				{
					const i = events.findIndex((e) => e.t === type);
					if (i >= 0)
					{
						return events.splice(i, 1)[0].d;
					}
					await new Promise((r) => waiters.push(r));
				}
			}
		};
	});
}

test("full chat flow", async () =>
{
	const alice = await call("POST", "/register", null, { username: "alice", password: "correct horse" });
	assert.equal(alice.status, 200);
	const bob = await call("POST", "/register", null, { username: "bob", password: "battery staple" });
	assert.equal((await call("POST", "/register", null, { username: "ALICE", password: "whatever123" })).status, 409);
	assert.equal((await call("POST", "/login", null, { username: "alice", password: "wrong pass" })).status, 401);
	assert.equal((await call("POST", "/login", null, { username: "alice", password: "correct horse" })).status, 200);

	const a = alice.data.token;
	const b = bob.data.token;

	const guild = (await call("POST", "/guilds", a, { name: "Mouse House" })).data;
	assert.equal(guild.channels[0].name, "general");
	const general = guild.channels[0].id;

	assert.equal((await call("GET", `/channels/${general}/messages`, b)).status, 404);

	const { code } = (await call("POST", `/guilds/${guild.id}/invites`, a)).data;
	assert.equal((await call("POST", `/guilds/${guild.id}/invites`, a)).data.code, code);
	assert.equal((await call("GET", `/invites/${code}`, b)).data.guild.name, "Mouse House");

	const aliceWs = await gateway(a);
	const bobJoined = await call("POST", `/invites/${code}`, b);
	assert.equal(bobJoined.data.id, guild.id);
	assert.equal((await aliceWs.next("member_join")).user.username, "bob");

	const bobWs = await gateway(b);
	assert.equal((await aliceWs.next("presence")).online, true);

	const sent = await call("POST", `/channels/${general}/messages`, b, { content: "squeak <b>hi</b>" });
	assert.equal(sent.status, 200);
	const received = await aliceWs.next("message_create");
	assert.equal(received.content, "squeak <b>hi</b>");
	assert.equal(received.author.username, "bob");

	assert.equal((await call("PATCH", `/messages/${sent.data.id}`, a, { content: "hijack" })).status, 403);
	assert.equal((await call("PATCH", `/messages/${sent.data.id}`, b, { content: "edited" })).data.content, "edited");
	assert.equal((await aliceWs.next("message_update")).content, "edited");

	assert.equal((await call("POST", `/guilds/${guild.id}/channels`, b, { name: "nope" })).status, 403);
	const memes = (await call("POST", `/guilds/${guild.id}/channels`, a, { name: "Cheese Memes!" })).data;
	assert.equal(memes.name, "cheese-memes");
	assert.equal((await bobWs.next("channel_create")).id, memes.id);

	bobWs.ws.send(JSON.stringify({ op: "typing", channel_id: memes.id }));
	assert.equal((await aliceWs.next("typing")).user_id, bob.data.user.id);

	for (let i = 0; i < 3; i++)
	{
		await call("POST", `/channels/${memes.id}/messages`, a, { content: `msg ${i}` });
	}
	const page = (await call("GET", `/channels/${memes.id}/messages?limit=2`, b)).data;
	assert.deepEqual(page.map((m) => m.content), ["msg 1", "msg 2"]);
	const older = (await call("GET", `/channels/${memes.id}/messages?limit=2&before=${page[0].id}`, b)).data;
	assert.deepEqual(older.map((m) => m.content), ["msg 0"]);

	assert.equal((await call("DELETE", `/messages/${sent.data.id}`, a)).status, 204);
	assert.equal((await bobWs.next("message_delete")).id, sent.data.id);

	assert.equal((await call("POST", `/guilds/${guild.id}/leave`, a)).status, 400);
	assert.equal((await call("POST", `/guilds/${guild.id}/leave`, b)).status, 204);
	assert.equal((await bobWs.next("guild_delete")).id, guild.id);
	assert.equal((await call("GET", `/channels/${general}/messages`, b)).status, 404);

	const meBefore = (await call("GET", "/me", a)).data;
	assert.equal(meBefore.guilds.length, 1);
	assert.equal((await call("DELETE", `/guilds/${guild.id}`, a)).status, 204);
	assert.equal((await call("GET", "/me", a)).data.guilds.length, 0);

	assert.equal((await call("POST", "/logout", a)).status, 204);
	assert.equal((await call("GET", "/me", a)).status, 401);

	aliceWs.ws.close();
	bobWs.ws.close();
});

test("gateway rejects bad tokens", async () =>
{
	await assert.rejects(gateway("not-a-token"), /closed 4001/);
});

test("static files and path traversal", async () =>
{
	const index = await fetch(base + "/invite/abc");
	assert.equal(index.status, 200);
	assert.match(await index.text(), /<title>NiceChat<\/title>/);
	assert.equal((await fetch(base + "/..%2fserver%2fdb.js")).status, 404);
	assert.equal((await fetch(base + "/nope.js")).status, 404);
});
