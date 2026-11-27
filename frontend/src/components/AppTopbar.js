import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import ServiceSidebar from './ServiceSidebar';
import './AppTopbar.css';

export default function AppTopbar() {
  const { user, loading, logout } = useAuth();
  const { cartCount } = useCart();
  const navigate = useNavigate();
  const flask = document.querySelector('meta[name="agriconnect-entry"]')?.content === 'flask';
  const brand = <><span aria-hidden="true">🌾</span>AgriConnect</>;

  return (
    <header className="app-topbar">
      <div className="app-topbar-inner">
        <div className="agri-header-start">
          <ServiceSidebar />
          {flask ? <a href="/" className="app-topbar-brand">{brand}</a> : <Link to="/" className="app-topbar-brand">{brand}</Link>}
        </div>
        <div className="app-topbar-actions">
          {flask ? (
            <>
              <a href="/assistant">Farm Assistant</a>
              {user?.login_type?.toLowerCase() === 'farmer' && <a href="/farmer-dashboard">Farmer Dashboard</a>}
              <a href="/profile.html">My profile</a>
            </>
          ) : (
            <>
              <Link to="/cart">Cart{cartCount > 0 && <span className="app-topbar-count">{cartCount}</span>}</Link>
              {!loading && (user ? (
                <>
                  <Link to="/profile">{user.name || user.username}</Link>
                  <button type="button" onClick={() => logout().then(() => navigate('/'))}>Logout</button>
                </>
              ) : <Link to="/login">Login</Link>)}
            </>
          )}
        </div>
      </div>
    </header>
  );
}
