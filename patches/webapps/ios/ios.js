for (const [k, v] of [["platform", "iPhone"], ["standalone", true], ["vendor", "Apple Computer, Inc."]])
	Object.defineProperty(Navigator.prototype, k, { get: () => v, configurable: true });
delete Navigator.prototype.userAgentData;
