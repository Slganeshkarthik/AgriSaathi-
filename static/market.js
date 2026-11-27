(() => {
  const catalog = document.getElementById('products');
  const products = JSON.parse(document.getElementById('__products-data').textContent);
  window.__products = Array.isArray(products)
    ? products.filter(product => product && typeof product === 'object' && product.id != null)
    : [];

  const marketType = document.body.classList.contains('market--supplies') ? 'supplies' : 'produce';
  const grid = document.getElementById('grid');
  const catalogTitle = document.getElementById('catalog-title');
  const count = document.getElementById('count');
  const categoryBar = document.getElementById('categoryBar');
  const empty = document.getElementById('market-empty');
  const clearFilters = document.getElementById('clear-filters');
  const priceFormatter = new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
  const categoryLabels = new Map(marketType === 'supplies' ? [
    ['tool', 'Tools'], ['pesticide', 'Pesticides'], ['insecticide', 'Insecticides'],
    ['fertilizer', 'Fertilizers'], ['seed', 'Seeds'], ['plant', 'Plants'],
  ] : [
    ['vegetable', 'Vegetables'], ['fruit', 'Fruits'], ['grain', 'Grains'], ['dairy', 'Dairy'],
    ['pulse', 'Pulses'], ['spice', 'Spices'], ['organic', 'Organic products'], ['other', 'Others'],
  ]);
  let selectedCategory = '';

  function categoryKey(product) {
    return String(product.category ?? '').trim().toLowerCase().replace(/^organic products?$/, 'organic').replace(/s$/, '');
  }

  function categoryLabel(product) {
    return categoryLabels.get(categoryKey(product)) || product.category;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function imageSource(value) {
    if (!value) return '';
    try {
      const url = new URL(value, document.baseURI);
      if (url.protocol === 'https:' || url.protocol === 'http:' || /^data:image\//i.test(url.href)) {
        return url.href;
      }
    } catch {
      return '';
    }
    return '';
  }

  function readCart() {
    const cart = JSON.parse(localStorage.getItem('cart') || '[]');
    if (!Array.isArray(cart)) throw new Error('Invalid cart data');
    return cart;
  }

  const cartNotice = document.getElementById('cart-notice');
  const cartMessage = document.getElementById('cart-message');
  const cartNoticeLink = document.getElementById('cart-notice-link');
  const cartCount = document.querySelector('[data-cart-count]');
  const serviceMenu = document.querySelector('agri-service-sidebar');

  function updateCartCount() {
    let quantity = 0;
    try {
      quantity = readCart().reduce((total, item) => total + (Number(item?.qty) || 1), 0);
    } catch {
      // Browsing still works when storage is unavailable.
    }
    cartCount.textContent = quantity;
    cartCount.setAttribute('aria-label', `${quantity} ${quantity === 1 ? 'item' : 'items'}`);
    serviceMenu.dataset.cartCount = quantity;
  }

  let lastAddButton;

  cartNotice.querySelector('button').addEventListener('click', () => {
    cartNotice.classList.remove('is-visible');
    cartNoticeLink.hidden = true;
    cartMessage.textContent = '';
    if (lastAddButton?.isConnected) lastAddButton.focus();
    else document.querySelector('.market-cart').focus();
  });

  function addToCart(product, button) {
    lastAddButton = button;
    try {
      const cart = readCart();
      const item = cart.find(entry => String(entry?.id) === String(product.id));
      if (item) item.qty = (Number(item.qty) || 1) + 1;
      else cart.push({ ...product, qty: 1 });
      localStorage.setItem('cart', JSON.stringify(cart));
      window.dispatchEvent(new CustomEvent('agri:cart-changed', { detail: cart }));
      cartMessage.textContent = `Added ${product.name} to your cart.`;
      cartNoticeLink.hidden = false;
    } catch {
      cartMessage.textContent = 'Could not update the cart. Please try again.';
      cartNoticeLink.hidden = true;
    }
    cartNotice.classList.add('is-visible');
  }

  function productCard(product, headingTag = 'h3') {
    const detailsUrl = catalog.dataset.productBase.replace('__id__', encodeURIComponent(product.id));
    const card = element('article', 'market-card');
    const picture = element('a', 'market-card-image');
    picture.href = detailsUrl;
    picture.tabIndex = -1;
    picture.setAttribute('aria-label', product.name);
    const fallback = element('span', 'market-image-fallback', '✳');
    fallback.setAttribute('aria-hidden', 'true');
    picture.append(fallback);
    const source = imageSource(product.image);
    if (source) {
      const image = element('img');
      image.alt = '';
      image.loading = 'lazy';
      image.decoding = 'async';
      image.addEventListener('error', () => {
        image.remove();
        fallback.hidden = false;
      }, { once: true });
      fallback.hidden = true;
      image.src = source;
      picture.append(image);
    }

    const body = element('div', 'market-card-body');
    const category = categoryLabel(product);
    if (category) body.append(element('p', 'market-card-category', category));
    const title = element(headingTag, 'market-card-name');
    const details = element('a', '', product.name);
    details.href = detailsUrl;
    title.append(details);
    body.append(title);

    const seller = product.farmer || product.seller || product.seller_name;
    const location = product.location || product.origin;
    const origin = [seller, location].filter(Boolean).join(' · ');
    if (origin) body.append(element('p', 'market-card-origin', origin));
    if (marketType === 'supplies' && catalog.dataset.pincode && catalog.dataset.pincode === String(product.pincode)) {
      body.append(element('span', 'market-card-delivery', '30-minute delivery'));
    }

    const actions = element('div', 'market-card-actions');
    const price = element('div');
    const amount = product.price != null && Number.isFinite(Number(product.price))
      ? priceFormatter.format(Number(product.price))
      : product.price;
    price.append(element('span', 'market-price', amount));
    if (product.unit) price.append(element('span', 'market-unit', ` / ${product.unit}`));
    const add = element('button', 'market-add', 'Add');
    add.type = 'button';
    add.prepend(element('span', '', '+'));
    add.setAttribute('aria-label', `Add ${product.name} to cart`);
    add.addEventListener('click', () => addToCart(product, add));
    actions.append(price, add);
    body.append(actions);
    card.append(picture, body);
    return card;
  }

  function supplyGroups(products) {
    const groups = new Map();
    for (const product of products) {
      const key = categoryKey(product);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(product);
    }

    const sections = [];
    for (const [key, label] of [...catalogCategories, ['', 'Other supplies']]) {
      const items = groups.get(key);
      if (!items) continue;
      const section = element('section', 'market-group');
      const cards = element('div', 'market-grid');
      cards.append(...items.map(product => productCard(product, 'h4')));
      section.append(element('h3', 'market-group-title', label), cards);
      sections.push(section);
    }
    return sections;
  }

  function render(matches, query, submitted) {
    const shown = selectedCategory ? matches.filter(product => categoryKey(product) === selectedCategory) : matches;
    const grouped = marketType === 'supplies' && !selectedCategory;
    grid.className = grouped ? 'market-groups' : 'market-grid';
    grid.replaceChildren(...(grouped ? supplyGroups(shown) : shown.map(product => productCard(product))));
    count.textContent = `${shown.length} ${shown.length === 1 ? 'item' : 'items'}`;
    empty.hidden = shown.length > 0;
    clearFilters.hidden = !query && !selectedCategory;
    if (!shown.length) {
      const emptyCategory = selectedCategory && !availableCategories.has(selectedCategory);
      const title = document.getElementById('empty-title');
      const description = document.getElementById('empty-description');
      if (emptyCategory) {
        title.textContent = `No ${catalogCategories.get(selectedCategory).toLowerCase()} listed yet`;
        description.textContent = 'Browse another category to see available supplies.';
      } else {
        title.textContent = window.__products.length ? 'No products found' : 'No products available';
        description.textContent = window.__products.length
          ? 'Try a different search or clear your filters.'
          : 'Check back when more items are listed.';
      }
    }
    if (submitted) {
      catalogTitle.focus({ preventScroll: true });
      catalog.scrollIntoView({ block: 'start' });
    }
  }

  const search = bindProductSearch(render);

  function selectCategory(category) {
    selectedCategory = category;
    for (const button of categoryBar.querySelectorAll('button')) {
      button.setAttribute('aria-pressed', String(button.dataset.category === category));
    }
  }

  const availableCategories = new Map();
  for (const product of window.__products) {
    const key = categoryKey(product);
    if (key) availableCategories.set(key, categoryLabel(product));
  }
  const catalogCategories = new Map([...categoryLabels, ...availableCategories]);
  if (marketType === 'supplies' || availableCategories.size > 1) {
    const categories = [...catalogCategories].filter(([key]) =>
      marketType === 'supplies' || availableCategories.has(key)
    );
    const allLabel = marketType === 'supplies' ? 'All supplies' : 'All products';
    for (const [key, label] of [['', allLabel], ...categories]) {
      const button = element('button', 'market-filter', label);
      button.type = 'button';
      button.dataset.category = key;
      button.setAttribute('aria-pressed', String(key === selectedCategory));
      button.addEventListener('click', () => {
        selectCategory(key);
        search.render();
      });
      categoryBar.append(button);
    }
    categoryBar.hidden = false;
  }
  clearFilters.addEventListener('click', () => {
    selectCategory('');
    search.clear();
    catalogTitle.focus();
  });
  search.render();

  window.addEventListener('pageshow', updateCartCount);
  window.addEventListener('storage', updateCartCount);
  window.addEventListener('agri:cart-changed', updateCartCount);
  updateCartCount();

  function bindMarketForm(form, onSuccess, fields = {}) {
    const status = form.querySelector('.market-form-status');
    const submit = form.querySelector('[type="submit"]');
    function showStatus(message, isError = false) {
      status.textContent = message;
      status.toggleAttribute('data-error', isError);
    }
    form.addEventListener('reset', () => showStatus(''));
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      const values = Object.fromEntries(new FormData(form));
      submit.disabled = true;
      showStatus('Submitting…');
      try {
        const response = await fetch(form.dataset.endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...values, ...fields }),
        });
        const result = await response.json();
        if (!response.ok || !result.success) {
          showStatus(result.message || 'Could not submit the form. Please try again.', true);
          return;
        }
        form.reset();
        showStatus(onSuccess(result));
      } catch {
        showStatus('Could not submit the form. Please try again.', true);
      } finally {
        submit.disabled = false;
      }
    });
  }

  bindMarketForm(document.getElementById('feedbackForm'), () => 'Thank you for your feedback.', {
    page_source: marketType === 'supplies' ? 'farmers' : 'home',
  });

  const soilDialog = document.getElementById('soil-dialog');
  if (soilDialog) {
    const soilForm = document.getElementById('soilTestForm');
    document.getElementById('soil-test').addEventListener('click', () => {
      const today = new Date();
      const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60_000);
      soilForm.elements.preferred_date.min = localDate.toISOString().slice(0, 10);
      soilDialog.showModal();
    });
    soilDialog.querySelectorAll('[data-close-dialog]').forEach(button => {
      button.addEventListener('click', () => soilDialog.close());
    });
    bindMarketForm(soilForm, result => `Soil test booked. Booking ID ${result.booking_id}.`);
  }
})();
