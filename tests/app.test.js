// Unit tests for static/app.js. Run with: node --test tests/app.test.js
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { beforeEach, test } = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8');

let quiz;      // The page's component
let requests;  // Items the page asked the server for, in order
let answer;    // How the fake server answers: item => [status, body]
let preloaded; // Images loaded in advance

const card = item => [200, { name: item, images: [`${item}.jpg`], image_status: 'success' }];
const settle = () => new Promise(resolve => setTimeout(resolve, 5));

beforeEach(() => {
    requests = [];
    preloaded = [];
    answer = card;
    const context = vm.createContext({
        console,
        Image: class { set src(url) { preloaded.push(url); } },
        history: { replaceState() {} },
        window: { location: { pathname: '/' } },
        URLSearchParams,
        fetch: async (url, options) => {
            const { item } = JSON.parse(options.body);
            requests.push(item);
            const [status, body] = await answer(item);
            return { status, ok: status === 200, json: async () => body };
        },
    });
    vm.runInContext(source, context);
    quiz = context.popquiz();
    quiz.items = ['A', 'B', 'C'];
});

test('loads the next card and its first image in advance', async () => {
    await quiz.loadItem(0);
    await settle();

    assert.strictEqual(quiz.currentItem.name, 'A');
    assert.deepStrictEqual(requests, ['A', 'B']);
    assert.deepStrictEqual(preloaded, ['B.jpg']);
});

test('shows a card that was loaded in advance without asking again', async () => {
    await quiz.loadItem(0);
    await quiz.loadNextItem();
    await quiz.loadItem(0);
    await settle();

    assert.strictEqual(quiz.currentItem.name, 'A');
    assert.deepStrictEqual(requests, ['A', 'B', 'C']);
});

test('a failed advance load stays silent and is retried when needed', async () => {
    answer = item => item === 'B' ? [429, { message: 'Too fast' }] : card(item);
    await quiz.loadItem(0);
    await settle();
    assert.strictEqual(quiz.error, null);

    answer = card;
    await quiz.loadNextItem();

    assert.strictEqual(quiz.currentItem.name, 'B');
    assert.strictEqual(quiz.error, null);
});

test('a card without images because of a failure is loaded again next time', async () => {
    answer = item => [200, { name: item, images: [], image_status: 'error' }];
    await quiz.loadItem(0);
    await settle();
    await quiz.loadItem(0);

    assert.strictEqual(requests.filter(item => item === 'A').length, 2);
});

test('rate limiting shows a message and keeps the current card', async () => {
    await quiz.loadItem(0);
    await settle();
    answer = () => [429, { message: 'Too fast' }];
    await quiz.loadItem(2);

    assert.strictEqual(quiz.error, 'Too fast');
    assert.strictEqual(quiz.currentItem.name, 'A');
    assert.strictEqual(quiz.loadingItem, false);
});

test('other failures are shown on the card', async () => {
    answer = () => [500, { error: 'Try later' }];
    await quiz.loadItem(0);

    assert.strictEqual(quiz.currentItem.name, 'A');
    assert.match(quiz.currentItem.description, /Try later/);
});

test('a slow answer does not replace the card chosen after it', async () => {
    let finishSlowAnswer;
    const slow = new Promise(resolve => { finishSlowAnswer = resolve; });
    answer = item => item === 'A' ? slow.then(() => card('A')) : card(item);

    const first = quiz.loadItem(0);
    await quiz.loadItem(2);
    finishSlowAnswer();
    await first;

    assert.strictEqual(quiz.currentItem.name, 'C');
    assert.strictEqual(quiz.loadingItem, false);
});

test('a new quiz does not show cards from the previous one', async () => {
    let finishSlowAnswer;
    const slow = new Promise(resolve => { finishSlowAnswer = resolve; });
    answer = () => slow.then(() => card('A'));

    const first = quiz.loadItem(0);
    quiz.startNewQuiz();
    finishSlowAnswer();
    await first;

    assert.strictEqual(quiz.currentItem, null);
    assert.strictEqual(quiz.loadingItem, false);
});
