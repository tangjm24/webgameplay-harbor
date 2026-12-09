const { getQuickJS } = require("quickjs-emscripten");
const readline = require("node:readline");

async function main() {
    const engine = await getQuickJS();
    const vm = engine.newContext();
    vm.runtime.setMemoryLimit(32 * 1024 * 1024);
    vm.runtime.setMaxStackSize(1024 * 1024);
    const lines = readline.createInterface({input: process.stdin});
    for await (const line of lines) {
        const deadline = Date.now() + 5000;
        vm.runtime.setInterruptHandler(() => Date.now() >= deadline);
        const result = vm.evalCode(JSON.parse(line), "trial.js");
        const handle = result.error || result.value;
        try {
            // Only primitive strings cross the VM boundary. Objects stay in the VM.
            const output = vm.getString(handle).slice(0, 12000);
            process.stdout.write(JSON.stringify({ok: !result.error, output}) + "\n");
        } finally {
            handle.dispose();
        }
    }
    vm.dispose();
}
main().catch(error => { console.error(error); process.exitCode = 1; });
