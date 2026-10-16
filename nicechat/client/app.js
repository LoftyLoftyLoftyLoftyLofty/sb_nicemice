import { renderMarkdown } from "./markdown.js";

const PAGE_SIZE = 50;
const GROUP_WINDOW_MS = 7 * 60 * 1000;
const TYPING_SHOW_MS = 6000;
const TYPING_SEND_MS = 3000;

const $ = (id) => document.getElementById(id);

const state = {
	token: load("nicechat.token"),
	me: null,
	users: new Map(),
	guilds: new Map(),
	guildId: null,
	channelId: null,
	messages: new Map(),
	hasMore: new Map(),
	loading: new Set(),
	members: new Map(),
	online: new Set(),
	unread: new Set(),
	typing: new Map(),
	editingId: null,
	pendingInvite: null
};

// Storage

function load(key)
{
	try
	{
		return localStorage.getItem(key);
	}
	catch
	{
		return null;
	}
}

function save(key, value)
{
	try
	{
		if (value === null)
		{
			localStorage.removeItem(key);
		}
		else
		{
			localStorage.setItem(key, String(value));
		}
	}
	catch
	{
	}
}

// DOM helpers

function el(tag, className, text)
{
	const node = document.createElement(tag);
	if (className)
	{
		node.className = className;
	}
	if (text !== undefined)
	{
		node.textContent = text;
	}
	return node;
}

function button(label, className, onClick)
{
	const b = el("button", className, label);
	b.type = "button";
	b.addEventListener("click", onClick);
	return b;
}

function show(node, visible)
{
	node.classList.toggle("hidden", !visible);
}

function hue(userId)
{
	return (userId * 137) % 360;
}

function avatar(user, className = "avatar")
{
	const node = el("div", className, (user?.display_name ?? "?").slice(0, 1).toUpperCase());
	node.style.background = `hsl(${hue(user?.id ?? 0)} 55% 50%)`;
	return node;
}

function toast(message)
{
	const node = el("div", "toast", message);
	$("toasts").append(node);
	setTimeout(() => node.remove(), 4000);
}

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const dateFormat = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "long", day: "numeric" });

function formatTimestamp(ms)
{
	const date = new Date(ms);
	const today = new Date();
	const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
	if (date.toDateString() === today.toDateString())
	{
		return `Today at ${timeFormat.format(date)}`;
	}
	if (date.toDateString() === yesterday.toDateString())
	{
		return `Yesterday at ${timeFormat.format(date)}`;
	}
	return `${dateFormat.format(date)} ${timeFormat.format(date)}`;
}

// API

async function api(method, path, body)
{
	const headers = { "content-type": "application/json" };
	if (state.token)
	{
		headers.authorization = `Bearer ${state.token}`;
	}
	const res = await fetch("/api" + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
	const data = res.status === 204 ? null : await res.json().catch(() => null);
	if (res.status === 401 && state.token && path !== "/me/password")
	{
		logout();
	}
	if (!res.ok)
	{
		throw new Error(data?.error ?? `Request failed (${res.status})`);
	}
	return data;
}

// State updates

function upsertUser(user)
{
	state.users.set(user.id, { ...state.users.get(user.id), ...user });
}

function storeMessage(m)
{
	upsertUser(m.author);
	return { id: m.id, channel_id: m.channel_id, guild_id: m.guild_id, author_id: m.author.id, content: m.content, created_at: m.created_at, edited_at: m.edited_at };
}

function addGuild(guild)
{
	state.guilds.set(guild.id, guild);
	renderRail();
}

function removeGuild(guildId)
{
	const guild = state.guilds.get(guildId);
	if (!guild)
	{
		return;
	}
	state.guilds.delete(guildId);
	state.members.delete(guildId);
	for (const c of guild.channels)
	{
		state.messages.delete(c.id);
		state.unread.delete(c.id);
	}
	if (state.guildId === guildId)
	{
		selectGuild(state.guilds.keys().next().value ?? null);
	}
	else
	{
		renderRail();
	}
}

function currentGuild()
{
	return state.guilds.get(state.guildId) ?? null;
}

function currentChannel()
{
	return currentGuild()?.channels.find((c) => c.id === state.channelId) ?? null;
}

function findChannel(channelId)
{
	for (const g of state.guilds.values())
	{
		const c = g.channels.find((ch) => ch.id === channelId);
		if (c)
		{
			return c;
		}
	}
	return null;
}

async function loadMe()
{
	const data = await api("GET", "/me");
	state.me = data.user;
	upsertUser(data.user);
	state.guilds = new Map(data.guilds.map((g) => [g.id, g]));
}

async function loadMessages(channelId, older = false)
{
	const existing = state.messages.get(channelId);
	if (state.loading.has(channelId) || (older && (!existing?.length || !state.hasMore.get(channelId))))
	{
		return;
	}
	state.loading.add(channelId);
	try
	{
		const before = older ? `&before=${existing[0].id}` : "";
		const rows = await api("GET", `/channels/${channelId}/messages?limit=${PAGE_SIZE}${before}`);
		const list = rows.map(storeMessage);
		state.messages.set(channelId, older ? list.concat(state.messages.get(channelId) ?? []) : list);
		state.hasMore.set(channelId, rows.length === PAGE_SIZE);
	}
	catch (err)
	{
		toast(err.message);
	}
	finally
	{
		state.loading.delete(channelId);
	}
	if (channelId === state.channelId)
	{
		renderMessages(older ? "preserve" : "bottom");
	}
}

async function loadMembers(guildId)
{
	try
	{
		const rows = await api("GET", `/guilds/${guildId}/members`);
		for (const u of rows)
		{
			upsertUser(u);
			if (u.online)
			{
				state.online.add(u.id);
			}
		}
		state.members.set(guildId, rows.map((u) => u.id));
		if (guildId === state.guildId)
		{
			renderMembers();
		}
	}
	catch (err)
	{
		toast(err.message);
	}
}

// Navigation

function selectGuild(guildId)
{
	state.guildId = guildId;
	const guild = currentGuild();
	renderRail();
	show($("welcome"), !guild);
	show($("messages"), !!guild);
	show($("composer"), !!guild);
	show($("members"), !!guild);
	show($("guild-header"), !!guild);
	show($("chat-hash"), !!guild);
	closeGuildMenu();
	if (!guild)
	{
		state.channelId = null;
		$("channels").replaceChildren();
		$("channel-name").textContent = "";
		$("typing").textContent = "";
		return;
	}
	save("nicechat.guild", guild.id);
	$("guild-name").textContent = guild.name;
	if (!state.members.has(guild.id))
	{
		loadMembers(guild.id);
	}
	renderMembers();
	const remembered = Number(load(`nicechat.channel.${guild.id}`));
	const channel = guild.channels.find((c) => c.id === remembered) ?? guild.channels[0];
	selectChannel(channel.id);
}

function selectChannel(channelId)
{
	state.channelId = channelId;
	state.editingId = null;
	state.unread.delete(channelId);
	save(`nicechat.channel.${state.guildId}`, channelId);
	const channel = currentChannel();
	$("channel-name").textContent = channel?.name ?? "";
	$("composer-input").placeholder = `Message #${channel?.name ?? ""}`;
	renderRail();
	renderChannels();
	renderTyping();
	if (state.messages.has(channelId))
	{
		renderMessages("bottom");
	}
	else
	{
		$("messages").replaceChildren(el("div", "empty", "Loading…"));
		loadMessages(channelId);
	}
	if (matchMedia("(pointer: fine)").matches)
	{
		$("composer-input").focus();
	}
}

// Rendering

function renderRail()
{
	const rail = $("rail");
	const items = [];
	for (const g of state.guilds.values())
	{
		const initials = g.name.split(/\s+/).map((w) => w[0]).join("").slice(0, 3);
		const b = button(initials, "rail-item", () => selectGuild(g.id));
		b.title = g.name;
		b.classList.toggle("active", g.id === state.guildId);
		b.classList.toggle("unread", g.channels.some((c) => state.unread.has(c.id)));
		items.push(b);
	}
	const add = button("+", "rail-item rail-add", openAddServer);
	add.title = "Add a server";
	items.push(add);
	rail.replaceChildren(...items);
}

function renderChannels()
{
	const guild = currentGuild();
	if (!guild)
	{
		return;
	}
	$("guild-name").textContent = guild.name;
	const owner = guild.owner_id === state.me.id;
	const header = el("div", "channels-heading");
	header.append(el("span", null, "Text channels"));
	if (owner)
	{
		const add = button("+", "icon-button", openCreateChannel);
		add.title = "Create channel";
		header.append(add);
	}
	const items = [header];
	for (const c of guild.channels)
	{
		const row = el("div", "channel");
		row.classList.toggle("active", c.id === state.channelId);
		row.classList.toggle("unread", state.unread.has(c.id));
		row.addEventListener("click", () =>
		{
			$("app").classList.remove("drawer-open");
			selectChannel(c.id);
		});
		row.append(el("span", "hash", "#"), el("span", "channel-label", c.name));
		if (owner)
		{
			const edit = button("⚙", "icon-button channel-edit", (e) =>
			{
				e.stopPropagation();
				openEditChannel(c);
			});
			edit.title = "Edit channel";
			row.append(edit);
		}
		items.push(row);
	}
	$("channels").replaceChildren(...items);
}

function renderUserbar()
{
	const me = state.users.get(state.me.id);
	$("me-avatar").replaceWith(Object.assign(avatar(me), { id: "me-avatar" }));
	$("me-display").textContent = me.display_name;
	$("me-username").textContent = `@${me.username}`;
}

function renderMessages(scroll = "auto")
{
	const box = $("messages");
	const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
	const top = box.scrollTop;
	const fromBottom = box.scrollHeight - top;
	const channel = currentChannel();
	const guild = currentGuild();
	const list = state.messages.get(state.channelId) ?? [];
	const frag = document.createDocumentFragment();

	if (state.hasMore.get(state.channelId))
	{
		frag.append(el("div", "history-hint", "Loading older messages…"));
	}
	else if (channel)
	{
		const start = el("div", "channel-start");
		start.append(el("div", "channel-start-icon", "#"), el("h2", null, `Welcome to #${channel.name}`), el("p", null, `This is the start of the #${channel.name} channel.`));
		frag.append(start);
	}

	let prev = null;
	for (const m of list)
	{
		const day = new Date(m.created_at).toDateString();
		const newDay = !prev || new Date(prev.created_at).toDateString() !== day;
		if (newDay)
		{
			frag.append(el("div", "day-divider", dateFormat.format(new Date(m.created_at))));
		}
		const grouped = !newDay && prev.author_id === m.author_id && m.created_at - prev.created_at < GROUP_WINDOW_MS;
		const author = state.users.get(m.author_id);
		const row = el("div", grouped ? "msg grouped" : "msg");
		row.dataset.id = m.id;

		if (grouped)
		{
			row.append(el("time", "msg-gutter-time", timeFormat.format(new Date(m.created_at))));
		}
		else
		{
			row.append(avatar(author, "avatar msg-avatar"));
		}

		const body = el("div", "msg-body");
		if (!grouped)
		{
			const head = el("div", "msg-head");
			const name = el("span", "msg-author", author?.display_name ?? "Unknown");
			name.style.color = `hsl(${hue(m.author_id)} 70% 72%)`;
			name.title = `@${author?.username ?? ""}`;
			head.append(name, el("time", "msg-time", formatTimestamp(m.created_at)));
			body.append(head);
		}

		if (state.editingId === m.id)
		{
			body.append(editor(m));
		}
		else
		{
			const content = el("div", "msg-content");
			content.innerHTML = renderMarkdown(m.content);
			if (m.edited_at)
			{
				const edited = el("span", "msg-edited", " (edited)");
				edited.title = formatTimestamp(m.edited_at);
				content.append(edited);
			}
			body.append(content);
		}
		row.append(body);

		const mine = m.author_id === state.me.id;
		if (mine || guild?.owner_id === state.me.id)
		{
			const actions = el("div", "msg-actions");
			if (mine)
			{
				actions.append(button("Edit", null, () => startEditing(m.id)));
			}
			actions.append(button("Delete", "danger-text", () => confirmDeleteMessage(m)));
			row.append(actions);
		}

		frag.append(row);
		prev = m;
	}

	box.replaceChildren(frag);
	if (scroll === "bottom" || (scroll === "auto" && atBottom))
	{
		box.scrollTop = box.scrollHeight;
	}
	else if (scroll === "preserve")
	{
		box.scrollTop = box.scrollHeight - fromBottom;
	}
	else
	{
		box.scrollTop = top;
	}
}

function editor(m)
{
	const wrap = el("div", "msg-editor");
	const input = el("textarea");
	input.value = m.content;
	input.maxLength = 4000;
	const hint = el("div", "msg-editor-hint", "Escape to cancel · Enter to save");
	const finish = () =>
	{
		state.editingId = null;
		renderMessages("auto");
	};
	input.addEventListener("keydown", async (e) =>
	{
		if (e.key === "Escape")
		{
			finish();
		}
		else if (e.key === "Enter" && !e.shiftKey && !e.isComposing)
		{
			e.preventDefault();
			const content = input.value;
			if (content.trim() === m.content.trim())
			{
				finish();
				return;
			}
			if (!content.trim())
			{
				finish();
				confirmDeleteMessage(m);
				return;
			}
			try
			{
				applyMessageUpdate(await api("PATCH", `/messages/${m.id}`, { content }));
				finish();
			}
			catch (err)
			{
				toast(err.message);
			}
		}
	});
	wrap.append(input, hint);
	requestAnimationFrame(() =>
	{
		input.focus();
		input.setSelectionRange(input.value.length, input.value.length);
		autosize(input);
	});
	input.addEventListener("input", () => autosize(input));
	return wrap;
}

function startEditing(messageId)
{
	state.editingId = messageId;
	renderMessages("auto");
}

function renderMembers()
{
	const guild = currentGuild();
	const box = $("members");
	if (!guild)
	{
		box.replaceChildren();
		return;
	}
	const ids = state.members.get(guild.id);
	if (!ids)
	{
		box.replaceChildren(el("div", "members-heading", "Members"));
		return;
	}
	const sorted = ids.map((id) => state.users.get(id)).filter(Boolean).sort((a, b) => a.display_name.localeCompare(b.display_name));
	const online = sorted.filter((u) => state.online.has(u.id));
	const offline = sorted.filter((u) => !state.online.has(u.id));
	const owner = guild.owner_id === state.me.id;
	const nodes = [];
	for (const [label, users, isOnline] of [["Online", online, true], ["Offline", offline, false]])
	{
		if (!users.length)
		{
			continue;
		}
		nodes.push(el("div", "members-heading", `${label} — ${users.length}`));
		for (const u of users)
		{
			const row = el("div", isOnline ? "member" : "member offline");
			const pic = avatar(u);
			pic.append(el("span", isOnline ? "presence online" : "presence"));
			const name = el("span", "member-name", u.display_name);
			name.title = `@${u.username}`;
			row.append(pic, name);
			if (u.id === guild.owner_id)
			{
				const crown = el("span", "crown", "♛");
				crown.title = "Server owner";
				row.append(crown);
			}
			if (owner && u.id !== state.me.id)
			{
				row.append(button("Kick", "member-kick danger-text", () => confirmKick(guild, u)));
			}
			nodes.push(row);
		}
	}
	box.replaceChildren(...nodes);
}

function renderTyping()
{
	const typers = [...(state.typing.get(state.channelId)?.keys() ?? [])].map((id) => state.users.get(id)?.display_name ?? "Someone");
	let text = "";
	if (typers.length === 1)
	{
		text = `${typers[0]} is typing…`;
	}
	else if (typers.length === 2)
	{
		text = `${typers[0]} and ${typers[1]} are typing…`;
	}
	else if (typers.length > 2)
	{
		text = "Several people are typing…";
	}
	$("typing").textContent = text;
}

function setConnectionStatus(text)
{
	const node = $("connection-status");
	node.textContent = text ?? "";
	show(node, !!text);
}

// Realtime

let socket = null;
let retries = 0;
let connectedBefore = false;
let reconnectTimer = null;

function connect()
{
	const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/gateway`);
	socket = ws;
	ws.addEventListener("open", () => ws.send(JSON.stringify({ op: "auth", token: state.token })));
	ws.addEventListener("message", (e) =>
	{
		let event;
		try
		{
			event = JSON.parse(e.data);
		}
		catch
		{
			return;
		}
		handleEvent(event);
	});
	ws.addEventListener("close", (e) =>
	{
		if (socket !== ws)
		{
			return;
		}
		socket = null;
		if (e.code === 4001)
		{
			logout();
			return;
		}
		setConnectionStatus("Reconnecting…");
		reconnectTimer = setTimeout(connect, Math.min(30000, 1000 * 2 ** retries++));
	});
}

function disconnect()
{
	clearTimeout(reconnectTimer);
	const ws = socket;
	socket = null;
	ws?.close();
	connectedBefore = false;
	retries = 0;
}

async function resync()
{
	try
	{
		await loadMe();
	}
	catch
	{
		return;
	}
	state.messages.clear();
	state.hasMore.clear();
	state.members.clear();
	const keep = state.guilds.has(state.guildId) ? state.guildId : state.guilds.keys().next().value ?? null;
	selectGuild(keep);
	renderUserbar();
}

function applyMessageUpdate(raw)
{
	const m = storeMessage(raw);
	const list = state.messages.get(m.channel_id);
	const i = list?.findIndex((x) => x.id === m.id) ?? -1;
	if (i >= 0)
	{
		list[i] = m;
		if (m.channel_id === state.channelId)
		{
			renderMessages("auto");
		}
	}
}

function addMessage(raw)
{
	const m = storeMessage(raw);
	const list = state.messages.get(m.channel_id);
	if (list && !list.some((x) => x.id === m.id))
	{
		list.push(m);
		list.sort((a, b) => a.id - b.id);
	}
	clearTyping(m.channel_id, m.author_id);
	if (m.channel_id === state.channelId)
	{
		renderMessages(m.author_id === state.me.id ? "bottom" : "auto");
	}
	else if (m.author_id !== state.me.id)
	{
		state.unread.add(m.channel_id);
		renderRail();
		if (m.guild_id === state.guildId)
		{
			renderChannels();
		}
	}
	if (document.hidden && m.author_id !== state.me.id)
	{
		document.title = "• NiceChat";
	}
}

function clearTyping(channelId, userId)
{
	const map = state.typing.get(channelId);
	if (map?.has(userId))
	{
		clearTimeout(map.get(userId));
		map.delete(userId);
		if (channelId === state.channelId)
		{
			renderTyping();
		}
	}
}

function handleEvent({ t, d })
{
	switch (t)
	{
		case "ready":
		{
			retries = 0;
			setConnectionStatus(null);
			state.online = new Set(d.online);
			state.online.add(d.user.id);
			if (connectedBefore)
			{
				resync();
			}
			connectedBefore = true;
			renderMembers();
			break;
		}
		case "message_create":
		{
			addMessage(d);
			break;
		}
		case "message_update":
		{
			applyMessageUpdate(d);
			break;
		}
		case "message_delete":
		{
			const list = state.messages.get(d.channel_id);
			if (list)
			{
				state.messages.set(d.channel_id, list.filter((m) => m.id !== d.id));
				if (d.channel_id === state.channelId)
				{
					if (state.editingId === d.id)
					{
						state.editingId = null;
					}
					renderMessages("auto");
				}
			}
			break;
		}
		case "channel_create":
		case "channel_update":
		{
			const guild = state.guilds.get(d.guild_id);
			if (!guild)
			{
				break;
			}
			guild.channels = guild.channels.filter((c) => c.id !== d.id).concat(d).sort((a, b) => a.position - b.position || a.id - b.id);
			if (guild.id === state.guildId)
			{
				renderChannels();
				if (d.id === state.channelId)
				{
					$("channel-name").textContent = d.name;
					$("composer-input").placeholder = `Message #${d.name}`;
				}
			}
			break;
		}
		case "channel_delete":
		{
			const guild = state.guilds.get(d.guild_id);
			if (!guild)
			{
				break;
			}
			guild.channels = guild.channels.filter((c) => c.id !== d.id);
			state.messages.delete(d.id);
			state.unread.delete(d.id);
			if (d.id === state.channelId)
			{
				selectChannel(guild.channels[0].id);
			}
			else if (guild.id === state.guildId)
			{
				renderChannels();
			}
			break;
		}
		case "guild_create":
		{
			addGuild(d);
			break;
		}
		case "guild_update":
		{
			const guild = state.guilds.get(d.id);
			if (guild)
			{
				guild.name = d.name;
				renderRail();
				if (guild.id === state.guildId)
				{
					$("guild-name").textContent = d.name;
				}
			}
			break;
		}
		case "guild_delete":
		{
			removeGuild(d.id);
			break;
		}
		case "member_join":
		{
			upsertUser(d.user);
			if (d.user.online)
			{
				state.online.add(d.user.id);
			}
			const ids = state.members.get(d.guild_id);
			if (ids && !ids.includes(d.user.id))
			{
				ids.push(d.user.id);
			}
			if (d.guild_id === state.guildId)
			{
				renderMembers();
			}
			break;
		}
		case "member_leave":
		{
			const ids = state.members.get(d.guild_id);
			if (ids)
			{
				state.members.set(d.guild_id, ids.filter((id) => id !== d.user_id));
			}
			if (d.guild_id === state.guildId)
			{
				renderMembers();
			}
			break;
		}
		case "presence":
		{
			if (d.online)
			{
				state.online.add(d.user_id);
			}
			else
			{
				state.online.delete(d.user_id);
			}
			renderMembers();
			break;
		}
		case "user_update":
		{
			upsertUser(d);
			if (d.id === state.me.id)
			{
				renderUserbar();
			}
			renderMembers();
			renderMessages("auto");
			break;
		}
		case "typing":
		{
			let map = state.typing.get(d.channel_id);
			if (!map)
			{
				map = new Map();
				state.typing.set(d.channel_id, map);
			}
			clearTimeout(map.get(d.user_id));
			map.set(d.user_id, setTimeout(() => clearTyping(d.channel_id, d.user_id), TYPING_SHOW_MS));
			if (d.channel_id === state.channelId)
			{
				renderTyping();
			}
			break;
		}
	}
}

// Composer

let lastTypingSent = 0;

function autosize(textarea)
{
	textarea.style.height = "auto";
	textarea.style.height = `${Math.min(textarea.scrollHeight, 240)}px`;
}

async function sendMessage()
{
	const input = $("composer-input");
	const content = input.value;
	const channelId = state.channelId;
	if (!content.trim() || !channelId)
	{
		return;
	}
	input.value = "";
	autosize(input);
	lastTypingSent = 0;
	try
	{
		addMessage(await api("POST", `/channels/${channelId}/messages`, { content }));
	}
	catch (err)
	{
		if (!input.value)
		{
			input.value = content;
			autosize(input);
		}
		toast(err.message);
	}
}

function setupComposer()
{
	const input = $("composer-input");
	$("composer").addEventListener("submit", (e) =>
	{
		e.preventDefault();
		sendMessage();
	});
	input.addEventListener("keydown", (e) =>
	{
		if (e.key === "Enter" && !e.shiftKey && !e.isComposing)
		{
			e.preventDefault();
			sendMessage();
		}
		else if (e.key === "ArrowUp" && !input.value)
		{
			const mine = (state.messages.get(state.channelId) ?? []).filter((m) => m.author_id === state.me.id).at(-1);
			if (mine)
			{
				e.preventDefault();
				startEditing(mine.id);
			}
		}
	});
	input.addEventListener("input", () =>
	{
		autosize(input);
		if (input.value && socket?.readyState === WebSocket.OPEN && Date.now() - lastTypingSent > TYPING_SEND_MS)
		{
			lastTypingSent = Date.now();
			socket.send(JSON.stringify({ op: "typing", channel_id: state.channelId }));
		}
	});
	$("messages").addEventListener("scroll", () =>
	{
		if ($("messages").scrollTop < 300 && state.channelId)
		{
			loadMessages(state.channelId, true);
		}
	});
	$("messages").addEventListener("click", (e) =>
	{
		if (e.target.classList.contains("spoiler"))
		{
			e.target.classList.add("revealed");
		}
	});
}

// Modals

let closeActiveModal = null;

function openModal(title, build)
{
	closeActiveModal?.();
	const backdrop = el("div", "backdrop");
	const box = el("div", "modal");
	box.setAttribute("role", "dialog");
	box.append(el("h2", null, title));
	const onKey = (e) =>
	{
		if (e.key === "Escape")
		{
			close();
		}
	};
	function close()
	{
		backdrop.remove();
		document.removeEventListener("keydown", onKey);
		if (closeActiveModal === close)
		{
			closeActiveModal = null;
		}
	}
	closeActiveModal = close;
	backdrop.addEventListener("mousedown", (e) =>
	{
		if (e.target === backdrop)
		{
			close();
		}
	});
	document.addEventListener("keydown", onKey);
	build(box, close);
	backdrop.append(box);
	$("modal-root").append(backdrop);
	box.querySelector("input, textarea")?.focus();
	return close;
}

function formModal({ title, description, fields = [], submitLabel = "Save", danger = false, extra = null, onSubmit })
{
	openModal(title, (box, close) =>
	{
		if (description)
		{
			box.append(el("p", "modal-text", description));
		}
		const form = el("form");
		for (const f of fields)
		{
			const label = el("label", null, f.label);
			const input = el("input");
			input.name = f.name;
			input.type = f.type ?? "text";
			input.value = f.value ?? "";
			input.placeholder = f.placeholder ?? "";
			input.autocomplete = f.autocomplete ?? "off";
			input.spellcheck = false;
			if (f.maxLength)
			{
				input.maxLength = f.maxLength;
			}
			label.append(input);
			form.append(label);
		}
		const error = el("p", "error");
		const actions = el("div", "modal-actions");
		if (extra)
		{
			actions.append(button(extra.label, "danger-text extra", () => extra.onClick(close)));
		}
		const submit = el("button", danger ? "danger" : null, submitLabel);
		submit.type = "submit";
		actions.append(button("Cancel", "secondary", close), submit);
		form.append(error, actions);
		form.addEventListener("submit", async (e) =>
		{
			e.preventDefault();
			submit.disabled = true;
			error.textContent = "";
			try
			{
				await onSubmit(Object.fromEntries(new FormData(form)), close);
				close();
			}
			catch (err)
			{
				error.textContent = err.message;
				submit.disabled = false;
			}
		});
		box.append(form);
	});
}

function openAddServer()
{
	openModal("Add a server", (box, close) =>
	{
		box.append(el("p", "modal-text", "Your server, your rules. Nobody else can lock you out of it."));
		const actions = el("div", "modal-choices");
		actions.append(
			button("Create my own", null, () =>
			{
				close();
				openCreateServer();
			}),
			button("Join with an invite", "secondary", () =>
			{
				close();
				openJoinServer();
			})
		);
		box.append(actions);
	});
}

function openCreateServer()
{
	formModal({
		title: "Create a server",
		fields: [{ name: "name", label: "Server name", value: `${state.me.display_name}'s server`, maxLength: 100 }],
		submitLabel: "Create",
		onSubmit: async ({ name }) =>
		{
			const guild = await api("POST", "/guilds", { name });
			addGuild(guild);
			selectGuild(guild.id);
		}
	});
}

function inviteCode(text)
{
	const match = text.trim().match(/([A-Za-z0-9_-]+)\/?$/);
	return match ? match[1] : null;
}

function openJoinServer()
{
	formModal({
		title: "Join a server",
		description: "Paste an invite link or code.",
		fields: [{ name: "invite", label: "Invite", placeholder: `${location.origin}/invite/AbC123xy` }],
		submitLabel: "Continue",
		onSubmit: async ({ invite }) =>
		{
			const code = inviteCode(invite);
			if (!code)
			{
				throw new Error("That doesn't look like an invite");
			}
			await openInvite(code);
		}
	});
}

async function openInvite(code)
{
	let info;
	try
	{
		info = await api("GET", `/invites/${encodeURIComponent(code)}`);
	}
	catch (err)
	{
		toast(err.message);
		return;
	}
	if (info.joined)
	{
		selectGuild(info.guild.id);
		return;
	}
	formModal({
		title: `Join ${info.guild.name}?`,
		description: `${info.member_count} ${info.member_count === 1 ? "member" : "members"}`,
		submitLabel: "Join server",
		onSubmit: async () =>
		{
			const guild = await api("POST", `/invites/${encodeURIComponent(code)}`);
			addGuild(guild);
			selectGuild(guild.id);
		}
	});
}

async function openInviteLink(guild)
{
	let code;
	try
	{
		({ code } = await api("POST", `/guilds/${guild.id}/invites`));
	}
	catch (err)
	{
		toast(err.message);
		return;
	}
	const link = `${location.origin}/invite/${code}`;
	openModal(`Invite friends to ${guild.name}`, (box, close) =>
	{
		box.append(el("p", "modal-text", "Send them this link. Anyone with it can join, until the owner resets invites."));
		const row = el("div", "copy-row");
		const input = el("input");
		input.readOnly = true;
		input.value = link;
		const copy = button("Copy", null, async () =>
		{
			try
			{
				await navigator.clipboard.writeText(link);
			}
			catch
			{
				input.select();
				document.execCommand("copy");
			}
			copy.textContent = "Copied!";
		});
		row.append(input, copy);
		const actions = el("div", "modal-actions");
		actions.append(button("Done", "secondary", close));
		box.append(row, actions);
		requestAnimationFrame(() => input.select());
	});
}

function openCreateChannel()
{
	const guild = currentGuild();
	formModal({
		title: "Create channel",
		fields: [{ name: "name", label: "Channel name", placeholder: "new-channel", maxLength: 32 }],
		submitLabel: "Create",
		onSubmit: async ({ name }) =>
		{
			const channel = await api("POST", `/guilds/${guild.id}/channels`, { name });
			handleEvent({ t: "channel_create", d: channel });
			selectChannel(channel.id);
		}
	});
}

function openEditChannel(channel)
{
	formModal({
		title: `Edit #${channel.name}`,
		fields: [{ name: "name", label: "Channel name", value: channel.name, maxLength: 32 }],
		extra: {
			label: "Delete channel",
			onClick: () => formModal({
				title: `Delete #${channel.name}?`,
				description: "All of its messages will be gone for good.",
				submitLabel: "Delete channel",
				danger: true,
				onSubmit: async () =>
				{
					await api("DELETE", `/channels/${channel.id}`);
					handleEvent({ t: "channel_delete", d: { id: channel.id, guild_id: channel.guild_id } });
				}
			})
		},
		onSubmit: async ({ name }) =>
		{
			handleEvent({ t: "channel_update", d: await api("PATCH", `/channels/${channel.id}`, { name }) });
		}
	});
}

function confirmDeleteMessage(m)
{
	formModal({
		title: "Delete message?",
		description: m.content.length > 200 ? `${m.content.slice(0, 200)}…` : m.content,
		submitLabel: "Delete",
		danger: true,
		onSubmit: async () =>
		{
			await api("DELETE", `/messages/${m.id}`);
			handleEvent({ t: "message_delete", d: { id: m.id, channel_id: m.channel_id, guild_id: m.guild_id } });
		}
	});
}

function confirmKick(guild, user)
{
	formModal({
		title: `Kick ${user.display_name}?`,
		description: "They can rejoin with an invite link unless you reset invites.",
		submitLabel: "Kick",
		danger: true,
		onSubmit: () => api("DELETE", `/guilds/${guild.id}/members/${user.id}`)
	});
}

function openSettings()
{
	formModal({
		title: "Your profile",
		fields: [{ name: "display_name", label: "Display name", value: state.me.display_name, maxLength: 32 }],
		extra: { label: "Change password", onClick: openChangePassword },
		onSubmit: async ({ display_name }) =>
		{
			const user = await api("PATCH", "/me", { display_name });
			state.me = user;
			handleEvent({ t: "user_update", d: user });
		}
	});
}

function openChangePassword()
{
	formModal({
		title: "Change password",
		description: "This logs out your other devices.",
		fields: [
			{ name: "current", label: "Current password", type: "password", autocomplete: "current-password" },
			{ name: "password", label: "New password", type: "password", autocomplete: "new-password" }
		],
		onSubmit: async ({ current, password }) =>
		{
			await api("POST", "/me/password", { current, password });
			toast("Password changed");
		}
	});
}

// Server menu

function closeGuildMenu()
{
	show($("guild-menu"), false);
}

function toggleGuildMenu()
{
	const menu = $("guild-menu");
	const guild = currentGuild();
	if (!guild || !menu.classList.contains("hidden"))
	{
		closeGuildMenu();
		return;
	}
	const owner = guild.owner_id === state.me.id;
	const item = (label, onClick, className) => button(label, className ?? "dropdown-item", () =>
	{
		closeGuildMenu();
		onClick();
	});
	const items = [item("Invite people", () => openInviteLink(guild))];
	if (owner)
	{
		items.push(
			item("Create channel", openCreateChannel),
			item("Rename server", () => formModal({
				title: "Rename server",
				fields: [{ name: "name", label: "Server name", value: guild.name, maxLength: 100 }],
				onSubmit: async ({ name }) => handleEvent({ t: "guild_update", d: await api("PATCH", `/guilds/${guild.id}`, { name }) })
			})),
			item("Reset invite links", () => formModal({
				title: "Reset invite links?",
				description: "Every existing invite link for this server stops working.",
				submitLabel: "Reset",
				danger: true,
				onSubmit: async () =>
				{
					await api("DELETE", `/guilds/${guild.id}/invites`);
					toast("Invite links reset");
				}
			})),
			item("Delete server", () => formModal({
				title: `Delete ${guild.name}?`,
				description: "This permanently deletes the server, its channels and every message in it.",
				submitLabel: "Delete server",
				danger: true,
				onSubmit: async () =>
				{
					await api("DELETE", `/guilds/${guild.id}`);
					removeGuild(guild.id);
				}
			}), "dropdown-item danger-text")
		);
	}
	else
	{
		items.push(item("Leave server", () => formModal({
			title: `Leave ${guild.name}?`,
			description: "You'll need a new invite to come back.",
			submitLabel: "Leave",
			danger: true,
			onSubmit: async () =>
			{
				await api("POST", `/guilds/${guild.id}/leave`);
				removeGuild(guild.id);
			}
		}), "dropdown-item danger-text"));
	}
	menu.replaceChildren(...items);
	show(menu, true);
}

// Auth

let authMode = "login";

function setAuthMode(mode)
{
	authMode = mode;
	const register = mode === "register";
	$("auth-title").textContent = register ? "Create an account" : "Welcome back";
	$("auth-submit").textContent = register ? "Register" : "Log in";
	$("auth-toggle").textContent = register ? "Already have an account? Log in" : "Need an account? Register";
	$("auth-form").password.autocomplete = register ? "new-password" : "current-password";
	$("auth-error").textContent = "";
}

function showScreen(name)
{
	show($("loading"), name === "loading");
	show($("auth"), name === "auth");
	show($("app"), name === "app");
}

function logout()
{
	if (state.token)
	{
		fetch("/api/logout", { method: "POST", headers: { authorization: `Bearer ${state.token}` } }).catch(() => {});
	}
	disconnect();
	closeActiveModal?.();
	state.token = null;
	save("nicechat.token", null);
	state.me = null;
	state.guilds.clear();
	state.messages.clear();
	state.hasMore.clear();
	state.members.clear();
	state.unread.clear();
	state.guildId = null;
	state.channelId = null;
	setAuthMode("login");
	showScreen("auth");
}

function setupAuth()
{
	const form = $("auth-form");
	$("auth-toggle").addEventListener("click", () => setAuthMode(authMode === "login" ? "register" : "login"));
	form.addEventListener("submit", async (e) =>
	{
		e.preventDefault();
		$("auth-submit").disabled = true;
		$("auth-error").textContent = "";
		try
		{
			const data = await api("POST", `/${authMode}`, { username: form.username.value, password: form.password.value });
			state.token = data.token;
			save("nicechat.token", data.token);
			form.reset();
			await boot();
		}
		catch (err)
		{
			$("auth-error").textContent = err.message;
		}
		finally
		{
			$("auth-submit").disabled = false;
		}
	});
}

async function boot()
{
	if (!state.token)
	{
		showScreen("auth");
		return;
	}
	showScreen("loading");
	try
	{
		await loadMe();
	}
	catch (err)
	{
		if (state.token)
		{
			$("loading-text").textContent = `Can't reach the server (${err.message}). Retrying…`;
			setTimeout(boot, 3000);
		}
		return;
	}
	showScreen("app");
	renderUserbar();
	connect();
	const remembered = Number(load("nicechat.guild"));
	selectGuild(state.guilds.has(remembered) ? remembered : state.guilds.keys().next().value ?? null);
	if (state.pendingInvite)
	{
		const code = state.pendingInvite;
		state.pendingInvite = null;
		openInvite(code);
	}
}

function init()
{
	const invite = location.pathname.match(/^\/invite\/([A-Za-z0-9_-]+)\/?$/);
	if (invite)
	{
		state.pendingInvite = invite[1];
		history.replaceState(null, "", "/");
	}
	setupAuth();
	setupComposer();
	$("guild-header").addEventListener("click", toggleGuildMenu);
	$("menu-button").addEventListener("click", () => $("app").classList.toggle("drawer-open"));
	document.querySelector(".chat").addEventListener("click", (e) =>
	{
		if (!e.target.closest("#menu-button"))
		{
			$("app").classList.remove("drawer-open");
		}
	});
	document.addEventListener("click", (e) =>
	{
		if (!e.target.closest("#guild-menu, #guild-header"))
		{
			closeGuildMenu();
		}
	});
	$("settings-button").addEventListener("click", openSettings);
	$("logout-button").addEventListener("click", logout);
	$("welcome-create").addEventListener("click", openCreateServer);
	$("welcome-join").addEventListener("click", openJoinServer);
	document.addEventListener("visibilitychange", () =>
	{
		if (!document.hidden)
		{
			document.title = "NiceChat";
		}
	});
	boot();
}

init();
