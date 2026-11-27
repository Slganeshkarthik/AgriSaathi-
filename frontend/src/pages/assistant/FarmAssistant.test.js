import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { CartProvider } from '../../context/CartContext';
import FarmAssistant from './FarmAssistant';
import '../../../public/site-guide/speech.js';

const reply = body => Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
const oldFetch = global.fetch;
const oldRecognition = window.SpeechRecognition;

function openAssistant() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CartProvider><FarmAssistant /></CartProvider>
    </MemoryRouter>
  );
}

beforeEach(() => {
  localStorage.clear();
  global.fetch = jest.fn().mockImplementationOnce(() => reply({ csrf: 'session-test', max_prompt: 3000 }));
});

afterEach(() => {
  global.fetch = oldFetch;
  window.SpeechRecognition = oldRecognition;
});

test('shows a verified catalog proposal and changes the existing cart only after a click', async () => {
  global.fetch.mockImplementationOnce(() => reply({
    kind: 'add', response: 'Review the matching items below.',
    groups: [{ query: 'tomatoes', quantity: 2, products: [{ id: 42, name: 'Tomato', price: 40, unit: 'kg' }] }],
  }));
  openAssistant();
  fireEvent.change(screen.getByLabelText('Your message'), { target: { value: 'Add two tomatoes' } });
  const send = screen.getByRole('button', { name: 'Send' });
  await waitFor(() => expect(send).toBeEnabled());
  fireEvent.click(send);
  const confirm = await screen.findByRole('button', { name: 'Add 2 to cart' });
  expect(JSON.parse(localStorage.getItem('cart'))).toEqual([]);
  fireEvent.click(confirm);
  expect(await screen.findByRole('button', { name: 'Updated' })).toBeDisabled();
  expect(JSON.parse(localStorage.getItem('cart'))[0]).toMatchObject({ id: 42, qty: 2, quantity: 2 });
  expect(global.fetch.mock.calls[1][1].headers).toMatchObject({ 'X-Assistant-CSRF': 'session-test' });
  expect(global.fetch.mock.calls[1][1].headers.Authorization).toBeUndefined();
});

test('dictates into the composer and displays sensor-backed results after submission', async () => {
  class RecognitionMock {
    static available() { return Promise.resolve('available'); }
    processLocally = false;
    start() {
      expect(this.processLocally).toBe(true);
      window.setTimeout(() => {
        this.onresult({ results: [[{ transcript: 'Summarize my last week of sensors' }]] });
        this.onend();
      }, 0);
    }
  }
  window.SpeechRecognition = RecognitionMock;
  global.fetch.mockImplementationOnce(() => reply({
    kind: 'sensors', response: 'The mean was 27 degrees.',
    summary: { start: 1000, end: 2000, sensors: [{
      id: 1, name: 'Canopy temperature', device: 'Greenhouse', unit: '°C',
      mean: 27, minimum: 26, maximum: 28, reliable: 2, suspicious: 0, unavailable: 0, faults: [],
    }] },
  }));
  openAssistant();
  fireEvent.click(screen.getByRole('button', { name: 'Dictate' }));
  await waitFor(() => expect(screen.getByLabelText('Your message')).toHaveValue('Summarize my last week of sensors'));
  const send = screen.getByRole('button', { name: 'Send' });
  await waitFor(() => expect(send).toBeEnabled());
  fireEvent.click(send);
  expect(await screen.findByText('27 °C')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Open report downloads' })).toHaveAttribute('href', '/iot?section=reports');
});
