import os
import math
import shutil
import uuid
import secrets
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_file, url_for, redirect
from werkzeug.utils import secure_filename
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from functools import wraps

app = Flask(__name__)
CORS(app)

# ── Config ───────────────────────────────────────────────
app.config['SECRET_KEY'] = 'change-this-secret-key-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///files.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024
app.config['ALLOWED_EXTENSIONS'] = {
    'txt', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 'doc', 'docx',
    'xls', 'xlsx', 'ppt', 'pptx', 'zip', 'rar', '7z', 'mp3',
    'mp4', 'avi', 'mov', 'mkv', 'js', 'html', 'css', 'py',
    'java', 'cpp', 'json', 'csv'
}
DEFAULT_STORAGE_LIMIT = 1 * 1024 * 1024 * 1024  # 1GB

db = SQLAlchemy(app)
bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login_page'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ── Models ───────────────────────────────────────────────

class User(UserMixin, db.Model):
    id             = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username       = db.Column(db.String(80), unique=True, nullable=False)
    email          = db.Column(db.String(120), unique=True, nullable=False)
    password_hash  = db.Column(db.String(255), nullable=False)
    is_admin       = db.Column(db.Boolean, default=False)
    storage_limit  = db.Column(db.BigInteger, default=DEFAULT_STORAGE_LIMIT)
    storage_used   = db.Column(db.BigInteger, default=0)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    files          = db.relationship('SharedFile', backref='owner', lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    def check_password(self, password):
        return bcrypt.check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id':            self.id,
            'username':      self.username,
            'email':         self.email,
            'is_admin':      self.is_admin,
            'storage_limit': self.storage_limit,
            'storage_used':  self.storage_used,
            'created_at':    self.created_at.isoformat()
        }


class SharedFile(db.Model):
    id            = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    original_name = db.Column(db.String(255), nullable=False)
    stored_name   = db.Column(db.String(255), nullable=False, unique=True)
    size          = db.Column(db.BigInteger, nullable=False)
    size_formatted= db.Column(db.String(20))
    uploaded_at   = db.Column(db.DateTime, default=datetime.utcnow)
    owner_id      = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    shares        = db.relationship('FileShare', backref='file', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id':            self.id,
            'original_name': self.original_name,
            'stored_name':   self.stored_name,
            'size':          self.size,
            'size_formatted':self.size_formatted,
            'uploaded_at':   self.uploaded_at.timestamp(),
            'date':          self.uploaded_at.strftime('%Y-%m-%d %H:%M'),
            'owner':         self.owner.username if self.owner else '',
            'download_url':  url_for('download_file', file_id=self.stored_name, _external=True)
        }


class FileShare(db.Model):
    id           = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    file_id      = db.Column(db.String(36), db.ForeignKey('shared_file.id'), nullable=False)
    shared_by    = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    shared_with  = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=True)
    share_token  = db.Column(db.String(64), unique=True, nullable=False)
    expires_at   = db.Column(db.DateTime, nullable=True)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    is_active    = db.Column(db.Boolean, default=True)


class ActivityLog(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=True)
    username   = db.Column(db.String(80), nullable=True)
    action     = db.Column(db.String(50), nullable=False)
    file_name  = db.Column(db.String(255), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    timestamp  = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id':         self.id,
            'username':   self.username or 'Unknown',
            'action':     self.action,
            'file_name':  self.file_name,
            'ip_address': self.ip_address,
            'timestamp':  self.timestamp.strftime('%Y-%m-%d %H:%M:%S')
        }


# ── Flask-Login user loader (fixed legacy warning) ───────
@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, user_id)  # SQLAlchemy 2.0 style


# ── Helpers ──────────────────────────────────────────────

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def format_file_size(bytes):
    if bytes == 0:
        return '0 B'
    k = 1024
    sizes = ['B', 'KB', 'MB', 'GB']
    i = int(math.floor(math.log(bytes) / math.log(k)))
    return f"{round(bytes / (k ** i), 1)} {sizes[i]}"

def log_action(action, file_name=None):
    entry = ActivityLog(
        user_id    = current_user.id if current_user.is_authenticated else None,
        username   = current_user.username if current_user.is_authenticated else None,
        action     = action,
        file_name  = file_name,
        ip_address = request.remote_addr
    )
    db.session.add(entry)

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            return jsonify({'error': 'Admin access required'}), 403
        return f(*args, **kwargs)
    return decorated


# ── Page routes ──────────────────────────────────────────

@app.route('/')
@login_required
def index():
    return render_template('index.html', user=current_user)

@app.route('/login')
def login_page():
    if current_user.is_authenticated:
        return redirect('/')
    return render_template('login.html')

@app.route('/admin')
@login_required
def admin_page():
    if not current_user.is_admin:
        return redirect('/')
    return render_template('admin.html')


# ── Auth API ─────────────────────────────────────────────

@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.get_json()
    if not data or not all(k in data for k in ['username', 'email', 'password']):
        return jsonify({'error': 'Missing fields'}), 400
    if User.query.filter_by(username=data['username']).first():
        return jsonify({'error': 'Username already taken'}), 400
    if User.query.filter_by(email=data['email']).first():
        return jsonify({'error': 'Email already registered'}), 400
    user = User(username=data['username'], email=data['email'])
    user.set_password(data['password'])
    db.session.add(user)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Account created successfully'})

@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json()
    user = User.query.filter_by(username=data.get('username')).first()
    if user and user.check_password(data.get('password', '')):
        login_user(user)
        log_action('login')
        db.session.commit()
        return jsonify({'success': True, 'user': user.to_dict()})
    return jsonify({'error': 'Invalid username or password'}), 401

@app.route('/api/auth/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return jsonify({'success': True})

@app.route('/api/auth/me', methods=['GET'])
@login_required
def me():
    return jsonify(current_user.to_dict())


# ── File API ─────────────────────────────────────────────

@app.route('/api/files', methods=['GET'])
@login_required
def get_files():
    own_files = SharedFile.query.filter_by(owner_id=current_user.id).all()
    shared_with_me = FileShare.query.filter_by(shared_with=current_user.id, is_active=True).all()
    shared_files = [s.file for s in shared_with_me if s.file]
    # Merge, deduplicate, sort
    seen = set()
    all_files = []
    for f in own_files + shared_files:
        if f.id not in seen:
            seen.add(f.id)
            all_files.append(f)
    all_files.sort(key=lambda x: x.uploaded_at, reverse=True)
    return jsonify([f.to_dict() for f in all_files])


@app.route('/api/upload', methods=['POST'])
@login_required
def upload_file():
    if 'files' not in request.files:
        return jsonify({'error': 'No files provided'}), 400

    files = request.files.getlist('files')
    new_file_objects = []  # collect model objects

    for file in files:
        if file and file.filename and allowed_file(file.filename):
            original_filename = secure_filename(file.filename)
            filename_parts    = os.path.splitext(original_filename)
            unique_filename   = f"{filename_parts[0]}_{str(uuid.uuid4())[:8]}{filename_parts[1]}"

            # Save to per-user folder
            user_folder = os.path.join(app.config['UPLOAD_FOLDER'], current_user.id)
            os.makedirs(user_folder, exist_ok=True)
            file_path = os.path.join(user_folder, unique_filename)
            file.save(file_path)

            file_size = os.path.getsize(file_path)

            new_file = SharedFile(
                original_name  = original_filename,
                stored_name    = unique_filename,
                size           = file_size,
                size_formatted = format_file_size(file_size),
                owner_id       = current_user.id
            )
            db.session.add(new_file)
            current_user.storage_used += file_size
            new_file_objects.append(new_file)

    if new_file_objects:
        # Commit FIRST so IDs and relationships are resolved
        db.session.commit()
        # Log after commit so file names are available
        for f in new_file_objects:
            log_action('upload', f.original_name)
        db.session.commit()
        return jsonify({
            'success': True,
            'files':   [f.to_dict() for f in new_file_objects],
            'message': f'Uploaded {len(new_file_objects)} file(s)'
        })

    return jsonify({'error': 'No valid files uploaded'}), 400


@app.route('/api/download/<file_id>')
@login_required
def download_file(file_id):
    file_info = SharedFile.query.filter_by(stored_name=file_id).first()
    if not file_info:
        return jsonify({'error': 'File not found'}), 404
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], file_info.owner_id, file_id)
    if not os.path.exists(file_path):
        return jsonify({'error': 'File not found on server'}), 404
    log_action('download', file_info.original_name)
    db.session.commit()
    return send_file(file_path, as_attachment=True, download_name=file_info.original_name)


@app.route('/api/delete/<file_id>', methods=['DELETE'])
@login_required
def delete_file(file_id):
    file_to_delete = SharedFile.query.filter_by(id=file_id, owner_id=current_user.id).first()
    if not file_to_delete:
        return jsonify({'error': 'File not found or not yours'}), 404
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], current_user.id, file_to_delete.stored_name)
    if os.path.exists(file_path):
        os.remove(file_path)
    current_user.storage_used = max(0, current_user.storage_used - file_to_delete.size)
    log_action('delete', file_to_delete.original_name)
    db.session.delete(file_to_delete)
    db.session.commit()
    return jsonify({'success': True, 'message': 'File deleted'})


@app.route('/api/share/link/<file_id>', methods=['POST'])
@login_required
def share_link(file_id):
    file_info = SharedFile.query.filter_by(id=file_id, owner_id=current_user.id).first()
    if not file_info:
        return jsonify({'error': 'File not found'}), 404
    token = secrets.token_urlsafe(32)
    share = FileShare(
        file_id    = file_info.id,
        shared_by  = current_user.id,
        share_token= token,
        expires_at = datetime.utcnow() + timedelta(days=7)
    )
    db.session.add(share)
    log_action('share_link', file_info.original_name)
    db.session.commit()
    link = url_for('access_share', token=token, _external=True)
    return jsonify({'success': True, 'share_link': link})


@app.route('/api/share/user/<file_id>', methods=['POST'])
@login_required
def share_with_user(file_id):
    file_info = SharedFile.query.filter_by(id=file_id, owner_id=current_user.id).first()
    if not file_info:
        return jsonify({'error': 'File not found'}), 404
    data   = request.get_json()
    target = User.query.filter_by(username=data.get('username')).first()
    if not target:
        return jsonify({'error': 'User not found'}), 404
    if target.id == current_user.id:
        return jsonify({'error': 'Cannot share with yourself'}), 400
    share = FileShare(
        file_id     = file_info.id,
        shared_by   = current_user.id,
        shared_with = target.id,
        share_token = secrets.token_urlsafe(32)
    )
    db.session.add(share)
    log_action('share_user', file_info.original_name)
    db.session.commit()
    return jsonify({'success': True, 'message': f'Shared with {target.username}'})


@app.route('/share/<token>')
def access_share(token):
    share = FileShare.query.filter_by(share_token=token, is_active=True).first()
    if not share:
        return "Invalid or expired link", 404
    if share.expires_at and share.expires_at < datetime.utcnow():
        return "This share link has expired", 410
    f         = share.file
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], f.owner_id, f.stored_name)
    return send_file(file_path, as_attachment=True, download_name=f.original_name)


@app.route('/api/clear', methods=['POST'])
@login_required
def clear_all_files():
    user_files  = SharedFile.query.filter_by(owner_id=current_user.id).all()
    user_folder = os.path.join(app.config['UPLOAD_FOLDER'], current_user.id)
    if os.path.exists(user_folder):
        shutil.rmtree(user_folder)
    for f in user_files:
        db.session.delete(f)
    current_user.storage_used = 0
    log_action('clear_all')
    db.session.commit()
    return jsonify({'success': True, 'message': 'All your files cleared'})


# ── Admin API ────────────────────────────────────────────

@app.route('/api/admin/stats', methods=['GET'])
@login_required
@admin_required
def admin_stats():
    return jsonify({
        'total_users':  User.query.count(),
        'total_files':  SharedFile.query.count(),
        'total_shares': FileShare.query.count(),
    })

@app.route('/api/admin/users', methods=['GET'])
@login_required
@admin_required
def admin_get_users():
    return jsonify([u.to_dict() for u in User.query.all()])

@app.route('/api/admin/users/<user_id>', methods=['DELETE'])
@login_required
@admin_required
def admin_delete_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404
    user_folder = os.path.join(app.config['UPLOAD_FOLDER'], user_id)
    if os.path.exists(user_folder):
        shutil.rmtree(user_folder)
    db.session.delete(user)
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/admin/users/<user_id>/storage', methods=['PATCH'])
@login_required
@admin_required
def admin_set_storage(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404
    data = request.get_json()
    user.storage_limit = data['storage_limit']
    db.session.commit()
    return jsonify({'success': True, 'user': user.to_dict()})

@app.route('/api/admin/files', methods=['GET'])
@login_required
@admin_required
def admin_get_files():
    files = SharedFile.query.order_by(SharedFile.uploaded_at.desc()).all()
    return jsonify([f.to_dict() for f in files])

@app.route('/api/admin/files/<file_id>', methods=['DELETE'])
@login_required
@admin_required
def admin_delete_file(file_id):
    f = db.session.get(SharedFile, file_id)
    if not f:
        return jsonify({'error': 'File not found'}), 404
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], f.owner_id, f.stored_name)
    if os.path.exists(file_path):
        os.remove(file_path)
    db.session.delete(f)
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/admin/logs', methods=['GET'])
@login_required
@admin_required
def admin_get_logs():
    logs = ActivityLog.query.order_by(ActivityLog.timestamp.desc()).limit(200).all()
    return jsonify([l.to_dict() for l in logs])


# ── Init ─────────────────────────────────────────────────

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        if not User.query.filter_by(is_admin=True).first():
            admin = User(username='admin', email='admin@university.edu')
            admin.set_password('admin123')
            admin.is_admin = True
            db.session.add(admin)
            db.session.commit()
            print("✓ Default admin created → username: admin  password: admin123")
            print("⚠  Change the password after first login!")
    app.run(debug=False, host='0.0.0.0', port=5000)