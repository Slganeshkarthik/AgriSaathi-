function bindProductSearch(render) {
  const input = document.getElementById('searchInput');
  const form = document.getElementById('searchForm');
  let query = '';

  function renderResults(submitted = false) {
    const products = window.__products || [];
    const matches = query ? products.filter(product =>
      [product.name, product.farmer, product.location, product.category, product.seller, product.seller_name, product.seller_username, product.origin].some(value =>
        String(value ?? '').toLowerCase().includes(query)
      )
    ) : products;
    render(matches, query, submitted);
  }

  function clearResults() {
    if (!query || input.value.trim()) return;
    query = '';
    renderResults();
  }

  form.addEventListener('submit', event => {
    event.preventDefault();
    query = input.value.trim().toLowerCase();
    renderResults(true);
  });
  input.addEventListener('input', clearResults);
  input.addEventListener('search', clearResults);

  return {
    render: () => renderResults(),
    clear: () => {
      input.value = '';
      query = '';
      renderResults();
    },
  };
}
