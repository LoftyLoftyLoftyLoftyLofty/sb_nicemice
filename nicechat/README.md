# NiceChat

A self-hosted Discord-style chat server and web client. You run the server, so you own every account on it and nobody can lock you out.

## Features

- Accounts with only a username and password: no email, phone number or ID checks
- Servers, text channels and invite links
- Live messaging over WebSockets, with typing indicators and online/offline status
- Edit and delete messages, and scroll back through history
- Formatting: **bold**, *italic*, ~~strike~~, `code`, code blocks, ||spoilers|| and links
- Server owners can rename or delete the server, manage channels, kick members and reset invite links
- An admin command line tool for resetting passwords and creating or disabling accounts

## Running it

Requires Node 22.13 or newer.

```sh
npm install
npm start
```

Then open http://localhost:8080. Everything is stored in a single SQLite file at `data/nicechat.db`; back it up by copying that file.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | `8080` | Port to listen on |
| `HOST` | `0.0.0.0` | Interface to bind |
| `NICECHAT_DB` | `data/nicechat.db` | Database file |
| `NICECHAT_REGISTRATION` | `open` | Set to `closed` so only the admin tool can create accounts |
| `NICECHAT_TRUST_PROXY` | unset | Set to `1` behind a reverse proxy so rate limits use `X-Forwarded-For` |

## Admin

Run these on the machine that hosts the server:

```sh
npm run admin -- list-users
npm run admin -- create-user <username> [password]
npm run admin -- reset-password <username> [password]
npm run admin -- disable <username>
npm run admin -- enable <username>
```

If you leave out the password, one is generated and printed. Resetting a password also re-enables the account and logs out all of its sessions.

## Putting it on the internet

Put it behind a reverse proxy that handles HTTPS. With Caddy:

```
chat.example.com {
	reverse_proxy localhost:8080
}
```

Then start it with `NICECHAT_TRUST_PROXY=1`. WebSockets are served at `/gateway` and pass through Caddy without extra config.

## Tests

```sh
npm test
```
