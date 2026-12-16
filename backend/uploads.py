"""Image upload helper (Cloudinary) with type / size validation."""
import base64
import binascii
import os

import cloudinary.uploader

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'heic', 'heif'}
ALLOWED_MIME_PREFIX = 'image/'
MAX_BYTES = 10 * 1024 * 1024


class UploadError(Exception):
    pass


def _check_magic(head):
    sigs = (b'\x89PNG', b'\xff\xd8\xff', b'GIF8', b'RIFF')
    if head.startswith(sigs):
        return True
    return b'ftyp' in head[:16]  # HEIC / HEIF


def cloudinary_configured():
    return bool(os.environ.get('CLOUDINARY_URL'))


def upload_image(file, folder, public_id, overwrite=False):
    """Validate and upload a werkzeug FileStorage. Returns the secure URL."""
    if file is None or not file.filename:
        raise UploadError('No file selected')
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in ALLOWED_EXTENSIONS or not (file.mimetype or '').startswith(ALLOWED_MIME_PREFIX):
        raise UploadError('Only image files (PNG, JPG, GIF, WEBP, HEIC) are allowed')
    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise UploadError('Image is too large (max 10 MB)')
    if not _check_magic(data[:32]):
        raise UploadError('File is not a valid image')
    return _upload_bytes(data, folder, public_id, overwrite)


def upload_data_url(data_url, folder, public_id):
    """Upload a base64 data URL (e.g. canvas.toDataURL())."""
    if not data_url:
        raise UploadError('No image data')
    payload = data_url.split(',', 1)[1] if ',' in data_url else data_url
    if len(payload) > MAX_BYTES * 4 // 3 + 4:
        raise UploadError('Image is too large')
    try:
        data = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise UploadError('Invalid image data')
    if not _check_magic(data[:32]):
        raise UploadError('File is not a valid image')
    return _upload_bytes(data, folder, public_id, True)


def _upload_bytes(data, folder, public_id, overwrite):
    if not cloudinary_configured():
        raise UploadError('Image storage is not configured on the server (CLOUDINARY_URL)')
    try:
        res = cloudinary.uploader.upload(data, folder=folder, public_id=public_id,
                                         overwrite=overwrite, resource_type='image')
    except Exception as e:  # network / credentials
        raise UploadError(f'Upload failed: {e.__class__.__name__}')
    return res['secure_url']
