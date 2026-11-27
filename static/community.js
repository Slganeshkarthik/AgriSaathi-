(() => {
  const root = document.getElementById('community');
  const api = root.dataset.postsUrl;
  const filters = document.getElementById('community-filters');
  const searchForm = document.getElementById('searchForm');
  const search = document.getElementById('searchInput');
  const feed = document.getElementById('community-feed');
  const status = document.getElementById('community-feed-status');
  const notice = document.getElementById('community-notice');
  const retry = document.getElementById('community-retry');
  const more = document.getElementById('community-more');
  const back = document.getElementById('community-back');
  const clear = document.getElementById('community-clear');
  const guestSignIn = document.getElementById('community-sign-in');
  const filterNames = ['crop', 'topic', 'replies', 'sort'];
  let request;
  let nextPage = 1;

  search.maxLength = Number(root.dataset.searchLimit);

  async function fetchData(url, options) {
    const response = await fetch(url, options);
    const body = await response.json().catch(() => null);
    if (!response.ok || !body?.success) throw new Error(body?.message || 'Could not reach the community. Try again.');
    return body;
  }

  function copyTemplate(id) {
    return document.getElementById(id).content.firstElementChild.cloneNode(true);
  }

  function viewParams() {
    return new URLSearchParams(location.search);
  }

  function currentPost() {
    const id = viewParams().get('post');
    return id && /^[0-9]{1,19}$/.test(id) ? id : '';
  }

  function updateView(params, message = '') {
    const url = new URL(location.href);
    url.search = params.toString();
    url.hash = '';
    if (url.href !== location.href) history.pushState(null, '', url.href);
    notice.textContent = message;
    syncView();
    loadPosts();
  }

  function applyFilters() {
    const next = new URLSearchParams();
    const query = search.value.trim();
    for (const name of filterNames) {
      const value = filters.elements[name].value;
      if (value && (query || value !== 'newest')) next.set(name, value);
    }
    if (query) next.set('q', query);
    updateView(next);
  }

  function syncView() {
    const params = viewParams();
    search.value = (params.get('q') || '').slice(0, search.maxLength);
    const searching = Boolean(search.value.trim());
    const sort = filters.elements.sort;
    const newest = sort.querySelector('option[value="newest"]');
    newest.hidden = newest.disabled = !searching;
    sort.options[0].textContent = searching ? 'Best match' : 'Newest';
    for (const name of filterNames) {
      const select = filters.elements[name];
      const value = params.get(name) || '';
      select.value = [...select.options].some(option => !option.disabled && option.value === value) ? value : select.options[0].value;
    }
    const post = currentPost();
    back.hidden = !post;
    filters.hidden = Boolean(post);
    clear.disabled = !hasFilters();
    if (guestSignIn) guestSignIn.href = signInUrl(post);
  }

  function hasFilters() {
    return Boolean(search.value.trim()) || filterNames.some(name => {
      const value = filters.elements[name].value;
      return value && (name !== 'sort' || value !== 'newest');
    });
  }

  function showPost(id, message) {
    const params = viewParams();
    params.set('post', id);
    updateView(params, message);
  }

  function closePost(message) {
    const params = viewParams();
    params.delete('post');
    updateView(params, message);
  }

  function permalink(id) {
    const url = new URL(location.pathname, location.origin);
    url.searchParams.set('post', id);
    return url.href;
  }

  function signInUrl(id) {
    const url = new URL(root.dataset.loginUrl, location.origin);
    if (id) url.searchParams.set('post', id);
    else if (filters.elements.crop.value) url.searchParams.set('crop', filters.elements.crop.value);
    return url.href;
  }

  async function copyLink(container, href) {
    try {
      await navigator.clipboard.writeText(href);
      container.textContent = 'Link copied.';
    } catch {
      const input = document.createElement('input');
      input.value = href;
      input.readOnly = true;
      input.setAttribute('aria-label', 'Discussion link');
      container.replaceChildren(input);
      input.select();
    }
  }

  function setByline(card, item) {
    const author = item.author_name || item.username;
    const initials = author.trim().split(/\s+/).slice(0, 2).map(word => Array.from(word)[0]).join('');
    card.querySelector('[data-author]').textContent = author;
    card.querySelector('[data-avatar]').textContent = initials.toLocaleUpperCase();
    const date = card.querySelector('[data-date]');
    const timestamp = item.created_at || '';
    const local = timestamp.match(/^(\d{2})-(\d{2})-(\d{4}) (\d{2}:\d{2})/);
    date.textContent = local ? `${local[1]}/${local[2]}/${local[3]}` : timestamp;
    if (local) date.dateTime = `${local[3]}-${local[2]}-${local[1]}T${local[4]}+05:30`;
  }

  function replyCard(reply) {
    const card = copyTemplate('community-reply-template');
    setByline(card, reply);
    card.querySelector('[data-content]').textContent = reply.content;
    return card;
  }

  function renderPost(post) {
    const card = copyTemplate('community-post-template');
    card.id = 'post-' + post.id;
    setByline(card, post);
    card.querySelector('[data-username]').textContent = '@' + post.username;
    card.querySelector('[data-content]').textContent = post.content;

    const link = card.querySelector('[data-title]');
    link.textContent = post.title;
    link.href = permalink(post.id);
    link.addEventListener('click', event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (String(post.id) !== currentPost()) showPost(post.id);
    });

    for (const name of ['crop', 'topic']) {
      const button = card.querySelector(`[data-${name}]`);
      button.textContent = post[name + '_label'];
      button.addEventListener('click', () => {
        filters.elements[name].value = post[name];
        applyFilters();
      });
    }

    const photo = card.querySelector('[data-photo]');
    if (typeof post.image_path === 'string' && /^\/static\/uploads\/[\w.-]+\.(?:png|jpe?g|gif|webp)$/i.test(post.image_path)) {
      photo.src = post.image_path;
      photo.hidden = false;
      photo.addEventListener('error', () => { photo.hidden = true; });
    }

    const actions = card.querySelector('.discussion-action-status');
    card.querySelector('[data-copy]').addEventListener('click', () => copyLink(actions, link.href));
    if (root.dataset.username === post.username) {
      const edit = card.querySelector('[data-edit]');
      const remove = card.querySelector('[data-delete]');
      edit.hidden = false;
      remove.hidden = false;
      edit.addEventListener('click', () => openEditor(post));
      remove.addEventListener('click', () => deletePost(post.id, remove, actions));
    }

    const replies = card.querySelector('[data-replies]');
    replies.append(...post.replies.map(replyCard));
    const summary = card.querySelector('[data-reply-count]');
    const showReplyCount = count => { summary.textContent = `${count} ${count === 1 ? 'reply' : 'replies'}`; };
    showReplyCount(post.reply_count);
    if (String(post.id) === currentPost()) card.querySelector('details').open = true;

    const replyForm = card.querySelector('.discussion-reply-form');
    if (replyForm) {
      replyForm.addEventListener('submit', event => {
        event.preventDefault();
        submitForm(replyForm, 'Posting reply…', async () => {
          const data = await fetchData(`${api}/${post.id}/replies`, jsonRequest('POST', { content: replyForm.elements.content.value }));
          replyForm.reset();
          if (filters.elements.replies.value === 'unanswered' && !currentPost()) {
            showPost(post.id, 'Reply posted.');
            return;
          }
          replies.append(replyCard(data.reply));
          showReplyCount(replies.children.length);
          replyForm.querySelector('.community-form-status').textContent = data.message;
        });
      });
    } else {
      card.querySelector('[data-sign-in]').href = signInUrl(post.id);
    }
    return card;
  }

  async function loadPosts(append = false) {
    request?.abort();
    const pending = new AbortController();
    request = pending;
    const page = append ? nextPage : 1;
    const params = new URLSearchParams({ page: String(page) });
    const post = currentPost();
    if (post) {
      params.set('post', post);
    } else {
      for (const name of filterNames) {
        if (filters.elements[name].value) params.set(name, filters.elements[name].value);
      }
      if (search.value.trim()) params.set('q', search.value.trim());
    }

    if (!append) feed.replaceChildren();
    status.textContent = 'Loading discussions…';
    feed.setAttribute('aria-busy', 'true');
    more.hidden = true;
    retry.hidden = true;
    try {
      const data = await fetchData(api + '?' + params, { signal: pending.signal });
      if (pending.signal.aborted) return;
      for (const post of data.posts) {
        if (!document.getElementById('post-' + post.id)) feed.append(renderPost(post));
      }
      const count = feed.children.length;
      if (count) {
        const query = params.get('q');
        const label = `Showing ${count} ${count === 1 ? 'discussion' : 'discussions'}`;
        const searched = data.search_correction || query;
        status.textContent = post ? '' : searched ? `${label} for “${searched}”.` : label;
      } else if (post) {
        status.textContent = 'This discussion is unavailable.';
      } else {
        status.textContent = hasFilters() ? 'No discussions match your search or filters.' : 'No discussions yet. Start one to ask a question.';
      }
      more.hidden = !data.has_more;
      nextPage = page + 1;
    } catch (error) {
      if (pending.signal.aborted) return;
      status.textContent = error.message;
      retry.hidden = false;
      retry.onclick = () => loadPosts(append);
    } finally {
      if (!pending.signal.aborted) feed.setAttribute('aria-busy', 'false');
    }
  }

  function jsonRequest(method, data) {
    return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) };
  }

  async function submitForm(form, message, submit) {
    const button = form.querySelector('button[type="submit"]');
    const feedback = form.querySelector('.community-form-status');
    if (button.disabled) return;
    button.disabled = true;
    feedback.textContent = message;
    try {
      await submit();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  async function deletePost(id, button, feedback) {
    if (!window.confirm('Delete this discussion and its replies?')) return;
    button.disabled = true;
    try {
      const data = await fetchData(`${api}/${id}`, { method: 'DELETE' });
      if (String(id) === currentPost()) closePost(data.message);
      else {
        notice.textContent = data.message;
        loadPosts();
      }
    } catch (error) {
      feedback.textContent = error.message;
      button.disabled = false;
    }
  }

  const editDialog = document.getElementById('community-edit');
  const editForm = document.getElementById('community-edit-form');
  function openEditor(post) {
    editForm.dataset.id = post.id;
    for (const name of ['title', 'content', 'crop', 'topic']) editForm.elements[name].value = post[name];
    editForm.querySelector('.community-form-status').textContent = '';
    editDialog.showModal();
  }
  document.getElementById('community-edit-close')?.addEventListener('click', () => editDialog.close());
  editForm?.addEventListener('submit', event => {
    event.preventDefault();
    submitForm(editForm, 'Saving changes…', async () => {
      const data = await fetchData(`${api}/${editForm.dataset.id}`, jsonRequest('PATCH', Object.fromEntries(new FormData(editForm))));
      editDialog.close();
      notice.textContent = data.message;
      loadPosts();
    });
  });

  const composer = document.getElementById('community-compose');
  const composeToggle = document.getElementById('community-compose-toggle');
  const createForm = document.getElementById('community-create');
  if (createForm) {
    const preview = document.getElementById('community-photo-preview');
    let photo;
    function showPreview(file) {
      if (photo) URL.revokeObjectURL(photo);
      photo = file && URL.createObjectURL(file);
      if (photo) preview.src = photo;
      else preview.removeAttribute('src');
      preview.hidden = !photo;
    }
    function toggleComposer(open) {
      composer.hidden = !open;
      composeToggle.setAttribute('aria-expanded', String(open));
      if (open) {
        if (!createForm.elements.crop.value && filters.elements.crop.value) {
          createForm.elements.crop.value = filters.elements.crop.value;
        }
        createForm.elements.crop.focus();
      } else {
        composeToggle.focus();
      }
    }
    composeToggle.addEventListener('click', () => toggleComposer(composer.hidden));
    document.getElementById('community-compose-close').addEventListener('click', () => toggleComposer(false));
    createForm.elements.image.addEventListener('change', event => showPreview(event.target.files[0]));
    createForm.addEventListener('submit', event => {
      event.preventDefault();
      submitForm(createForm, 'Posting discussion…', async () => {
        const data = await fetchData(api, { method: 'POST', body: new FormData(createForm) });
        createForm.reset();
        createForm.querySelector('.community-form-status').textContent = '';
        showPreview();
        toggleComposer(false);
        showPost(data.post_id, data.message);
      });
    });
  }

  filters.addEventListener('change', applyFilters);
  filters.addEventListener('submit', event => { event.preventDefault(); applyFilters(); });
  searchForm.addEventListener('submit', event => { event.preventDefault(); applyFilters(); });
  search.addEventListener('search', () => { if (!search.value) applyFilters(); });
  clear.addEventListener('click', () => updateView(new URLSearchParams()));
  back.addEventListener('click', () => closePost());
  more.addEventListener('click', () => loadPosts(true));
  window.addEventListener('popstate', () => {
    notice.textContent = '';
    syncView();
    loadPosts();
  });
  syncView();
  loadPosts();
})();
