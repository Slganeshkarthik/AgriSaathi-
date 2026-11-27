"""HTTP routes for portal."""


import json

from flask import Blueprint, abort, current_app, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.exceptions import NotFound

from agriconnect.settings import PUBLIC_ASSETS, SERVICE_SIDEBAR, SITE_GUIDE_ASSETS, configured_path
from agriconnect.features.accounts.navigation import login_view
from agriconnect.features.accounts.repository import get_user_details


bp = Blueprint("portal", __name__)


@bp.get('/iot')
def iot_dashboard():
    return render_react_page('iot', 'IoT Monitoring')


@bp.get('/assistant')
def assistant_page():
    return render_react_page('assistant', 'Farm Assistant')


@bp.get('/service-sidebar/<any(sidebar.css,sidebar.js):filename>')
def service_sidebar_asset(filename):
    return send_from_directory(SERVICE_SIDEBAR, filename)


@bp.get('/theme.css')
def site_theme():
    return send_from_directory(PUBLIC_ASSETS, 'theme.css')


@bp.get('/site-guide/<any(guide.css,guide.js,speech.js):filename>')
def site_guide_asset(filename):
    return send_from_directory(SITE_GUIDE_ASSETS, filename)


@bp.get('/farmer-dashboard')
def farmer_dashboard():
    return render_react_page('farmer-dashboard', 'Farmer Dashboard', farmer_only=True)


def render_react_page(destination, title, farmer_only=False):
    user = get_user_details(session.get('username'))
    if session.get('is_admin') or not user:
        return redirect(url_for('accounts.login', next=destination, **login_view(destination, request.args)))
    if farmer_only and user['login_type'].lower() != 'farmer':
        abort(403, description='This dashboard is available to registered farmers.')
    manifest = configured_path("REACT_BUILD") / 'asset-manifest.json'
    try:
        entrypoints = json.loads(manifest.read_text(encoding='utf-8'))['entrypoints']
    except (OSError, ValueError, KeyError):
        entrypoints = []
    return (render_template('portal/react_page.html', title=title, entrypoints=entrypoints, user=user),
            200 if entrypoints else 503, {'Cache-Control': 'no-store'})


@bp.get('/static/<any(js,css,media):asset_dir>/<path:filename>')
def react_asset(asset_dir, filename):
    try:
        return current_app.send_static_file(f'{asset_dir}/{filename}')
    except NotFound:
        return send_from_directory(configured_path("REACT_BUILD") / 'static' / asset_dir, filename)
