// Async/Await, Promises, and Event Loop Ordering
function delayValue(val) {
    return new Promise((resolve) => {
        queueMicrotask(() => resolve(val * 2));
    });
}

async function computePipeline() {
    const a = await delayValue(10);
    const b = await delayValue(20);
    const [x, y] = await Promise.all([delayValue(a), delayValue(b)]);
    return x + y;
}

computePipeline().then(total => {
    console.log("Async pipeline total:", total);
});
