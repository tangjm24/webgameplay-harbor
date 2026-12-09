() => {
  const runtime = window.cr_getC2Runtime?.();
  function result(engine,scene,score) {
    return scene && !/load|boot/i.test(scene) && Number.isSafeInteger(score) && score>=0
      ? {engine,scene,score} : null;
  }
  if (runtime?.running_layout) {
    const variable=runtime.getEventVariableByName("score",null);
    return result("construct2",runtime.running_layout.name,variable?.getValue());
  }
  const games = window.Phaser?.GAMES;
  if (Array.isArray(games) && games.length===1) {
    const active=games[0]?.scene?.getScenes(true);
    if (active?.length===1) return result("phaser",active[0].sys.settings.key,active[0].registry.get("score"));
  }
  return null;
}
