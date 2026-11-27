import { useEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { API_ENDPOINTS } from '../config/constants';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';

const DASHBOARDS = new Set(['/iot', '/assistant', '/farmer-dashboard']);
const REACT_PAGES = new Set(['/', '/farmers', '/30-min', '/cart', '/profile', '/login', '/signup', '/admin']);

export default function ServiceSidebar() {
  const sidebar = useRef(null);
  const navigate = useNavigate();
  const location = useLocation();
  const { user, loading, logout } = useAuth();
  const { cartCount } = useCart();
  const flask = document.querySelector('meta[name="agriconnect-entry"]')?.content === 'flask';
  const role = user?.username === 'admin' ? 'admin' : user?.login_type?.toLowerCase() === 'farmer' ? 'farmer' : user ? 'customer' : 'guest';

  useEffect(() => {
    const node = sidebar.current;
    function follow(event) {
      const { path, action } = event.detail;
      if (!flask && action === 'logout') {
        event.preventDefault();
        logout().then(() => navigate('/'));
        return;
      }
      const pathname = new URL(path, window.location.origin).pathname;
      if (DASHBOARDS.has(pathname) || (!flask && REACT_PAGES.has(pathname))) {
        event.preventDefault();
        navigate(path);
      }
    }
    node.addEventListener('agri-service-navigate', follow);
    return () => node.removeEventListener('agri-service-navigate', follow);
  }, [flask, logout, navigate]);

  return (
    <agri-service-sidebar
      ref={sidebar}
      data-role={loading ? 'loading' : role}
      data-mode={flask ? 'flask' : 'react'}
      data-location={`${location.pathname}${location.search}${location.hash}`}
      data-backend-origin={new URL(API_ENDPOINTS.ME, window.location.origin).origin}
      data-cart-count={cartCount}
    />
  );
}
