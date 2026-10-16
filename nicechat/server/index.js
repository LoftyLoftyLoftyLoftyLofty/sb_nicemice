import { createApp } from "./app.js";
import { loadConfig } from "./config.js";

const config = loadConfig();
const app = createApp(config);
const port = await app.listen(config.port, config.host);
console.log(`NiceChat listening on http://${config.host}:${port} (registration ${config.registration}, db ${config.dbPath})`);

for (const signal of ["SIGINT", "SIGTERM"])
{
	process.on(signal, async () =>
	{
		await app.close();
		process.exit(0);
	});
}
