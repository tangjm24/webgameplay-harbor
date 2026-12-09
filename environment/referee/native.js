() => {
    const mod = window.gameInstance?.Module;
    // Qdf is the controller's Update method. Its initialization byte distinguishes
    // a live scene from zero-filled memory during Unity startup.
    if (!mod?.calledRun || !mod.HEAPU8?.[1714599]) return null;
    const heap = mod.HEAP32;
    const klass = heap[374083];
    const fields = heap[(klass + 80) >>> 2];
    if (!klass || !fields || (fields & 3) || fields + 8 > heap.byteLength)
        throw Error("Game controller static fields unavailable");
    const phase = heap[fields >>> 2];
    const seconds = mod.HEAPF32[(fields + 4) >>> 2];
    if (phase < 0 || phase > 5 || !Number.isFinite(seconds))
        throw Error("Unexpected controller state");
    const solved = [1, 2].includes(phase) ? mod.dynCall_iii(3133, 0, 0) : null;
    if (solved !== null && solved !== 0 && solved !== 1)
        throw Error("Invalid CubeRubik.TestWin result");
    // FindGameObjectsWithTag on the same six tags inspected by TestWin.
    const faces = {};
    if (phase === 2) {
        for (const [name, slot] of Object.entries({
            forward: 381671, back: 381672, left: 380940, right: 380941, up: 380938, down: 380939
        })) {
            const group = mod.dynCall_iiii(1508, 0, heap[slot], 0);
            if (!group) throw Error("Missing face group: " + name);
            faces[name] = heap[(group + 12) >>> 2];
        }
    }
    return {phase, seconds, solved, faces};
}
