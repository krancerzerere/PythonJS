// Generators, yield*, and custom iterables
function* range(start, end) {
    for (let i = start; i <= end; i++) {
        yield i;
    }
}

function* combined() {
    yield* range(1, 3);
    yield 99;
}

console.log("Spread generator:", [...combined()]);

const fib = {
    [Symbol.iterator]() {
        let a = 0, b = 1;
        return {
            next() {
                if (a > 20) return { done: true, value: undefined };
                const val = a;
                [a, b] = [b, a + b];
                return { done: false, value: val };
            }
        };
    }
};

console.log("Fibonacci <= 20:", [...fib]);
