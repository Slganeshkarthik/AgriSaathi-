import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';
import { useCart } from '../../context/CartContext';
import useFarmVoice from './useFarmVoice';
import './FarmAssistant.css';

const EXAMPLES = [
  ['Find products', 'Find tomatoes in the marketplace'],
  ['Review my cart', 'Show my cart'],
  ['Summarize sensors', 'Summarize my sensor readings and faults for the last week'],
];
const price = value => new Intl.NumberFormat(undefined, { style: 'currency', currency: 'INR' }).format(value);
const date = epoch => new Date(epoch * 1000).toISOString().slice(0, 16).replace('T', ' ');
const tokens = text => String(text).toLowerCase().match(/[\p{L}\p{N}]+/gu)?.map(word =>
  word.endsWith('oes') || word.endsWith('ches') ? word.slice(0, -2) : word.replace(/s$/, '')) || [];

async function request(path, options) {
  const response = await fetch(`/api/assistant${path}`, { credentials: 'same-origin', ...options });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) throw new Error(result?.message || 'Could not reach the assistant.');
  return result;
}

function Go({ to, children }) {
  const legacy = document.querySelector('meta[name="agriconnect-entry"]')?.content === 'flask';
  const target = { '/cart': '/cart.html', '/checkout': '/checkout', '/iot?section=reports': '/iot?section=reports' };
  return legacy ? <a href={target[to]}>{children}</a> : <Link to={to}>{children}</Link>;
}
Go.propTypes = { to: PropTypes.string.isRequired, children: PropTypes.node.isRequired };

function SensorSummary({ summary }) {
  if (!summary.sensors?.length) return null;
  return (
    <section className="farm-ai-data" aria-label="Sensor report data">
      <p>{date(summary.start)} to {date(summary.end)} UTC. Statistics use reliable readings.</p>
      {summary.truncated && <p>Showing 20 sensors. Ask for a sensor or device name to narrow the report.</p>}
      <div className="farm-ai-table" tabIndex={0}>
        <table>
          <thead><tr>{['Sensor', 'Mean', 'Min–max', 'Reliable', 'Suspicious', 'Unavailable'].map(title => (
            <th key={title} scope="col">{title}</th>
          ))}</tr></thead>
          <tbody>{summary.sensors.map(sensor => (
            <tr key={sensor.id}>
              <th scope="row">{sensor.name}<small>{sensor.device}</small></th>
              <td>{sensor.mean == null ? '—' : `${sensor.mean} ${sensor.unit}`}</td>
              <td>{sensor.minimum == null ? '—' : `${sensor.minimum}–${sensor.maximum} ${sensor.unit}`}</td>
              <td>{sensor.reliable}</td><td>{sensor.suspicious}</td><td>{sensor.unavailable}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {summary.sensors.some(sensor => sensor.faults.length > 0) && (
        <details>
          <summary>Recent fault explanations</summary>
          <ul>{summary.sensors.flatMap(sensor => sensor.faults.map(fault => (
            <li key={`${sensor.id}-${fault.observed_at}-${fault.code}`}>
              {sensor.name} · {fault.status} · {fault.detail}
            </li>
          )))}</ul>
        </details>
      )}
      <Go to="/iot?section=reports">Open report downloads</Go>
    </section>
  );
}
SensorSummary.propTypes = { summary: PropTypes.shape({
  start: PropTypes.number, end: PropTypes.number, sensors: PropTypes.arrayOf(PropTypes.object),
  truncated: PropTypes.bool,
}).isRequired };

function Shopping({ groups, kind }) {
  const { cart, addToCart, updateQuantity, removeFromCart } = useCart();
  const [applied, setApplied] = useState({});

  function change(product, quantity, key) {
    if (kind === 'remove') removeFromCart(product.id);
    else if (kind === 'quantity') updateQuantity(product.id, quantity);
    else addToCart(product, quantity);
    setApplied(previous => ({ ...previous, [key]: true }));
  }

  return (
    <div className="farm-ai-data">
      {groups.map((group, index) => {
        const quantity = kind === 'search' ? 1 : group.quantity;
        const products = ['remove', 'quantity'].includes(kind) ? cart.filter(item =>
          tokens(group.query).length && tokens(group.query).every(word => tokens(item.name).includes(word)))
          : group.products;
        return (
          <section key={`${group.query}-${index}`}>
            <h3>{group.query}</h3>
            {group.error && <p role="status">{group.error}</p>}
            {!group.error && !products.length && <p>No matching items {['remove', 'quantity'].includes(kind)
              ? 'in your cart' : 'in the marketplace'}.</p>}
            {products.map(product => {
              const key = `${index}-${product.id}`;
              const existing = cart.find(item => String(item.id) === String(product.id));
              const remaining = product.stock == null ? Infinity
                : product.stock - (kind === 'quantity' ? 0 : existing?.quantity || 0);
              const canAdd = kind === 'remove' || quantity <= remaining;
              const label = kind === 'remove' ? 'Remove' : kind === 'quantity'
                ? `Set quantity to ${quantity}` : `Add ${quantity} to cart`;
              return (
                <div className="farm-ai-product" key={key}>
                  <div><strong>{product.name}</strong><small>{price(product.price)} / {product.unit}</small></div>
                  <button type="button" disabled={!canAdd || applied[key]} onClick={() => change(product, quantity, key)}>
                    {applied[key] ? 'Updated' : canAdd ? label : 'Insufficient stock'}
                  </button>
                </div>
              );
            })}
          </section>
        );
      })}
      <Go to="/cart">View cart</Go>
    </div>
  );
}
Shopping.propTypes = { groups: PropTypes.arrayOf(PropTypes.object).isRequired, kind: PropTypes.string.isRequired };

function CartReview({ checkout }) {
  const { cart, cartTotal } = useCart();
  return (
    <div className="farm-ai-data">
      {cart.length ? (
        <>
          <ul>{cart.map(item => <li key={item.id}>{item.quantity} × {item.name}</li>)}</ul>
          <p><strong>Total {price(cartTotal)}</strong></p>
          <Go to={checkout ? '/checkout' : '/cart'}>{checkout ? 'Review checkout' : 'Open cart'}</Go>
        </>
      ) : <p>Your cart is empty. Ask the assistant to find a product.</p>}
    </div>
  );
}
CartReview.propTypes = { checkout: PropTypes.bool.isRequired };

function messageHistory(thread) {
  return thread.slice(-6).map(({ role, content, groups }) => {
    const names = groups?.flatMap(group => group.products.map(product => product.name)).join(', ');
    return { role, content: `${content}${names ? ` Matches: ${names}` : ''}`.slice(0, 600) };
  });
}

export default function FarmAssistant() {
  const [session, setSession] = useState(null);
  const [thread, setThread] = useState([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sessionError, setSessionError] = useState('');
  const [reload, setReload] = useState(0);
  const messages = useRef(null);
  const voice = useFarmVoice(text => setDraft(text.slice(0, session?.max_prompt || 3000)));

  useEffect(() => {
    const controller = new AbortController();
    request('/session', { signal: controller.signal }).then(setSession).catch(err => {
      if (!controller.signal.aborted) setSessionError(err.message);
    });
    return () => controller.abort();
  }, [reload]);

  useEffect(() => {
    if (messages.current) messages.current.scrollTop = messages.current.scrollHeight;
  }, [thread, busy]);

  async function send() {
    const message = draft.trim();
    if (!session || !message || busy) return;
    setError('');
    setBusy(true);
    try {
      const result = await request('/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Assistant-CSRF': session.csrf },
        body: JSON.stringify({ message, history: messageHistory(thread) }),
      });
      setThread(previous => [...previous,
        { role: 'user', content: message },
        { ...result, role: 'assistant', content: result.response }]);
      setDraft('');
    } catch (err) {
      setError(err.message === 'Failed to fetch' ? 'Network error. Check the Flask server and retry.' : err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="farm-ai-page">
      <div className="farm-ai-shell">
        <header className="farm-ai-heading">
          <div><h1>Farm Assistant</h1><p>Shop the marketplace and understand your sensor reports by text or voice.</p></div>
          <Go to="/cart">View cart</Go>
        </header>
        <section className="farm-ai-panel" aria-label="Farm assistant conversation">
          <div className="farm-ai-thread" ref={messages} role="log" aria-live="polite" aria-label="Conversation">
            {!thread.length && (
              <div className="farm-ai-welcome">
                <h2>What can I help with?</h2>
                <div className="farm-ai-examples">
                  {EXAMPLES.map(([label, prompt]) => (
                    <button type="button" disabled={busy} key={label} onClick={() => setDraft(prompt)}>{label}</button>
                  ))}
                </div>
              </div>
            )}
            {thread.map((entry, index) => (
              <article className={`farm-ai-message ${entry.role}`} key={index}>
                <small>{entry.role === 'user' ? 'You' : 'Assistant'}</small>
                <p>{entry.content}</p>
                {entry.summary && <SensorSummary summary={entry.summary} />}
                {entry.groups?.length > 0 && <Shopping groups={entry.groups} kind={entry.kind} />}
                {['cart', 'checkout'].includes(entry.kind) && <CartReview checkout={entry.kind === 'checkout'} />}
                {entry.kind === 'reports' && <Go to="/iot?section=reports">Open report downloads</Go>}
                {entry.role === 'assistant' && voice.canSpeak && (
                  <button className="farm-ai-read" type="button" onClick={() => voice.speak(entry.content)}>Read aloud</button>
                )}
              </article>
            ))}
            {busy && <p className="farm-ai-notice" role="status">Working on your request…</p>}
          </div>
          <form className="farm-ai-composer" onSubmit={event => { event.preventDefault(); send(); }}>
            <div className="farm-ai-voice">
              {voice.supported ? (
                <>
                  <button type="button" className="farm-ai-dictate" onClick={voice.start} disabled={voice.checking || busy}>
                    {voice.listening ? 'Stop microphone' : 'Dictate'}
                  </button>
                  <label>Voice language
                    <select value={voice.language} onChange={event => voice.changeLanguage(event.target.value)}
                      disabled={voice.listening || voice.checking}>
                      {voice.languages.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                  {voice.installable && <button type="button" onClick={voice.install} disabled={voice.checking}>
                    Install speech language
                  </button>}
                  <label className="farm-ai-online">
                    <input type="checkbox" checked={voice.online} disabled={voice.listening || voice.checking}
                      onChange={event => voice.setOnline(event.target.checked)} />
                    Allow browser speech service (may send audio online)
                  </label>
                </>
              ) : <span>Voice input is unavailable in this browser. You can type your request.</span>}
            </div>
            {voice.notice && <p className="farm-ai-notice" role="status">{voice.notice}</p>}
            {(error || sessionError) && <p className="farm-ai-error" role="alert">
              {error || sessionError}
              {sessionError && <button type="button" onClick={() => {
                setSessionError('');
                setReload(value => value + 1);
              }}>Retry</button>}
            </p>}
            <label htmlFor="farm-ai-message">Your message</label>
            <div className="farm-ai-input">
              <textarea id="farm-ai-message" rows={2} value={draft} disabled={busy}
                maxLength={session?.max_prompt || 3000} onChange={event => setDraft(event.target.value)}
                placeholder="Try: Add two packets of tomato seeds" />
              <button className="farm-ai-send" type="submit" disabled={!session || busy || voice.listening || !draft.trim()}>
                {busy ? 'Sending…' : 'Send'}
              </button>
            </div>
          </form>
        </section>
      </div>
    </main>
  );
}
