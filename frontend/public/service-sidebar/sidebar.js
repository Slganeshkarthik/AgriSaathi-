(() => {
  const groups = [
    ['Crop management', [
      { label: 'Crop suggestions & planting weather', path: '/farmer-dashboard?tool=crop', role: 'farmer' },
      { label: 'Farm Assistant', path: '/assistant' },
      { label: 'Book a soil test', path: '/farmers2.html#soil-test', flaskOnly: true, role: 'farmer' },
    ]],
    ['Market & pricing', [
      { label: 'Price forecast', path: '/farmer-dashboard?tool=price', role: 'farmer' },
      { label: 'Produce marketplace', path: '/home.html?force=true', react: '/' },
      { label: 'Farm supplies', path: '/farmers2.html', react: '/farmers' },
      { label: 'Sell & manage products', path: '/farmer_products.html', flaskOnly: true, role: 'farmer' },
    ]],
    ['Weather & field monitoring', [
      { label: 'Sensor overview', path: '/iot' },
      { label: 'Live sensor readings', path: '/iot?section=live' },
      { label: 'Manage devices', path: '/iot?section=management' },
      { label: 'Sensor reliability', path: '/iot?section=reliability' },
      { label: 'Sensor security', path: '/iot?section=security' },
      { label: 'Download sensor reports', path: '/iot?section=reports' },
    ]],
    ['Financial support', [
      { label: 'Government schemes', path: '/farmer-dashboard?tool=schemes', role: 'farmer' },
    ]],
    ['Delivery & shopping', [
      { label: '30-minute delivery', path: '/30-min.html?source=home', farmerPath: '/30-min.html?source=farmers', react: '/30-min' },
      { label: 'Cart', path: '/cart.html', react: '/cart' },
    ]],
    ['Community & learning', [
      { label: 'Farmer community', path: '/community.html', flaskOnly: true },
      { label: 'Contact dealers', path: '/contact.html', flaskOnly: true },
      { label: 'Organic farming tutorials', path: 'https://www.farmatma.in/organic-farming/', external: true },
    ]],
    ['Account', [
      { label: 'Profile & orders', path: '/profile.html', react: '/profile', role: 'member' },
      { label: 'Admin panel', path: '/admin.html', react: '/admin', role: 'admin' },
      { label: 'Sign out', path: '/logout', action: 'logout', role: 'member' },
      { label: 'Sign in', path: '/login.html', react: '/login', role: 'guest' },
      { label: 'Create an account', path: '/signup.html', react: '/signup', role: 'guest' },
    ]],
  ];

  const defaults = { '/farmer-dashboard': ['tool', 'price'], '/iot': ['section', 'overview'] };

  class AgriServiceSidebar extends HTMLElement {
    static get observedAttributes() {
      return ['data-role', 'data-location', 'data-mode', 'data-backend-origin', 'data-cart-count'];
    }

    connectedCallback() {
      if (this.panel) return;
      this.innerHTML = `
        <div class="agri-menu-anchor">
          <button class="agri-menu-toggle" type="button" aria-controls="agri-services" aria-expanded="false" aria-label="Open services menu">
            <span class="agri-menu-icon" aria-hidden="true"></span>
            <span class="agri-menu-label" aria-hidden="true">Menu</span>
          </button>
        </div>
        <dialog class="agri-menu" id="agri-services" aria-labelledby="agri-services-title">
          <div class="agri-menu-frame">
            <div class="agri-menu-header">
              <a class="agri-menu-brand" href="/" data-service-link>
                <span class="agri-menu-mark" aria-hidden="true">A</span>
                <span><strong>AgriConnect</strong><span id="agri-services-title">Services</span></span>
              </a>
              <button class="agri-menu-close" type="button" aria-label="Close services menu" autofocus>×</button>
            </div>
            <nav class="agri-menu-groups" aria-label="AgriConnect services"></nav>
          </div>
        </dialog>`;
      this.trigger = this.querySelector('.agri-menu-toggle');
      this.panel = this.querySelector('.agri-menu');
      this.navigation = this.querySelector('nav');
      this.trigger.addEventListener('click', () => {
        this.renderLinks();
        this.panel.showModal();
        this.trigger.setAttribute('aria-expanded', 'true');
        this.navigation.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: 'nearest' });
      });
      this.panel.addEventListener('close', () => {
        this.trigger.setAttribute('aria-expanded', 'false');
        this.trigger.focus({ preventScroll: true });
      });
      this.panel.addEventListener('click', event => this.handleClick(event));
      this.renderLinks();
    }

    attributeChangedCallback(_attribute, previous, value) {
      if (this.navigation && previous !== value) this.renderLinks();
    }

    handleClick(event) {
      if (event.target === this.panel || event.target.closest('.agri-menu-close')) {
        this.panel.close();
        return;
      }
      const link = event.target.closest('a[data-service-link]');
      if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      this.panel.close();
      if (link.target === '_blank' || link.origin !== window.location.origin) return;
      const navigate = new CustomEvent('agri-service-navigate', {
        cancelable: true, detail: { path: link.pathname + link.search + link.hash, action: link.dataset.action },
      });
      if (!this.dispatchEvent(navigate)) event.preventDefault();
    }

    renderLinks() {
      const role = this.dataset.role || 'guest';
      const variant = this.dataset.mode || 'flask';
      const current = new URL(this.dataset.location || window.location.href, window.location.origin);
      const activeLink = link => {
        if (link.origin !== current.origin) return false;
        const pathname = current.pathname.replace(/\/$/, '') || '/';
        if (link.pathname === '/home.html' && pathname === '/') return true;
        if (link.pathname === '/admin.html' && pathname === '/admin') return true;
        if (link.pathname !== pathname) return false;
        if (link.hash || (link.pathname === '/farmers2.html' && current.hash === '#soil-test')) return link.hash === current.hash;
        const defaultView = defaults[link.pathname];
        if (!defaultView) return true;
        const [parameter, defaultValue] = defaultView;
        return (link.searchParams.get(parameter) || defaultValue) === (current.searchParams.get(parameter) || defaultValue);
      };

      const visible = item => {
        if (!item.role) return true;
        if (item.role === 'member') return role !== 'guest' && role !== 'loading' && (item.action || role !== 'admin');
        return item.role === role;
      };

      this.navigation.replaceChildren();
      for (const [name, items] of groups) {
        const links = items.filter(visible);
        if (!links.length) continue;
        const section = document.createElement('section');
        const title = document.createElement('h2');
        title.textContent = name;
        section.append(title);
        for (const item of links) {
          const anchor = document.createElement('a');
          const path = variant === 'react' && item.react ? item.react : (role === 'farmer' && item.farmerPath) || item.path;
          const origin = variant === 'react' && item.flaskOnly ? this.dataset.backendOrigin || window.location.origin : window.location.origin;
          anchor.href = new URL(path, origin);
          anchor.dataset.serviceLink = '';
          if (item.action) anchor.dataset.action = item.action;
          anchor.textContent = item.label;
          if (activeLink(new URL(anchor.href))) anchor.setAttribute('aria-current', 'page');
          if (item.external) {
            anchor.target = '_blank';
            anchor.rel = 'noopener noreferrer';
          }
          if (item.label === 'Cart' && Number(this.dataset.cartCount) > 0) {
            const count = document.createElement('span');
            count.className = 'agri-menu-count';
            count.textContent = this.dataset.cartCount;
            anchor.append(count);
          }
          section.append(anchor);
        }
        this.navigation.append(section);
      }
    }
  }

  if (!customElements.get('agri-service-sidebar')) customElements.define('agri-service-sidebar', AgriServiceSidebar);
})();
