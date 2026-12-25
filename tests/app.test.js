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
let lists;     // Categories the page asked a list for, in order
let page;      // The fake browser: address, visited addresses, sharing and scrolling

let listAnswer; // Which items a new quiz gets

const card = item => [200, { name: item, images: [`${item}.jpg`], image_status: 'success' }];
const settle = () => new Promise(resolve => setTimeout(resolve, 5));

// Open the site at an address, e.g. "?category=rivers"
function open(search = '') {
    requests = [];
    preloaded = [];
    lists = [];
    answer = card;
    const location = { pathname: '/', search, get href() { return `https://site.test/${this.search}`; } };
    const go = url => { location.search = url.replace('/', ''); };
    page = { location, visited: [], navigator: {}, prompts: [], scrolls: 0, listeners: {}, zoom: { scale: 1 } };
    page.goTo = url => { go(url); page.listeners.popstate(); }; // Back or Forward
    const context = vm.createContext({
        console,
        Image: class { set src(url) { preloaded.push(url); } },
        history: {
            replaceState: (state, title, url) => go(url),
            pushState: (state, title, url) => { go(url); page.visited.push(url); },
        },
        navigator: page.navigator,
        setTimeout: () => {},
        window: {
            location,
            innerWidth: 390,
            visualViewport: page.zoom,
            addEventListener: (name, listener) => { page.listeners[name] = listener; },
            prompt: (text, value) => { page.prompts.push(value); },
            scrollTo: () => { page.scrolls++; },
        },
        URLSearchParams,
        fetch: async (url, options) => {
            const { item, category } = JSON.parse(options.body);
            if (url === '/api/generate-list') {
                lists.push(category);
                const items = await listAnswer(category);
                return { status: 200, ok: true, json: async () => ({ items, properties: [] }) };
            }
            requests.push(item);
            const [status, body] = await answer(item);
            return { status, ok: status === 200, json: async () => body };
        },
    });
    vm.runInContext(source, context);
    quiz = context.popquiz();
    quiz.init();
}

beforeEach(() => {
    listAnswer = () => ['A', 'B', 'C'];
    open();
    quiz.items = ['A', 'B', 'C'];
    quiz.screen = 'study';
});

async function start(category) {
    quiz.category = category;
    await quiz.generateList();
    await settle();
}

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

test('previous goes back one card, and from the first to the last', async () => {
    await quiz.loadItem(1);
    await quiz.loadPreviousItem();
    assert.strictEqual(quiz.currentItem.name, 'A');

    await quiz.loadPreviousItem();
    assert.strictEqual(quiz.currentItem.name, 'C');
});

test('another card is shown from its top', async () => {
    await quiz.loadItem(0);
    const before = page.scrolls;
    await quiz.loadNextItem();

    assert.strictEqual(page.scrolls, before + 1);
});

const key = (name, extra = {}) => ({ key: name, ...extra });

test('arrow keys change the card', async () => {
    await quiz.loadItem(0);
    await quiz.handleKey(key('ArrowRight'));
    assert.strictEqual(quiz.currentItem.name, 'B');

    await quiz.handleKey(key('ArrowLeft'));
    assert.strictEqual(quiz.currentItem.name, 'A');
});

test('arrow keys are left alone when they mean something else', async () => {
    await quiz.loadItem(0);

    await quiz.handleKey(key('ArrowRight', { altKey: true })); // The browser's Forward
    await quiz.handleKey(key('Enter'));
    quiz.showListModal = true;
    await quiz.handleKey(key('ArrowRight'));
    quiz.showListModal = false;
    quiz.screen = 'input'; // Moving the cursor or the slider
    await quiz.handleKey(key('ArrowRight'));

    assert.strictEqual(quiz.currentItem.name, 'A');
});

async function swipe(from, to, fingers = 1) {
    const point = ([clientX, clientY]) => ({ clientX, clientY });
    quiz.startSwipe({ touches: Array(fingers).fill(point(from)) });
    await quiz.endSwipe({ changedTouches: [point(to)] });
}

test('swiping sideways changes the card', async () => {
    await quiz.loadItem(0);
    await swipe([300, 400], [180, 410]);
    assert.strictEqual(quiz.currentItem.name, 'B');

    await swipe([100, 400], [220, 390]);
    assert.strictEqual(quiz.currentItem.name, 'A');
});

test('scrolling, tapping and zooming do not change the card', async () => {
    await quiz.loadItem(0);
    await swipe([300, 600], [200, 300]);
    await swipe([300, 400], [280, 400]);
    await swipe([300, 400], [100, 400], 2);

    assert.strictEqual(quiz.currentItem.name, 'A');
});

test('back returns to the start screen and forward to the same card', async () => {
    open();
    await start('rivers');
    await quiz.loadNextItem();
    assert.deepStrictEqual(page.visited, ['/?category=rivers&count=20']);

    page.goTo('/');
    assert.strictEqual(quiz.screen, 'input');

    page.goTo('/?category=rivers&count=20');
    assert.strictEqual(quiz.screen, 'study');
    assert.strictEqual(quiz.currentItem.name, 'B');
    assert.deepStrictEqual(lists, ['rivers']);
});

test('back after choosing a new topic opens the earlier quiz again', async () => {
    open();
    await start('rivers');
    quiz.startNewQuiz();
    assert.strictEqual(page.location.search, '');

    page.goTo('/?category=rivers&count=20');
    await settle();

    assert.strictEqual(quiz.screen, 'study');
    assert.strictEqual(quiz.categoryDisplay, 'rivers');
    assert.strictEqual(page.visited.length, 2); // The quiz and the start screen, once each
});

test('a shared link opens its quiz without adding a page to go back through', async () => {
    open('?category=big%20rivers&count=7&lang=nl');
    await settle();

    assert.deepStrictEqual(lists, ['big rivers']);
    assert.strictEqual(quiz.screen, 'study');
    assert.strictEqual(quiz.count, 7);
    assert.strictEqual(quiz.language, 'nl');
    assert.deepStrictEqual(page.visited, []);
});

test('a quiz that arrives after going back does not open', async () => {
    let finishSlowAnswer;
    listAnswer = () => new Promise(resolve => { finishSlowAnswer = () => resolve(['A']); });
    open('?category=rivers');
    page.goTo('/');
    finishSlowAnswer();
    await settle();

    assert.strictEqual(quiz.screen, 'input');
    assert.strictEqual(quiz.loading, false);
    assert.strictEqual(page.location.search, '');
});

test('share uses the share menu of the device', async () => {
    const shared = [];
    open('?category=rivers&count=20');
    await settle();
    page.navigator.share = async data => { shared.push(data.url); };
    await quiz.share();

    assert.deepStrictEqual(shared, ['https://site.test/?category=rivers&count=20']);
});

test('closing the share menu is not an error', async () => {
    page.navigator.share = async () => { throw Object.assign(new Error(), { name: 'AbortError' }); };
    await quiz.share();

    assert.deepStrictEqual(page.prompts, []);
    assert.strictEqual(quiz.linkCopied, false);
});

test('share copies the link when there is no share menu', async () => {
    const copied = [];
    page.navigator.clipboard = { writeText: async text => { copied.push(text); } };
    await quiz.share();

    assert.deepStrictEqual(copied, ['https://site.test/']);
    assert.strictEqual(quiz.linkCopied, true);
});

test('share shows the link when it cannot be copied', async () => {
    await quiz.share();

    assert.deepStrictEqual(page.prompts, ['https://site.test/']);
});

test('only a few suggestions are shown until asked for more', () => {
    quiz.suggestions = Array.from({ length: 20 }, (_, i) => `topic ${i}`);
    assert.strictEqual(quiz.visibleSuggestions().length, 6);

    quiz.showAllSuggestions = true;
    assert.strictEqual(quiz.visibleSuggestions().length, 20);
});

test('forward restores the language of the quiz', async () => {
    open('?category=rivers&count=20&lang=nl');
    await settle();
    page.goTo('/');
    quiz.language = 'fr';
    page.goTo('/?category=rivers&count=20&lang=nl');

    assert.strictEqual(quiz.language, 'nl');
    assert.deepStrictEqual(lists, ['rivers']);
});

test('swiping from the edge is left to the phone, which uses it for Back', async () => {
    await quiz.loadItem(0);
    await swipe([22, 400], [200, 400]);
    assert.strictEqual(quiz.currentItem.name, 'A');

    await swipe([370, 400], [200, 400]);
    assert.strictEqual(quiz.currentItem.name, 'A');
});

test('moving around a zoomed page does not change the card', async () => {
    await quiz.loadItem(0);
    page.zoom.scale = 2;
    await swipe([300, 400], [100, 400]);

    assert.strictEqual(quiz.currentItem.name, 'A');
});
