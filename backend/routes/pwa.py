import os

from flask import Blueprint, render_template, send_from_directory

pwa_bp = Blueprint('pwa', __name__)

basedir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


@pwa_bp.route('/service-worker.js')
def serve_service_worker():
    from flask import current_app
    with open(os.path.join(basedir, 'static', 'service-worker.js'), encoding='utf-8') as f:
        body = f.read().replace('__ASSET_VERSION__', current_app.config.get('ASSET_VERSION', 'dev'))
    resp = current_app.response_class(body, mimetype='application/javascript')
    resp.headers['Cache-Control'] = 'no-cache'
    resp.headers['Service-Worker-Allowed'] = '/'
    return resp


@pwa_bp.route('/manifest.json')
def serve_manifest():
    return send_from_directory(os.path.join(basedir, 'static'), 'manifest.json',
                               mimetype='application/manifest+json')


@pwa_bp.route('/offline')
def offline_page():
    return render_template('offline.html')
