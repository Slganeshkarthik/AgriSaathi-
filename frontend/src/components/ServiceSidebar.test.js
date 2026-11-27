import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import '@testing-library/jest-dom';
import '../../public/service-sidebar/sidebar.js';
import AppTopbar from './AppTopbar';

jest.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: null, loading: false }) }));
jest.mock('../context/CartContext', () => ({ useCart: () => ({ cartCount: 0 }) }));

test('the React header contains the only service menu trigger', () => {
  render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><AppTopbar /></MemoryRouter>);
  const button = screen.getByRole('button', { name: 'Open services menu' });
  expect(screen.getByRole('banner')).toContainElement(button);
  expect(within(screen.getByRole('banner')).getByRole('link', { name: 'AgriConnect' })).toBeVisible();
});

test('the left menu toggles and exposes a categorized, role-aware link to the selected tool', () => {
  const sidebar = document.createElement('agri-service-sidebar');
  sidebar.dataset.role = 'farmer';
  sidebar.dataset.location = '/farmer-dashboard?tool=schemes';
  document.body.append(sidebar);
  const contents = within(sidebar);
  const button = contents.getByRole('button', { name: 'Open services menu' });
  const dialog = sidebar.querySelector('dialog');
  dialog.showModal = () => dialog.setAttribute('open', '');
  dialog.close = () => {
    dialog.removeAttribute('open');
    dialog.dispatchEvent(new Event('close'));
  };

  try {
    fireEvent.click(button);
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(contents.getByRole('heading', { name: 'Financial support' })).toBeVisible();
    const schemes = contents.getByRole('link', { name: 'Government schemes' });
    expect(schemes).toHaveAttribute('aria-current', 'page');
    expect(contents.queryByRole('link', { name: 'Admin panel' })).toBeNull();

    const navigation = jest.fn(event => event.preventDefault());
    sidebar.addEventListener('agri-service-navigate', navigation);
    fireEvent.click(schemes);
    expect(navigation.mock.calls[0][0].detail.path).toBe('/farmer-dashboard?tool=schemes');
    expect(dialog).not.toHaveAttribute('open');
    expect(button).toHaveFocus();

    sidebar.dataset.role = 'guest';
    fireEvent.click(button);
    expect(contents.queryByRole('link', { name: 'Government schemes' })).toBeNull();
    expect(contents.getByRole('link', { name: 'Sign in' })).toBeVisible();
    fireEvent.click(contents.getByRole('button', { name: 'Close services menu' }));
    expect(button).toHaveAttribute('aria-expanded', 'false');
  } finally {
    sidebar.remove();
  }
});
