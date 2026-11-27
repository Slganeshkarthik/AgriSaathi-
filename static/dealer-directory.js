(() => {
  const tools = document.getElementById('dealer-tools');
  const search = document.getElementById('dealer-search');
  const cards = [...document.querySelectorAll('.dealer-card')];
  const categories = [...tools.querySelectorAll('[data-category]')];
  const count = document.getElementById('dealer-count');
  const empty = document.getElementById('dealer-empty');
  const reset = document.getElementById('dealer-reset');
  let category = '';

  function update() {
    const query = search.value.trim().toLowerCase();
    let visible = 0;
    for (const card of cards) {
      card.hidden = (category && card.dataset.category !== category)
        || !card.textContent.toLowerCase().includes(query);
      if (!card.hidden) visible += 1;
    }
    for (const button of categories) {
      button.setAttribute('aria-pressed', String(button.dataset.category === category));
    }
    count.textContent = `${visible} ${visible === 1 ? 'dealer' : 'dealers'}`;
    empty.hidden = visible > 0;
    reset.hidden = !query && !category;
  }

  search.addEventListener('input', update);
  for (const button of categories) {
    button.addEventListener('click', () => { category = button.dataset.category; update(); });
  }
  reset.addEventListener('click', () => {
    search.value = '';
    category = '';
    update();
    search.focus();
  });
  tools.hidden = cards.length === 0;
  update();
})();
