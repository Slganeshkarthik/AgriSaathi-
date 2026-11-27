import { fireEvent, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import '../../public/site-guide/speech.js';
import '../../public/site-guide/guide.js';

function mountGuide() {
  document.querySelector('agri-site-guide')?.remove();
  const guide = document.createElement('agri-site-guide');
  document.body.append(guide);
  const dialog = guide.querySelector('dialog');
  dialog.showModal = () => dialog.setAttribute('open', '');
  dialog.close = () => {
    dialog.removeAttribute('open');
    dialog.dispatchEvent(new Event('close'));
  };
  fireEvent.click(screen.getByRole('button', { name: 'Ask AgriConnect' }));
  return guide;
}

test('the floating guide opens and offers a validated page from an explanation', async () => {
  const originalFetch = global.fetch;
  const api = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ csrf: 'test-csrf' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({
      response: 'Find reports in Sensor Monitoring.', navigate: false,
      destination: { id: 'reports', label: 'Download sensor reports', href: '/iot?section=reports' },
    }) });
  global.fetch = api;

  try {
    mountGuide();
    const launcher = screen.getByRole('button', { name: 'Ask AgriConnect' });
    expect(launcher).toHaveAttribute('aria-expanded', 'true');
    fireEvent.change(screen.getByRole('textbox', { name: 'Ask about AgriConnect' }), { target: { value: 'Where are sensor reports?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByRole('link', { name: 'Open Download sensor reports' })).toHaveAttribute('href', expect.stringMatching(/\/iot\?section=reports$/));
    expect(api.mock.calls[1][0]).toBe('/api/site-guide/chat');
    expect(api.mock.calls[1][1].headers['X-Site-Guide-CSRF']).toBe('test-csrf');
    fireEvent.click(screen.getByRole('button', { name: 'Close assistant' }));
    expect(launcher).toHaveFocus();
  } finally {
    global.fetch = originalFetch;
  }
});

test('restores a saved chat on a fresh page and clears it from New chat', async () => {
  const originalFetch = global.fetch;
  const api = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ csrf: 'test-csrf', turns: [{
      id: 'turn-1', message: 'How does drip irrigation work?', response: 'Drip lines water the roots.',
      links: [{ label: 'Irrigation study', href: 'https://doi.org/10.1234/irrigation' }],
    }] }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ turns: [] }) });
  global.fetch = api;
  try {
    mountGuide();
    expect(await screen.findByText('Drip lines water the roots.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Irrigation study' })).toHaveAttribute('href', 'https://doi.org/10.1234/irrigation');
    fireEvent.click(screen.getByRole('button', { name: 'New chat' }));
    await screen.findByRole('button', { name: 'Research government schemes' });
    expect(screen.queryByText('Drip lines water the roots.')).not.toBeInTheDocument();
    expect(api.mock.calls[1]).toEqual(['/api/site-guide/history', expect.objectContaining({
      method: 'DELETE', headers: { 'X-Site-Guide-CSRF': 'test-csrf' },
    })]);
  } finally {
    global.fetch = originalFetch;
  }
});

test('cart actions change the existing storefront cart only when selected', async () => {
  const originalFetch = global.fetch;
  const savedCart = localStorage.getItem('cart');
  const changed = jest.fn();
  window.addEventListener('agri:cart-changed', changed);
  localStorage.setItem('cart', '[]');
  global.fetch = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ csrf: 'test-csrf' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ results: [{
      response: 'Here are matching products.', cart: {
        action: 'cart_add', quantity: 2, products: [{ id: 't1', name: 'Tomato Seeds', price: 45, unit: 'packet', stock: 5 }],
      },
    }] }) });
  try {
    mountGuide();
    fireEvent.change(screen.getByRole('textbox', { name: 'Ask about AgriConnect' }), { target: { value: 'Add two packets of tomato seeds' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    const confirm = await screen.findByRole('button', { name: 'Add 2 to cart · Tomato Seeds' });
    expect(JSON.parse(localStorage.getItem('cart'))).toEqual([]);
    fireEvent.click(confirm);
    expect(JSON.parse(localStorage.getItem('cart'))).toEqual([expect.objectContaining({ id: 't1', qty: 2, quantity: 2 })]);
    expect(changed).toHaveBeenCalledTimes(1);
    expect(confirm).toBeDisabled();
  } finally {
    window.removeEventListener('agri:cart-changed', changed);
    if (savedCart === null) localStorage.removeItem('cart');
    else localStorage.setItem('cart', savedCart);
    global.fetch = originalFetch;
  }
});

test('submits reviewed fields to the task and shows the returned receipt', async () => {
  const originalFetch = global.fetch;
  global.fetch = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ csrf: 'test-csrf' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ results: [{
      response: 'Review your community post.',
      form: { task: 'community', label: 'Publish community post', token: 'review-token', fields: [
        { name: 'title', label: 'Post title', type: 'text', value: 'My garden', required: true, limit: 120 },
        { name: 'content', label: 'Post text', type: 'textarea', value: 'First draft', required: true, limit: 2000 },
      ] },
    }] }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ response: 'Your post was published to the farmer community.' }) });
  try {
    mountGuide();
    fireEvent.change(screen.getByRole('textbox', { name: 'Ask about AgriConnect' }), { target: { value: 'Draft a community post' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    const submit = await screen.findByRole('button', { name: 'Publish community post' });
    fireEvent.change(screen.getByLabelText('Post text'), { target: { value: 'Edited before publishing' } });
    expect(global.fetch).toHaveBeenCalledTimes(2);
    fireEvent.click(submit);
    expect(await screen.findByText('Your post was published to the farmer community.')).toBeInTheDocument();
    expect(global.fetch.mock.calls[2][0]).toBe('/api/site-guide/task/community');
    expect(JSON.parse(global.fetch.mock.calls[2][1].body)).toEqual({
      title: 'My garden', content: 'Edited before publishing', token: 'review-token',
    });
  } finally {
    global.fetch = originalFetch;
  }
});

function mockVoice(availability) {
  let microphone;
  class Recognition {
    constructor() {
      this.processLocally = false;
      this.start = jest.fn();
      this.abort = jest.fn();
      microphone = this;
    }
  }
  Recognition.available = jest.fn().mockResolvedValue(availability);
  const localVoice = { lang: 'hi-IN', localService: true };
  const synthesis = { getVoices: () => [localVoice], speak: jest.fn(), cancel: jest.fn() };
  const previous = new Map();
  const features = {
    SpeechRecognition: Recognition,
    speechSynthesis: synthesis,
    SpeechSynthesisUtterance: class Utterance { constructor(text) { this.text = text; } },
  };
  for (const [name, value] of Object.entries(features)) {
    previous.set(name, Object.getOwnPropertyDescriptor(window, name));
    Object.defineProperty(window, name, { configurable: true, value });
  }
  return {
    get microphone() { return microphone; },
    synthesis,
    localVoice,
    restore() {
      document.querySelector('agri-site-guide')?.remove();
      for (const [name, descriptor] of previous) {
        if (descriptor) Object.defineProperty(window, name, descriptor);
        else delete window[name];
      }
    },
  };
}

test('dictation fills an editable draft and read-aloud uses an installed voice', async () => {
  const originalFetch = global.fetch;
  const speech = mockVoice('available');
  const reply = 'रिपोर्ट के लिए सेंसर मॉनिटरिंग खोलें।';
  const api = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ csrf: 'test-csrf' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ response: reply, navigate: false }) });
  global.fetch = api;

  try {
    const guide = mountGuide();
    guide.querySelector('details').open = true;
    fireEvent.change(screen.getByLabelText('Voice language'), { target: { value: 'hi-IN' } });
    fireEvent.click(screen.getByRole('button', { name: 'Dictate' }));
    await screen.findByRole('button', { name: 'Stop microphone' });
    expect(speech.microphone.processLocally).toBe(true);
    expect(speech.microphone.lang).toBe('hi-IN');
    speech.microphone.onresult({ results: [[{ transcript: 'सेंसर रिपोर्ट कहाँ हैं?' }]] });
    speech.microphone.onend();

    const input = screen.getByRole('textbox', { name: 'Ask about AgriConnect' });
    expect(input).toHaveValue('सेंसर रिपोर्ट कहाँ हैं?');
    expect(api).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Read aloud' }));
    expect(speech.synthesis.speak).toHaveBeenCalledWith(expect.objectContaining({ text: reply, voice: speech.localVoice }));
    fireEvent.click(screen.getByRole('button', { name: 'Close assistant' }));
    expect(speech.synthesis.cancel).toHaveBeenCalledTimes(1);
  } finally {
    speech.restore();
    global.fetch = originalFetch;
  }
});

test('browser speech needs opt-in when on-device recognition is unavailable', async () => {
  const originalFetch = global.fetch;
  const speech = mockVoice('unavailable');
  global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => ({ csrf: 'test-csrf' }) });

  try {
    const guide = mountGuide();
    fireEvent.click(screen.getByRole('button', { name: 'Dictate' }));
    await screen.findByText(/On-device speech is unavailable/);
    expect(speech.microphone.start).not.toHaveBeenCalled();

    guide.querySelector('details').open = true;
    fireEvent.click(screen.getByRole('checkbox', { name: /Allow browser speech service/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Dictate' }));
    await screen.findByRole('button', { name: 'Stop microphone' });
    expect(speech.microphone.start).toHaveBeenCalledTimes(1);
    expect(speech.microphone.processLocally).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Close assistant' }));
    expect(speech.microphone.abort).toHaveBeenCalledTimes(1);
  } finally {
    speech.restore();
    global.fetch = originalFetch;
  }
});
