export function loadConfig(env = process.env)
{
	return {
		port: Number(env.PORT ?? 8080),
		host: env.HOST ?? "0.0.0.0",
		dbPath: env.NICECHAT_DB ?? "data/nicechat.db",
		registration: env.NICECHAT_REGISTRATION ?? "open",
		trustProxy: env.NICECHAT_TRUST_PROXY === "1"
	};
}
