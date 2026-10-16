const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" };
const URL_RE = /(https?:\/\/[^\s<>"']*[^\s<>"'.,:;!?)\]])/g;

export function escapeHtml(text)
{
	return text.replace(/[&<>"']/g, (c) => ESCAPES[c]);
}

function emphasis(html)
{
	return html
		.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
		.replace(/\*(.+?)\*/g, "<em>$1</em>")
		.replace(/~~(.+?)~~/g, "<del>$1</del>")
		.replace(/\|\|(.+?)\|\|/g, "<span class=\"spoiler\">$1</span>")
		.replace(/\n/g, "<br>");
}

function inline(text)
{
	return text.split(/(`[^`\n]+`)/g).map((part, i) =>
	{
		if (i % 2 === 1)
		{
			return `<code>${escapeHtml(part.slice(1, -1))}</code>`;
		}
		return part.split(URL_RE).map((piece, j) =>
		{
			if (j % 2 === 1)
			{
				const url = escapeHtml(piece);
				return `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`;
			}
			return emphasis(escapeHtml(piece));
		}).join("");
	}).join("");
}

// Escapes everything first, then only ever inserts our own tags.
export function renderMarkdown(text)
{
	return text.split(/```(?:[\w+-]*\n)?([\s\S]*?)```/g).map((part, i) =>
	{
		if (i % 2 === 1)
		{
			return `<pre><code>${escapeHtml(part.replace(/\n$/, ""))}</code></pre>`;
		}
		return inline(part.replace(/^\n/, "").replace(/\n$/, ""));
	}).join("");
}
