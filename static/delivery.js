(() => {
  const form = document.getElementById('delivery-check');
  const grid = document.getElementById('delivery-products');
  const empty = document.getElementById('delivery-empty');
  const status = document.getElementById('delivery-status');
  const cartStatus = document.getElementById('delivery-cart-status');
  const template = document.getElementById('delivery-product');
  const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
  let request;

  function addToCart(product) {
    try {
      const cart = JSON.parse(localStorage.getItem('cart') || '[]');
      const item = cart.find(entry => String(entry?.id) === String(product.id));
      if (item) item.qty = (Number(item.qty) || 1) + 1;
      else cart.push({ ...product, qty: 1 });
      localStorage.setItem('cart', JSON.stringify(cart));
      window.dispatchEvent(new CustomEvent('agri:cart-changed', { detail: cart }));
      cartStatus.textContent = `${product.name} added to your cart.`;
      cartStatus.removeAttribute('data-error');
    } catch {
      cartStatus.textContent = 'Could not add to cart. Please try again.';
      cartStatus.setAttribute('data-error', '');
    }
  }

  function productCard(product) {
    const card = template.content.firstElementChild.cloneNode(true);
    const title = card.querySelector('a');
    title.textContent = product.name;
    title.href = grid.dataset.productBase.replace('__id__', encodeURIComponent(product.id));
    const picture = document.createElement('img');
    picture.alt = '';
    picture.loading = 'lazy';
    if (product.image) {
      picture.addEventListener('error', () => picture.remove(), { once: true });
      picture.src = product.image;
      card.querySelector('.delivery-image').append(picture);
    }
    card.querySelector('.delivery-meta').textContent = [product.farmer, product.location].filter(Boolean).join(' · ');
    card.querySelector('.delivery-price').textContent = [money.format(Number(product.price) || 0), product.unit].filter(Boolean).join(' / ');
    const add = card.querySelector('button');
    add.setAttribute('aria-label', `Add ${product.name} to cart`);
    add.addEventListener('click', () => addToCart(product));
    return card;
  }

  async function checkDelivery() {
    request?.abort();
    const controller = new AbortController();
    request = controller;
    const { pincode, source } = Object.fromEntries(new FormData(form));
    grid.replaceChildren();
    empty.hidden = true;
    status.removeAttribute('data-error');
    status.textContent = `Checking delivery for ${pincode}…`;
    cartStatus.textContent = '';
    try {
      const response = await fetch(source, { signal: controller.signal });
      if (!response.ok) throw new Error('Catalog unavailable');
      const catalog = await response.json();
      const products = catalog.filter(product => product?.id != null && String(product.pincode) === pincode);
      if (controller.signal.aborted) return;
      grid.replaceChildren(...products.map(productCard));
      empty.hidden = products.length > 0;
      status.textContent = `${products.length} ${products.length === 1 ? 'listing' : 'listings'} for ${pincode}`;
    } catch {
      if (controller.signal.aborted) return;
      status.textContent = 'Could not check availability. Please try again.';
      status.setAttribute('data-error', '');
    }
  }

  form.addEventListener('submit', event => { event.preventDefault(); checkDelivery(); });
  if (form.dataset.autoCheck === 'true' && form.checkValidity()) checkDelivery();
})();
