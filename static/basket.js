(() => {
  const items = document.getElementById('cartItems');
  const lineTemplate = document.getElementById('cartLine');
  const empty = document.getElementById('cartEmpty');
  const summary = document.getElementById('cartSummary');
  const notice = document.getElementById('cartNotice');
  const undo = document.getElementById('undoRemove');
  const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
  let removed;

  function readCart() {
    try {
      const cart = JSON.parse(localStorage.getItem('cart') ?? '[]');
      if (Array.isArray(cart)) return cart.filter(item => item?.id != null);
    } catch {
      // An unavailable cart is shown in its empty state.
    }
    return [];
  }

  function quantity(value) {
    const number = Number(value);
    return Number.isFinite(number) ? Math.max(1, Math.floor(number)) : 1;
  }

  function commit(cart, message) {
    try {
      localStorage.setItem('cart', JSON.stringify(cart));
    } catch {
      notice.textContent = 'Could not save the cart. Please try again.';
      return false;
    }
    window.dispatchEvent(new CustomEvent('agri:cart-changed', { detail: cart }));
    notice.textContent = message;
    return true;
  }

  function renderLine(item) {
    const row = lineTemplate.content.firstElementChild.cloneNode(true);
    row.dataset.id = item.id;
    const title = item.name || 'Product';
    const qty = quantity(item.qty);
    const price = Number(item.price) || 0;
    const imageBox = row.querySelector('.basket-image');
    if (item.image) {
      const picture = document.createElement('img');
      picture.alt = '';
      picture.loading = 'lazy';
      picture.addEventListener('error', () => { imageBox.textContent = '✳'; }, { once: true });
      picture.src = item.image;
      imageBox.replaceChildren(picture);
    }
    row.querySelector('h2').textContent = title;
    row.querySelector('p').textContent = [money.format(price), item.unit, item.farmer].filter(Boolean).join(' · ');
    row.querySelector('strong').textContent = money.format(price * qty);
    const input = row.querySelector('input');
    input.value = qty;
    input.setAttribute('aria-label', `Quantity for ${title}`);
    const minus = row.querySelector('[data-delta="-1"]');
    minus.disabled = qty === 1;
    minus.setAttribute('aria-label', `Decrease quantity for ${title}`);
    row.querySelector('[data-delta="1"]').setAttribute('aria-label', `Increase quantity for ${title}`);
    row.querySelector('[data-remove]').setAttribute('aria-label', `Remove ${title}`);
    return row;
  }

  function renderCart() {
    const cart = readCart();
    items.replaceChildren(...cart.map(renderLine));
    empty.hidden = cart.length > 0;
    summary.hidden = cart.length === 0;
    const units = cart.reduce((sum, item) => sum + quantity(item.qty), 0);
    const total = cart.reduce((sum, item) => sum + (Number(item.price) || 0) * quantity(item.qty), 0);
    document.getElementById('cartQuantity').textContent = `${units} ${units === 1 ? 'item' : 'items'}`;
    document.getElementById('cartTotal').textContent = money.format(total);
  }

  function focusLine(id, selector) {
    const row = [...items.children].find(line => line.dataset.id === id);
    const control = row?.querySelector(selector);
    (control && !control.disabled ? control : row?.querySelector('input'))?.focus();
  }

  items.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    const id = button.closest('[data-id]').dataset.id;
    const cart = readCart();
    const index = cart.findIndex(item => String(item.id) === id);
    if (index < 0) return;
    const item = cart[index];
    if (button.hasAttribute('data-remove')) {
      const [product] = cart.splice(index, 1);
      if (commit(cart, `${product.name || 'Item'} removed from your cart.`)) {
        removed = { product, index };
        undo.hidden = false;
        undo.focus();
      }
      return;
    }
    item.qty = quantity(quantity(item.qty) + Number(button.dataset.delta));
    if (commit(cart, 'Cart quantity updated.')) {
      focusLine(id, `[data-delta="${button.dataset.delta}"]`);
    }
  });

  items.addEventListener('change', event => {
    if (event.target.tagName !== 'INPUT') return;
    const id = event.target.closest('[data-id]').dataset.id;
    const cart = readCart();
    const item = cart.find(entry => String(entry.id) === id);
    if (item) {
      item.qty = quantity(event.target.value);
      const hadFocus = document.activeElement === event.target;
      if (commit(cart, 'Cart quantity updated.') && hadFocus) focusLine(id, 'input');
    }
  });

  undo.addEventListener('click', () => {
    if (!removed) return;
    const { product, index } = removed;
    const cart = readCart();
    const current = cart.find(item => String(item.id) === String(product.id));
    if (current) current.qty = quantity(current.qty) + quantity(product.qty);
    else cart.splice(index, 0, product);
    if (commit(cart, `${product.name || 'Item'} restored to your cart.`)) {
      removed = undefined;
      undo.hidden = true;
      focusLine(String(product.id), '[data-remove]');
    }
  });

  renderCart();
  window.addEventListener('agri:cart-changed', renderCart);
  window.addEventListener('pageshow', renderCart);
  window.addEventListener('storage', event => {
    if (!event.key || event.key === 'cart') renderCart();
  });
})();
