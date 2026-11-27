import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import '@testing-library/jest-dom';
import FarmerDashboard from './FarmerDashboard';

jest.mock('chart.js/auto', () => class TestChart { destroy() {} });

const response = data => Promise.resolve({ ok: true, status: 200, json: async () => data });

test('a farmer can request both reports and keep their price result when switching tools', async () => {
  const originalFetch = global.fetch;
  const source = { id: 'chickpea', title: 'TNAU · Bengal gram production', text: 'Choose well-drained soil.' };
  const farmFetch = jest.fn()
    .mockImplementationOnce(() => response({ csrf: 'farm-token', today: '2026-11-24' }))
    .mockImplementationOnce(() => response({
      market: { commodity: 'Onion', market: 'Lasalgaon', state: 'Maharashtra' },
      summary: { latest_price: 2200, latest_date: '2026-11-23' },
      forecast: { low: 2200, estimate: 2350, high: 2500 },
      target_date: '2026-12-01', ready: true, feed: 'refreshed',
      history: [{ date: '2026-11-23', modal_price: 2200, arrivals_tonnes: 20, traded_tonnes: 15 }],
      sources: [{ id: 'market-data', title: 'Market observations', text: 'Observed mandi prices.' }],
      signals: { buyer_demand: 'rising' },
      models: ['local', 'gemini'].map(provider => ({ provider, status: 'used', result: {
        estimate: 2350, reasoning: 'Prices rose.', uncertainty: 'Volume is limited.', sources: ['market-data'],
      } })),
    }))
    .mockImplementationOnce(() => response({
      location: 'Pune', planting_date: '2026-11-24', soil: 'loam',
      weather: { place: 'Pune', from: '2026-11-24', to: '2026-11-30', rainfall: 2 },
      sources: [source], models: [{ provider: 'local', status: 'used', result: { caveat: 'Check the local season.' } },
        { provider: 'gemini', status: 'unconfigured' }],
      suggestions: [{ crop: 'Chickpea', reviews: [{ provider: 'local', why: 'Suitable for well-drained soil.',
        risk: 'Dry soil', next_step: 'Check sowing moisture', sources: ['chickpea'] }] }],
    }));
  global.fetch = farmFetch;

  try {
    render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><FarmerDashboard /></MemoryRouter>);
    const forecast = await screen.findByRole('button', { name: 'Forecast price' });
    await waitFor(() => expect(forecast).toBeEnabled());
    for (const [field, value] of [['Crop or commodity', 'Onion'], ['State', 'Maharashtra'], ['District', 'Nashik'], ['Mandi', 'Lasalgaon']]) {
      fireEvent.change(screen.getByLabelText(field, { exact: true }), { target: { value } });
    }
    fireEvent.change(screen.getByLabelText('Buyer demand you’ve observed'), { target: { value: 'rising' } });
    fireEvent.click(forecast);
    expect(await screen.findByText('Hybrid AI result')).toBeVisible();
    expect(screen.getByText('₹2,350', { exact: true })).toBeVisible();
    expect(JSON.parse(farmFetch.mock.calls[1][1].body)).toMatchObject({ horizon: 7, buyer_demand: 'rising' });
    expect(farmFetch.mock.calls[1][1].headers['X-Farm-Decision-CSRF']).toBe('farm-token');

    fireEvent.change(screen.getByRole('combobox', { name: 'Dashboard tool' }), { target: { value: 'crop' } });
    fireEvent.change(screen.getByLabelText('Nearest town and state, or PIN code'), { target: { value: 'Pune' } });
    fireEvent.change(screen.getByLabelText('Soil type'), { target: { value: 'loam' } });
    fireEvent.change(screen.getByLabelText(/Soil pH/), { target: { value: '6.5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Get crop suggestions' }));
    expect(await screen.findByRole('heading', { name: 'Chickpea' })).toBeVisible();
    expect(screen.getByText('Gemini · Setup required')).toBeVisible();
    expect(JSON.parse(farmFetch.mock.calls[2][1].body)).toMatchObject({ soil_ph: 6.5, planting_date: '2026-11-24' });

    fireEvent.change(screen.getByRole('combobox', { name: 'Dashboard tool' }), { target: { value: 'price' } });
    expect(screen.getByText('Hybrid AI result')).toBeVisible();
    expect(screen.getByLabelText('Mandi', { exact: true })).toHaveValue('Lasalgaon');
    expect(farmFetch).toHaveBeenCalledTimes(3);
  } finally {
    global.fetch = originalFetch;
  }
});

test('scheme research uploads documents with the profile and shows linked evidence', async () => {
  const originalFetch = global.fetch;
  const government = 'https://pmfby.gov.in/';
  const farmFetch = jest.fn()
    .mockImplementationOnce(() => response({ csrf: 'farm-token', today: '2026-11-24', schemes: {
      states: ['Odisha'], goals: [['any', 'Find relevant schemes'], ['insurance', 'Crop insurance']],
      roles: [['unknown', 'Prefer not to say'], ['tenant', 'Tenant or sharecropper']],
      land_bands: [['unknown', 'Prefer not to say']], age_bands: [['unknown', 'Prefer not to say']],
      max_documents: 3, max_pdf_pages: 25,
    } }))
    .mockImplementationOnce(() => response({
      reviewed_on: '2026-11-24', directory_url: 'https://www.myscheme.gov.in/',
      documents: [{ number: 1, status: 'read' }],
      document_sources: [{ id: 'document-1-1-1', title: 'Document 1 · Page 1 · Passage 1' }],
      models: [{ provider: 'local', status: 'used' }, { provider: 'gemini', status: 'unconfigured' }],
      results: [{ scheme: { id: 'pmfby', title: 'PMFBY', url: government, action_url: government,
        benefit: 'Crop insurance', criteria: 'Check the district notification.', action: 'Open Farmer Corner.' },
      assessments: [{ provider: 'local', fit: 'needs-verification', reason: 'Check the tenancy evidence.',
        verify: 'Verify that your crop is notified.', sources: ['pmfby', 'document-1-1-1'] }] }],
    }));
  global.fetch = farmFetch;

  try {
    render(<MemoryRouter initialEntries={['/farmer-dashboard?tool=schemes']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <FarmerDashboard />
    </MemoryRouter>);
    const input = await screen.findByLabelText(/Supporting documents/);
    const file = new File(['Example tenant record'], 'lease.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText('What support do you need?'), { target: { value: 'insurance' } });
    expect(screen.getByRole('button', { name: 'Clear selected files' })).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Research schemes' }));

    expect(await screen.findByRole('heading', { name: 'PMFBY' })).toBeVisible();
    expect(screen.getByText('Document 1 · Page 1 · Passage 1')).toBeVisible();
    expect(screen.getByRole('link', { name: 'Official criteria' })).toHaveAttribute('href', government);
    const [endpoint, options] = farmFetch.mock.calls[1];
    expect(endpoint).toBe('/api/farmer-dashboard/government-schemes');
    expect(options.headers).toEqual({ 'X-Farm-Decision-CSRF': 'farm-token' });
    expect(options.body).toBeInstanceOf(FormData);
    expect(options.body.get('goal')).toBe('insurance');
  } finally {
    global.fetch = originalFetch;
  }
});
