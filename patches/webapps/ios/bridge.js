/* Out of the page's reach: the place goes only to a site the person has allowed. */
let port;
const say = m => document.dispatchEvent(new CustomEvent("op6t-geo", { detail: JSON.stringify(m) }));
document.addEventListener("op6t-geo-ask", async e => {
	if (!JSON.parse(e.detail).on) { port?.disconnect(); port = null; return; }
	const p = await navigator.permissions.query({ name: "geolocation" });
	if (p.state !== "granted") return say({ error: 1, message: "User denied Geolocation" });
	p.onchange = () => { if (p.state !== "granted") { port?.disconnect(); port = null; say({ error: 1, message: "User denied Geolocation" }); } };
	if (port) return;
	port = chrome.runtime.connect({ name: "geo" });
	port.onMessage.addListener(say);
	port.onDisconnect.addListener(() => { port = null; say({ error: 2 }); });
});
