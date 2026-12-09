(() => {
  let reader;
  // Register through the engine's startup hook before the project's main script runs.
  Object.defineProperty(self, "runOnStartup", {
    configurable: true,
    set(register) {
      Object.defineProperty(self, "runOnStartup", {value: register, writable: true, configurable: true});
      register(runtime => { reader = runtime; });
    }
  });
  Object.defineProperty(self, "__readConstruct3Round", {value(name) {
    if (!reader) return null;
    const score = reader.globalVars[name];
    let scene;
    try { scene = reader.layout?.name; } catch { return null; }
    return typeof scene === "string" && !/^(load(?:ing|er)?|boot)$/i.test(scene) && Number.isSafeInteger(score) && score >= 0
      ? {engine: "construct3", scene, score} : null;
  }});
})();

