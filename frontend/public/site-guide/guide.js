(() => {
  const api = '/api/site-guide';
  const pathPattern = /^\/(?![\\/])[^\\\u0000-\u001f]*$/u;
  const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

  function readCart() {
    const items = JSON.parse(localStorage.getItem('cart') || '[]');
    return Array.isArray(items) ? items : [];
  }

  function itemQuantity(item) {
    return Number(item?.qty ?? item?.quantity) || 1;
  }

  function words(value) {
    return (value.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).map(word =>
      /(?:oes|ches)$/.test(word) ? word.slice(0, -2) : word.replace(/s$/, ''));
  }

  function addText(parent, tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  }

  async function request(path, options) {
    const response = await fetch(api + path, { credentials: 'same-origin', ...options });
    const file = response.headers?.get('Content-Disposition')?.match(/filename="?([\w.-]+)"?/);
    if (response.ok && file) return { file: await response.blob(), filename: file[1] };
    const result = await response.json().catch(() => null);
    if (!response.ok || !result) throw new Error(result?.message || 'Could not reach the site assistant. Try again.');
    return result;
  }

  class AgriSiteGuide extends HTMLElement {
    connectedCallback() {
      if (this.dialog) return;
      this.innerHTML = `
        <button class="site-guide-launch" type="button" aria-controls="site-guide-chat" aria-expanded="false">
          <span aria-hidden="true">✦</span> Ask AgriConnect
        </button>
        <dialog id="site-guide-chat" class="site-guide-dialog" aria-labelledby="site-guide-title">
          <div class="site-guide-frame">
            <header class="site-guide-heading">
              <h2 id="site-guide-title">AgriConnect Assistant</h2>
              <div class="site-guide-heading-actions">
                <button class="site-guide-new" type="button" hidden>New chat</button>
                <button class="site-guide-close" type="button" aria-label="Close assistant">×</button>
              </div>
            </header>
            <div class="site-guide-thread" role="log" aria-label="Assistant conversation" aria-live="polite">
              <p class="site-guide-message">Ask a question, draft a message, or use an AgriConnect service.</p>
              <div class="site-guide-examples" aria-label="Example requests">
                <button type="button">Research government schemes</button>
                <button type="button">Find tomato seeds</button>
                <button type="button">Book a soil test</button>
                <button class="site-guide-research-example" type="button" hidden>How does drip irrigation work?</button>
              </div>
            </div>
            <p class="site-guide-status" role="status" hidden></p>
            <p class="site-guide-cloud" hidden></p>
            <section class="site-guide-voice" aria-label="Voice assistance" hidden>
              <div class="site-guide-voice-row">
                <button class="site-guide-dictate" type="button" aria-pressed="false" hidden>Dictate</button>
                <button class="site-guide-install" type="button" hidden>Install speech language</button>
                <details class="site-guide-voice-options">
                  <summary>Voice options</summary>
                  <label>Voice language <select class="site-guide-language"></select></label>
                  <label class="site-guide-online-label"><input class="site-guide-online" type="checkbox">
                    Allow browser speech service (may send audio online)</label>
                </details>
              </div>
              <p class="site-guide-voice-status" role="status" hidden></p>
            </section>
            <form class="site-guide-form">
              <label class="site-guide-label" for="site-guide-message">Ask about AgriConnect</label>
              <textarea id="site-guide-message" name="message" rows="1" maxlength="2000" autocomplete="off"
                placeholder="Ask a question or request a task" required autofocus></textarea>
              <button type="submit">Send</button>
            </form>
          </div>
        </dialog>`;

      this.launch = this.querySelector('.site-guide-launch');
      this.dialog = this.querySelector('dialog');
      this.thread = this.querySelector('.site-guide-thread');
      this.status = this.querySelector('.site-guide-status');
      this.cloudNote = this.querySelector('.site-guide-cloud');
      this.researchExample = this.querySelector('.site-guide-research-example');
      this.form = this.querySelector('form');
      this.input = this.form.elements.message;
      this.sendButton = this.form.querySelector('button');
      this.newChatButton = this.querySelector('.site-guide-new');
      this.examples = this.querySelector('.site-guide-examples');
      this.transcriptTip = null;
      this.fileUrls = new Set();
      this.openCount = 0;
      this.busy = false;
      this.setupVoice();

      this.launch.addEventListener('click', () => {
        this.dialog.showModal();
        this.openCount += 1;
        this.launch.setAttribute('aria-expanded', 'true');
        if (!this.busy) this.sessionRequest = null;
        this.getSession().catch(() => {});
      });
      this.newChatButton.addEventListener('click', () => this.newChat());
      this.querySelector('.site-guide-close').addEventListener('click', () => this.dialog.close());
      this.dialog.addEventListener('close', () => {
        this.voice?.cancel();
        this.launch.setAttribute('aria-expanded', 'false');
        this.launch.focus({ preventScroll: true });
      });
      this.dialog.addEventListener('click', event => {
        if (event.target === this.dialog) this.dialog.close();
      });
      this.examples.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button) return;
        this.input.value = button.textContent;
        this.input.focus();
      });
      this.form.addEventListener('submit', event => {
        event.preventDefault();
        this.send();
      });
      this.input.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          this.form.requestSubmit();
        }
      });
    }

    disconnectedCallback() {
      this.voice?.cancel();
      for (const url of this.fileUrls || []) URL.revokeObjectURL(url);
      this.fileUrls?.clear();
    }

    setupVoice() {
      const support = window.AgriVoice;
      if (!support) return;
      this.voicePanel = this.querySelector('.site-guide-voice');
      this.dictate = this.querySelector('.site-guide-dictate');
      this.installLanguage = this.querySelector('.site-guide-install');
      this.language = this.querySelector('.site-guide-language');
      this.online = this.querySelector('.site-guide-online');
      this.voiceStatus = this.querySelector('.site-guide-voice-status');
      for (const [value, label] of support.languages) this.language.append(new Option(label, value));
      this.voice = support.create({
        onTranscript: text => {
          this.input.value = text.slice(0, this.input.maxLength);
          this.input.focus();
        },
        onChange: state => this.updateVoice(state),
      });
      this.dictate.addEventListener('click', () => this.voice.start());
      this.installLanguage.addEventListener('click', () => this.voice.install());
      this.language.addEventListener('change', () => this.voice.changeLanguage(this.language.value));
      this.online.addEventListener('change', () => this.voice.setOnline(this.online.checked));
    }

    updateVoice(state = this.voiceState) {
      this.voiceState = state;
      this.sendButton.disabled = this.busy || Boolean(state?.listening || state?.checking);
      this.newChatButton.disabled = this.busy;
      if (!state) return;
      const occupied = this.busy || state.checking || state.listening;
      this.voicePanel.hidden = !state.supported && !state.canSpeak;
      this.dictate.hidden = !state.supported;
      this.dictate.disabled = this.busy || state.checking;
      this.dictate.textContent = state.listening ? 'Stop microphone' : 'Dictate';
      this.dictate.setAttribute('aria-pressed', String(state.listening));
      this.installLanguage.hidden = !state.installable;
      this.installLanguage.disabled = occupied;
      this.language.disabled = occupied;
      this.language.value = state.language;
      this.online.closest('label').hidden = !state.supported;
      this.online.disabled = occupied;
      this.online.checked = state.online;
      const notice = state.notice || (state.listening ? 'Listening…' : state.checking ? 'Preparing voice input…' : '');
      this.voiceStatus.textContent = notice;
      this.voiceStatus.hidden = !notice;
      for (const button of this.thread.querySelectorAll('.site-guide-read')) button.disabled = occupied;
    }

    getSession() {
      if (!this.sessionRequest) {
        this.sessionRequest = request('/session').then(session => {
          const notices = [];
          if (session.web_research_enabled) notices.push('Public questions may be sent to search providers.');
          if (session.cloud_enabled) notices.push('Gemini may process recent chat messages.');
          this.cloudNote.textContent = notices.join(' ');
          this.cloudNote.hidden = notices.length === 0;
          this.researchExample.hidden = !session.web_research_enabled;
          if (Array.isArray(session.turns)) this.restoreTurns(session.turns);
          return session;
        }).catch(error => {
          this.sessionRequest = null;
          throw error;
        });
      }
      return this.sessionRequest;
    }

    restoreTurns(turns) {
      const tip = turns[turns.length - 1]?.id ?? null;
      if (tip === this.transcriptTip) return;
      this.transcriptTip = tip;
      for (const bubble of this.thread.querySelectorAll('[data-chat-turn]')) bubble.remove();
      for (const turn of turns) {
        this.append(turn.message, true);
        this.append(turn.response, false, turn.destination, this.destinationUrl(turn.destination), turn);
      }
      this.examples.hidden = turns.length > 0;
      this.newChatButton.hidden = turns.length === 0;
    }

    async newChat() {
      if (this.busy) return;
      this.busy = true;
      this.voice?.cancel();
      this.updateVoice();
      try {
        const session = await this.getSession();
        const result = await request('/history', {
          method: 'DELETE', headers: { 'X-Site-Guide-CSRF': session.csrf },
        });
        this.restoreTurns(result.turns);
        this.input.value = '';
        this.input.focus();
        this.status.hidden = true;
      } catch (error) {
        this.sessionRequest = null;
        this.status.textContent = error.message;
        this.status.hidden = false;
      } finally {
        this.busy = false;
        this.updateVoice();
      }
    }

    destinationUrl(destination) {
      if (!destination || !pathPattern.test(destination.href || '')) return null;
      if (this.dataset.mode !== 'react') return new URL(destination.href, window.location.origin);
      if (destination.react && pathPattern.test(destination.react)) return new URL(destination.react, window.location.origin);
      return new URL(destination.href, this.dataset.backendOrigin || window.location.origin);
    }

    append(message, byUser, destination, url, result) {
      const bubble = document.createElement('div');
      bubble.className = byUser ? 'site-guide-message site-guide-user' : 'site-guide-message';
      bubble.dataset.chatTurn = '';
      addText(bubble, 'p', message);
      if (result) this.renderResult(bubble, result);
      if (url) {
        const link = document.createElement('a');
        link.className = 'site-guide-destination';
        link.href = url.href;
        link.textContent = `Open ${destination.label}`;
        bubble.append(link);
      }
      if (!byUser && this.voiceState?.canSpeak) {
        const read = document.createElement('button');
        read.type = 'button';
        read.className = 'site-guide-read';
        read.textContent = 'Read aloud';
        read.addEventListener('click', () => this.voice.speak(message));
        bubble.append(read);
      }
      this.thread.append(bubble);
      this.thread.scrollTop = this.thread.scrollHeight;
    }

    resultLink(container, href, label) {
      if (typeof href !== 'string') return;
      const internal = pathPattern.test(href);
      if (!internal && !href.startsWith('https://')) return;
      const link = addText(container, 'a', label);
      link.href = internal ? new URL(href, this.dataset.backendOrigin || window.location.origin).href : href;
      if (!internal || href.startsWith('/api/download-invoice/')) {
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
      }
    }

    renderResult(bubble, result) {
      if (result.note) addText(bubble, 'small', result.note).className = 'site-guide-result-note';
      if (result.rows?.length) {
        const list = addText(bubble, 'ul', '');
        for (const row of result.rows) {
          const item = addText(list, 'li', '');
          addText(item, 'strong', row.title);
          if (row.detail) addText(item, 'p', row.detail);
          if (row.href) this.resultLink(item, row.href, row.link);
        }
      }
      if (result.links?.length) {
        const links = addText(bubble, 'ul', '');
        for (const link of result.links) this.resultLink(addText(links, 'li', ''), link.href, link.label);
      }
      if (result.form) this.renderForm(bubble, result.form);
      if (result.cart) this.renderCart(bubble, result.cart);
    }

    renderForm(bubble, review) {
      const form = document.createElement('form');
      form.className = 'site-guide-task-form';
      const fields = addText(form, 'fieldset', '');
      addText(fields, 'legend', review.label);
      for (const field of review.fields) {
        const label = addText(fields, 'label', field.label);
        const tag = ['select', 'textarea'].includes(field.type) ? field.type : 'input';
        const input = addText(label, tag, '');
        input.name = field.name;
        input.required = field.required;
        if (tag === 'select') {
          if (!field.options.some(([value]) => value === '')) input.add(new Option('Select…', ''));
          for (const [value, name] of field.options) input.add(new Option(name, value));
        } else if (tag === 'input') {
          input.type = field.type;
          if (field.type === 'number') input.step = 'any';
        }
        if (['text', 'tel', 'textarea'].includes(field.type)) input.maxLength = field.limit;
        if (field.type === 'file') {
          input.accept = '.pdf,.docx,.txt';
          input.multiple = true;
        } else {
          input.value = field.value;
        }
      }
      if (form.elements.period) {
        const updateDates = () => {
          const custom = form.elements.period.value === 'custom';
          for (const name of ['start', 'end']) {
            const input = form.elements[name];
            input.closest('label').hidden = !custom;
            input.required = custom;
          }
        };
        form.elements.period.addEventListener('change', updateDates);
        updateDates();
      }
      const submit = addText(fields, 'button', review.label);
      submit.type = 'submit';
      const status = addText(form, 'p', '');
      status.setAttribute('role', 'status');
      bubble.append(form);
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (this.busy) return;
        const data = new FormData(form);
        const multipart = review.task === 'schemes';
        const values = Object.fromEntries(data);
        const options = {
          method: 'POST', headers: {}, body: data,
        };
        if (!multipart) {
          options.headers['Content-Type'] = 'application/json';
          options.body = JSON.stringify({ ...values, token: review.token });
        }
        this.busy = true;
        this.updateVoice();
        fields.disabled = true;
        status.textContent = 'Running task…';
        try {
          const session = await this.getSession();
          options.headers['X-Site-Guide-CSRF'] = session.csrf;
          const result = await request('/task/' + encodeURIComponent(review.task), options);
          if (result.file) {
            const url = URL.createObjectURL(result.file);
            status.textContent = '';
            const link = addText(status, 'a', 'Download ' + result.filename);
            link.href = url;
            link.download = result.filename;
            this.fileUrls.add(url);
            if (this.dialog.open) link.click();
          } else {
            form.remove();
            this.append(result.response, false, null, null, result);
          }
        } catch (error) {
          status.textContent = error.message;
          fields.disabled = false;
        } finally {
          this.busy = false;
          this.updateVoice();
        }
      });
    }

    renderCart(bubble, offer) {
      const target = addText(bubble, 'div', '');
      let cart;
      try { cart = readCart(); } catch {
        addText(target, 'p', 'Could not read the cart in this browser.');
        return;
      }
      const action = offer.action;
      const shopping = action === 'catalog' || action === 'cart_add';
      const query = words(offer.query || '');
      const items = shopping ? offer.products : action === 'cart' ? cart : cart.filter(item =>
        query.length && query.every(word => words(String(item.name || '')).includes(word)));
      if (!items.length) {
        if (!shopping) addText(target, 'p', action === 'cart' ? 'Your cart is empty.' : 'No cart items match that name.');
        return;
      }
      const list = addText(target, 'ul', '');
      const change = action !== 'cart' && action !== 'catalog';
      for (const item of items) {
        const line = addText(list, 'li', '');
        const quantity = !shopping ? `${itemQuantity(item)} × ` : '';
        addText(line, 'strong', quantity + item.name);
        addText(line, 'p', `${money.format(item.price)} / ${item.unit || 'item'}`);
        if (change) {
          const label = { cart_add: `Add ${offer.quantity} to cart`, cart_remove: 'Remove from cart',
            cart_quantity: `Set quantity to ${offer.quantity}` }[action];
          const button = addText(line, 'button', label);
          button.type = 'button';
          button.className = 'site-guide-action';
          button.setAttribute('aria-label', `${label} · ${item.name}`);
          button.addEventListener('click', () => this.updateCart(button, item, offer));
        }
      }
      if (action === 'cart') addText(target, 'p', 'Total ' + money.format(items.reduce(
        (total, item) => total + Number(item.price) * itemQuantity(item), 0)));
    }

    updateCart(button, item, offer) {
      try {
        const cart = readCart();
        const index = cart.findIndex(entry => String(entry.id) === String(item.id));
        const previous = cart[index];
        if (offer.action !== 'cart_add' && !previous) throw new Error('That item has already been removed.');
        const removed = offer.action === 'cart_remove';
        if (removed) {
          cart.splice(index, 1);
        } else {
          const quantity = offer.quantity + (offer.action === 'cart_add' && previous ? itemQuantity(previous) : 0);
          const stock = item.stock ?? previous?.stock;
          if (Number.isInteger(stock) && quantity > stock) throw new Error(`Only ${stock} in stock.`);
          const updated = { ...(previous || item), qty: quantity, quantity };
          if (previous) cart[index] = updated;
          else cart.push(updated);
        }
        localStorage.setItem('cart', JSON.stringify(cart));
        window.dispatchEvent(new CustomEvent('agri:cart-changed', { detail: cart }));
        button.disabled = true;
        this.append(removed ? `${item.name} was removed from your cart.` : `Your cart was updated for ${item.name}.`, false);
      } catch (error) {
        this.append(error.message || 'Could not update your cart.', false);
      }
    }

    async send() {
      const message = this.input.value.trim();
      if (this.sendButton.disabled || !message) return;
      this.busy = true;
      this.updateVoice();
      this.input.readOnly = true;
      this.status.textContent = 'Working on your request…';
      this.status.hidden = false;
      const openCount = this.openCount;
      try {
        const session = await this.getSession();
        const result = await request('/chat', {
          method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Site-Guide-CSRF': session.csrf },
          body: JSON.stringify({ message, page_path: location.pathname + location.search }),
        });
        this.examples.hidden = true;
        this.input.value = '';
        const url = this.destinationUrl(result.destination);
        const samePage = url?.href === window.location.href;
        const reply = result.response + (result.navigate && samePage ? ' You’re already on this page.' : '');
        this.append(message, true);
        if (result.results?.length) {
          for (const task of result.results) this.append(task.response, false, null, null, task);
        } else {
          this.append(reply, false, result.destination, url);
        }
        if (result.turn_id) {
          this.transcriptTip = result.turn_id;
          this.newChatButton.hidden = false;
        }
        this.status.hidden = true;
        if (result.navigate && url && !samePage && this.dialog.open && openCount === this.openCount) {
          window.location.assign(url.href);
        }
      } catch (error) {
        this.sessionRequest = null;
        this.status.textContent = error.message;
      } finally {
        this.busy = false;
        this.updateVoice();
        this.input.readOnly = false;
      }
    }
  }

  if (!customElements.get('agri-site-guide')) customElements.define('agri-site-guide', AgriSiteGuide);
  // The React shell renders its own guide so it can supply its route mode and backend origin.
  if (!document.getElementById('root') && !document.querySelector('agri-site-guide')) {
    document.body.append(document.createElement('agri-site-guide'));
  }
})();
