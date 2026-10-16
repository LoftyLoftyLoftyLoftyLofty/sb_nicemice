import { openDb } from "./db.js";
import { loadConfig } from "./config.js";
import { USERNAME, hashPassword, randomPassword } from "./auth.js";

const USAGE = `Usage: npm run admin -- <command> [args]

	list-users
	create-user <username> [password]
	reset-password <username> [password]
	disable <username>
	enable <username>

A password is generated and printed when you leave it out.`;

const [command, username, givenPassword] = process.argv.slice(2);
const db = openDb(loadConfig().dbPath);

function findUser()
{
	const user = username && db.get("SELECT * FROM users WHERE username = ?", username);
	if (!user)
	{
		console.error(`No user named "${username ?? ""}"`);
		process.exit(1);
	}
	return user;
}

function choosePassword()
{
	const pw = givenPassword ?? randomPassword();
	if (pw.length < 8)
	{
		console.error("Password must be at least 8 characters");
		process.exit(1);
	}
	return pw;
}

switch (command)
{
	case "list-users":
	{
		for (const u of db.all("SELECT id, username, display_name, disabled, created_at FROM users ORDER BY id"))
		{
			console.log(`${u.id}\t${u.username}\t${u.display_name}\t${u.disabled ? "DISABLED" : "active"}\t${new Date(u.created_at).toISOString()}`);
		}
		break;
	}
	case "create-user":
	{
		if (!username || !USERNAME.test(username))
		{
			console.error("Usernames are 2-32 characters: letters, numbers, dots, dashes, underscores");
			process.exit(1);
		}
		if (db.get("SELECT 1 FROM users WHERE username = ?", username))
		{
			console.error("That username is taken");
			process.exit(1);
		}
		const pw = choosePassword();
		db.run("INSERT INTO users (username, display_name, password_hash, created_at) VALUES (?, ?, ?, ?)", username, username, await hashPassword(pw), Date.now());
		console.log(`Created ${username} with password: ${pw}`);
		break;
	}
	case "reset-password":
	{
		const user = findUser();
		const pw = choosePassword();
		db.run("UPDATE users SET password_hash = ?, disabled = 0 WHERE id = ?", await hashPassword(pw), user.id);
		db.run("DELETE FROM sessions WHERE user_id = ?", user.id);
		console.log(`Password for ${user.username} is now: ${pw}`);
		break;
	}
	case "disable":
	case "enable":
	{
		const user = findUser();
		db.run("UPDATE users SET disabled = ? WHERE id = ?", command === "disable" ? 1 : 0, user.id);
		if (command === "disable")
		{
			db.run("DELETE FROM sessions WHERE user_id = ?", user.id);
		}
		console.log(`${user.username} ${command}d`);
		break;
	}
	default:
	{
		console.log(USAGE);
		process.exit(command ? 1 : 0);
	}
}

db.close();
