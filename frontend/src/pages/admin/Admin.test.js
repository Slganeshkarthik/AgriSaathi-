import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import axios from 'axios';
import Admin from './Admin';

jest.mock('axios', () => ({
  get: jest.fn(),
  post: jest.fn(),
}));

afterEach(() => jest.restoreAllMocks());

test('filters admin orders and updates the counters after a status change', async () => {
  axios.get.mockResolvedValue({ data: { orders: [
    { id: 1, order_number: 'A001', pincode: '560001', status: 'pending' },
    { id: 2, order_number: 'B002', pincode: '600001', status: 'completed' },
  ] } });
  axios.post.mockResolvedValue({ data: { success: true } });
  jest.spyOn(window, 'alert').mockImplementation(() => {});
  const stat = label => screen.getByText(label).previousElementSibling;

  render(<Admin />);
  await screen.findByText('#A001');
  expect(stat('Total Orders')).toHaveTextContent('2');

  fireEvent.change(screen.getByRole('combobox'), { target: { value: '560001' } });
  expect(screen.queryByText('#B002')).not.toBeInTheDocument();
  expect(stat('Total Orders')).toHaveTextContent('1');
  expect(stat('Pending Orders')).toHaveTextContent('1');

  fireEvent.click(screen.getByRole('button', { name: /complete/i }));
  await waitFor(() => expect(stat('Pending Orders')).toHaveTextContent('0'));
  expect(stat('Completed Orders')).toHaveTextContent('1');
  expect(axios.post).toHaveBeenCalledWith('/api/update-order-status', { order_id: 1, status: 'completed' });
});
