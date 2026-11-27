import React, { Suspense, lazy } from 'react';
import PropTypes from 'prop-types';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import './App.css';

// Components
import AppTopbar from './components/AppTopbar';
import ErrorBoundary from './components/ErrorBoundary';
import { CartProvider } from './context/CartContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import { API_ENDPOINTS } from './config/constants';

// Lazy load pages for better performance
const Home = lazy(() => import('./pages/storefront/Home'));
const FarmProducts = lazy(() => import('./pages/storefront/FarmProducts'));
const FastDelivery = lazy(() => import('./pages/storefront/FastDelivery'));
const Cart = lazy(() => import('./pages/checkout/Cart'));
const Checkout = lazy(() => import('./pages/checkout/Checkout'));
const Profile = lazy(() => import('./pages/accounts/Profile'));
const Login = lazy(() => import('./pages/accounts/Login'));
const Signup = lazy(() => import('./pages/accounts/Signup'));
const Admin = lazy(() => import('./pages/admin/Admin'));
const SensorDashboard = lazy(() => import('./pages/iot/SensorDashboard'));
const FarmAssistant = lazy(() => import('./pages/assistant/FarmAssistant'));
const FarmerDashboard = lazy(() => import('./pages/decisions/FarmerDashboard'));

// Loading component
const LoadingSpinner = () => (
  <div className="loading-spinner" role="status" aria-live="polite">
    <div className="spinner"></div>
    <p>Loading...</p>
  </div>
);

function PrivateRoute({ children, returnTo, farmerOnly }) {
  const { user, loading } = useAuth();
  const { search } = useLocation();
  
  if (loading) {
    return <LoadingSpinner />;
  }
  
  if (!user) {
    return <Navigate to="/login" state={returnTo ? { returnTo: returnTo + search } : undefined} replace />;
  }
  if (farmerOnly && user.login_type?.toLowerCase() !== 'farmer') {
    return <main className="container"><h1>Farmer Dashboard</h1><p>This dashboard is available to registered farmers.</p></main>;
  }
  return children;
}

PrivateRoute.propTypes = {
  children: PropTypes.node.isRequired,
  returnTo: PropTypes.string,
  farmerOnly: PropTypes.bool,
};

function AdminRoute({ children }) {
  const { user, loading } = useAuth();
  
  if (loading) {
    return <LoadingSpinner />;
  }
  
  return user && user.username === 'admin' ? children : <Navigate to="/" replace />;
}

function AppContent() {
  const { user } = useAuth();
  return (
    <div className="App">
      <AppTopbar />
      <Suspense fallback={<LoadingSpinner />}>
        <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/farmers" element={<FarmProducts />} />
        <Route path="/30-min" element={<FastDelivery />} />
        <Route path="/cart" element={<Cart />} />
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/iot" element={<PrivateRoute returnTo="/iot"><SensorDashboard /></PrivateRoute>} />
        <Route path="/assistant" element={<PrivateRoute returnTo="/assistant"><FarmAssistant /></PrivateRoute>} />
        <Route path="/farmer-dashboard" element={<PrivateRoute returnTo="/farmer-dashboard" farmerOnly><FarmerDashboard /></PrivateRoute>} />
        <Route 
          path="/checkout" 
          element={
            <PrivateRoute>
              <Checkout />
            </PrivateRoute>
          } 
        />
        <Route 
          path="/profile" 
          element={
            <PrivateRoute>
              <Profile />
            </PrivateRoute>
          } 
        />
        <Route 
          path="/admin" 
          element={
            <AdminRoute>
              <Admin />
            </AdminRoute>
          } 
        />
        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
      <agri-site-guide
        key={user?.username || ''}
        data-backend-origin={new URL(API_ENDPOINTS.ME, window.location.origin).origin}
        data-mode={document.querySelector('meta[name="agriconnect-entry"]')?.content === 'flask' ? 'flask' : 'react'}
      />
    </div>
  );
}

function App() {
  return (
    <ErrorBoundary>
      <Router>
        <AuthProvider>
          <CartProvider>
            <AppContent />
          </CartProvider>
        </AuthProvider>
      </Router>
    </ErrorBoundary>
  );
}

export default App;
