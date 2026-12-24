/* One GeoClue client for all pages, only while a page wants the place: the GPS is off otherwise. */
const pages = new Set();
let host, last;
chrome.runtime.onConnect.addListener(p => {
	pages.add(p);
	if (last) p.postMessage(last);
	if (!host) {
		const h = host = chrome.runtime.connectNative("ru.toxblh.webapps");
		h.onMessage.addListener(m => { if (h !== host) return; if (m.coords) last = m; for (const q of pages) q.postMessage(m); });
		h.onDisconnect.addListener(() => { if (h === host) { host = last = null; for (const q of pages) q.postMessage({ error: 2 }); } });
	}
	p.onDisconnect.addListener(() => { pages.delete(p); if (!pages.size && host) { host.disconnect(); host = last = null; } });
});
