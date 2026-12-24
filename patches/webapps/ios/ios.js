for (const [k, v] of [["platform", "iPhone"], ["standalone", true], ["vendor", "Apple Computer, Inc."]])
	Object.defineProperty(Navigator.prototype, k, { get: () => v, configurable: true });
delete Navigator.prototype.userAgentData;

/* Chromium on Linux knows neither GeoClue nor the GPS: its own request waits for ever. It still asks the person, then bridge.js answers. */
if (window.Geolocation) (() => {
	const ask = Geolocation.prototype.getCurrentPosition, on = new Map();
	let last = 0;
	const tell = m => document.dispatchEvent(new CustomEvent("op6t-geo-ask", { detail: JSON.stringify(m) }));
	const stop = id => { const w = on.get(id); if (w) { clearTimeout(w.timer); clearTimeout(w.wait); on.delete(id); if (!on.size) tell({ on: false }); } };
	const fail = (id, code, message) => {
		const w = on.get(id);
		if (!w) return;
		if (w.once || code === 1) stop(id);
		w.bad?.({ code, message, PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 });
	};
	const start = (ok, bad, o, once) => {
		if (typeof ok !== "function") throw new TypeError("The callback provided as parameter 1 is not a function.");
		const id = ++last;
		on.set(id, { ok, bad, once, fine: once && o?.enableHighAccuracy ? performance.now() + 6000 : 0 });
		ask.call(navigator.geolocation, () => {}, e => {
			const w = on.get(id);
			if (!w) return;
			if (e.code === 1) return fail(id, 1, e.message);
			if (o?.timeout < 2 ** 31) w.timer = setTimeout(() => fail(id, 3, "Timeout expired"), o.timeout);
			tell({ on: true });
		}, { timeout: 1, maximumAge: 0 });
		return id;
	};
	document.addEventListener("op6t-geo", e => {
		const m = JSON.parse(e.detail);
		for (const [id, w] of [...on]) {
			if (m.error) { fail(id, m.error, m.message || "Position unavailable"); continue; }
			clearTimeout(w.timer);
			clearTimeout(w.wait);
			const give = () => {
				if (!on.has(id)) return;
				if (w.once) stop(id);
				w.ok({ coords: { ...m.coords, toJSON: () => m.coords }, timestamp: m.timestamp, toJSON: () => m });
			};
			/* Wi-Fi answers at once, satellites a little later: give them six seconds when the page wants it exact */
			const left = w.fine - performance.now();
			if (left > 0 && m.coords.accuracy > 50) w.wait = setTimeout(give, left);
			else give();
		}
	});
	Geolocation.prototype.getCurrentPosition = function (ok, bad, o) { start(ok, bad, o, true); };
	Geolocation.prototype.watchPosition = function (ok, bad, o) { return start(ok, bad, o, false); };
	Geolocation.prototype.clearWatch = function (id) { stop(id); };
})();
