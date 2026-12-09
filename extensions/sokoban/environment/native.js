() => {
    const main = window.Main;
    if (!main || !main.level || !main.level.grid) return null;
    const {levelId, level} = main;
    return {levelId, targets: level.winCondition, occupied: level.winProgression};
}
