// Closures, Classes, Inheritance, Getters/Setters, and Static Methods
class Animal {
    constructor(name) {
        this.name = name;
    }
    speak() {
        return `${this.name} makes a sound.`;
    }
    static category() {
        return "Vertebrate";
    }
}

class Dog extends Animal {
    constructor(name, breed) {
        super(name);
        this.breed = breed;
        this._energy = 100;
    }
    get energy() {
        return this._energy;
    }
    set energy(val) {
        this._energy = Math.max(0, val);
    }
    speak() {
        return `${super.speak()} ${this.name} barks!`;
    }
}

function makeCounter(start = 0) {
    let count = start;
    return () => ++count;
}

const dog = new Dog("Rex", "Shepherd");
console.log(dog.speak());
console.log("Category:", Dog.category());
dog.energy -= 25;
console.log("Energy:", dog.energy);

const next = makeCounter(10);
console.log("Counter:", next(), next(), next());
