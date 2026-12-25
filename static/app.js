// Google Analytics 4 event tracking helper
function trackEvent(eventName, params = {}) {
    if (typeof gtag === 'function') {
        gtag('event', eventName, params);
    }
}

const SUGGESTIONS_SHOWN = 6;
const MIN_SWIPE = 60; // Pixels
const SCREEN_EDGE = 30; // Phones use swipes from the edge for Back and Forward

function popquiz() {
    return {
        // State
        screen: 'input',
        category: '',
        count: 20,
        language: 'en',
        loading: false,
        loadingItem: false,
        loadingSuggestions: false,
        error: null,

        // Data
        items: [],
        properties: [],
        categoryDisplay: '',
        currentItem: null,
        currentItemIndex: 0,
        cards: {}, // Requests for item details by index, so each card is loaded once
        suggestions: [],
        quizQuery: '', // Address of the loaded quiz
        listRequests: 0,

        // UI
        showListModal: false,
        showAboutModal: false,
        showSubcategoriesModal: false,
        showAllSuggestions: false,
        selectedImageIndex: 0,
        linkCopied: false,
        swipeStart: null,

        // Broad categories
        selectedBroadCategory: '',
        subcategories: [],
        loadingSubcategories: false,

        init() {
            window.addEventListener('popstate', () => this.openAddress());
            this.openAddress();
        },

        // Show what belongs to the address: a shared link, or after Back and Forward
        openAddress() {
            this.showListModal = this.showAboutModal = this.showSubcategoriesModal = false;
            const params = new URLSearchParams(window.location.search);
            const category = params.get('category');

            if (!category) {
                this.listRequests++; // Ignore a quiz that is still being generated
                this.loading = false;
                this.screen = 'input';
                return;
            }

            this.category = category;
            this.count = Math.min(Math.max(parseInt(params.get('count')) || 20, 5), 50);
            this.language = params.get('lang') || 'en';
            if (window.location.search === this.quizQuery) {
                this.screen = 'study';
            } else {
                this.generateList();
            }
        },

        // Put the current quiz in the address, so it can be shared and Back works
        updateAddress() {
            const params = new URLSearchParams({ category: this.category, count: this.count });
            if (this.language !== 'en') params.set('lang', this.language);
            this.quizQuery = `?${params}`;

            const isOpenedFromAddress = new URLSearchParams(window.location.search).has('category');
            const change = isOpenedFromAddress ? 'replaceState' : 'pushState';
            history[change]({}, '', window.location.pathname + this.quizQuery);
        },

        // Methods
        async loadSuggestions() {
            if (this.suggestions.length > 0) return; // Already loaded

            this.loadingSuggestions = true;
            try {
                const response = await fetch('/api/suggestions');
                const data = await response.json();
                if (response.status === 429) {
                    console.warn('Rate limited on suggestions');
                    return;
                }
                this.suggestions = data.suggestions || [];
            } catch (err) {
                console.error('Failed to load suggestions:', err);
            } finally {
                this.loadingSuggestions = false;
            }
        },

        visibleSuggestions() {
            return this.showAllSuggestions
                ? this.suggestions
                : this.suggestions.slice(0, SUGGESTIONS_SHOWN);
        },

        async openSubcategoriesModal(broadCategory) {
            trackEvent('open_category_modal', { broad_category: broadCategory });
            this.selectedBroadCategory = broadCategory;
            this.subcategories = [];
            this.showSubcategoriesModal = true;
            this.loadingSubcategories = true;

            try {
                const response = await fetch('/api/subcategories', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ category: broadCategory })
                });

                const data = await response.json();

                if (response.status === 429) {
                    this.subcategories = [];
                    return;
                }

                this.subcategories = data.suggestions || [];
            } catch (err) {
                console.error('Failed to load subcategories:', err);
            } finally {
                this.loadingSubcategories = false;
            }
        },

        selectSubcategory(subcategory) {
            trackEvent('select_subcategory', {
                broad_category: this.selectedBroadCategory,
                subcategory: subcategory
            });
            this.category = subcategory;
            this.showSubcategoriesModal = false;
            this.generateList();
        },

        async generateList() {
            const request = ++this.listRequests;
            this.loading = true;
            this.error = null;
            window.scrollTo(0, 0); // Progress and errors are shown near the top

            try {
                const response = await fetch('/api/generate-list', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        category: this.category,
                        count: parseInt(this.count),
                        language: this.language
                    })
                });

                const data = await response.json();
                if (request !== this.listRequests) return;

                if (response.status === 429) {
                    throw new Error(data.message || "You're going too fast! Please wait a moment before trying again.");
                }

                if (!response.ok) {
                    throw new Error(data.error || 'Failed to generate list');
                }

                this.items = data.items || [];
                this.properties = data.properties || [];
                this.cards = {};
                this.categoryDisplay = this.category;
                this.screen = 'study';

                // Track quiz generation
                trackEvent('generate_quiz', {
                    category: this.category,
                    language: this.language,
                    item_count: this.items.length
                });

                this.updateAddress();

                // Start at item #1
                await this.loadItem(0);

            } catch (err) {
                if (request === this.listRequests) this.error = err.message;
            } finally {
                if (request === this.listRequests) this.loading = false;
            }
        },

        fetchCard(index) {
            const cards = this.cards;
            cards[index] ??= this.requestCard(index).then(card => {
                // Images failed temporarily, so try again next time
                if (card.image_status === 'error') delete cards[index];
                return card;
            }, err => {
                delete cards[index];
                throw err;
            });
            return cards[index];
        },

        async requestCard(index) {
            const response = await fetch('/api/get-item-details', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    item: this.items[index],
                    category: this.categoryDisplay,
                    properties: this.properties,
                    language: this.language
                })
            });
            const data = await response.json();
            if (response.ok) return data;

            const err = new Error(data.message || data.error || 'Failed to load item details');
            err.isRateLimit = response.status === 429;
            throw err;
        },

        // Load the next card and its first image while the visitor reads this one
        async preloadNextCard() {
            try {
                const card = await this.fetchCard((this.currentItemIndex + 1) % this.items.length);
                if (card.images?.length) new Image().src = card.images[0];
            } catch (err) {
                // Not needed yet; it is loaded again when the visitor gets there
            }
        },

        async loadItem(index) {
            if (index < 0 || index >= this.items.length) return;

            const cards = this.cards;
            // The visitor may choose another card or quiz while this one loads
            const isCurrent = () => this.cards === cards && this.currentItemIndex === index;

            this.loadingItem = true;
            this.currentItemIndex = index;
            this.selectedImageIndex = 0;
            window.scrollTo(0, 0);

            try {
                const card = await this.fetchCard(index);
                if (!isCurrent()) return;
                this.currentItem = card;
                this.error = null;
                this.preloadNextCard();
            } catch (err) {
                if (!isCurrent()) return;
                if (err.isRateLimit) {
                    this.error = err.message;
                } else {
                    this.currentItem = {
                        name: this.items[index],
                        description: 'Unable to load details: ' + err.message,
                        properties: {},
                        images: []
                    };
                }
            } finally {
                if (isCurrent()) this.loadingItem = false;
            }
        },

        async loadNextItem() {
            // Go to next item, loop back to start if at end
            const nextIndex = (this.currentItemIndex + 1) % this.items.length;
            trackEvent('navigate_item', { method: 'next', item_index: nextIndex });
            await this.loadItem(nextIndex);
        },

        async loadPreviousItem() {
            const previousIndex = (this.currentItemIndex + this.items.length - 1) % this.items.length;
            trackEvent('navigate_item', { method: 'previous', item_index: previousIndex });
            await this.loadItem(previousIndex);
        },

        async handleKey(event) {
            const isShortcut = event.altKey || event.ctrlKey || event.metaKey || event.shiftKey;
            const isBusy = this.screen !== 'study' || this.showListModal || this.loadingItem;
            if (isShortcut || isBusy) return;

            if (event.key === 'ArrowRight') await this.loadNextItem();
            if (event.key === 'ArrowLeft') await this.loadPreviousItem();
        },

        startSwipe({ touches }) {
            const { clientX: x, clientY: y } = touches[0];
            const isFromEdge = x < SCREEN_EDGE || x > window.innerWidth - SCREEN_EDGE;
            const isZooming = touches.length > 1 || window.visualViewport?.scale > 1;
            this.swipeStart = isFromEdge || isZooming ? null : { x, y };
        },

        async endSwipe({ changedTouches }) {
            if (!this.swipeStart || this.loadingItem) return;
            const x = changedTouches[0].clientX - this.swipeStart.x;
            const y = changedTouches[0].clientY - this.swipeStart.y;
            this.swipeStart = null;

            const isSideways = Math.abs(x) > MIN_SWIPE && Math.abs(x) > 2 * Math.abs(y);
            if (isSideways) await (x < 0 ? this.loadNextItem() : this.loadPreviousItem());
        },

        async share() {
            const url = window.location.href;
            trackEvent('share', { category: this.categoryDisplay });
            try {
                if (navigator.share) {
                    await navigator.share({ title: `Top of the Pops: ${this.categoryDisplay}`, url });
                } else {
                    await navigator.clipboard.writeText(url);
                    this.linkCopied = true;
                    setTimeout(() => { this.linkCopied = false; }, 2000);
                }
            } catch (err) {
                // AbortError means the visitor closed the share menu
                if (err.name !== 'AbortError') window.prompt('Copy this link:', url);
            }
        },

        async loadRandomItem() {
            if (this.items.length <= 1) {
                return;
            }
            // Pick a random index different from the current one
            let randomIndex;
            do {
                randomIndex = Math.floor(Math.random() * this.items.length);
            } while (randomIndex === this.currentItemIndex);
            trackEvent('navigate_item', { method: 'random', item_index: randomIndex });
            await this.loadItem(randomIndex);
        },

        async selectItem(index) {
            this.showListModal = false;
            trackEvent('navigate_item', { method: 'select_from_list', item_index: index });
            await this.loadItem(index);
        },

        startNewQuiz() {
            trackEvent('start_new_quiz');
            this.screen = 'input';
            this.items = [];
            this.properties = [];
            this.cards = {};
            this.loadingItem = false;
            this.currentItem = null;
            this.currentItemIndex = 0;
            this.category = '';
            this.error = null;
            this.quizQuery = '';
            history.pushState({}, '', window.location.pathname);
        }
    };
}
