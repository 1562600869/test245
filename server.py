#!/usr/bin/env python3
import json
import sqlite3
import hashlib
import os
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from datetime import datetime
import threading

DB_PATH = 'qa_platform.db'

MENTION_PATTERN = r'@([\w\u4e00-\u9fa5]+)'

def update_hot_score(question_id):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        
        c.execute('SELECT view_count, created_at FROM questions WHERE id = ?', (question_id,))
        q = c.fetchone()
        if not q:
            conn.close()
            return
        
        view_count = q[0] or 0
        created_at = q[1]
        
        c.execute('SELECT COUNT(*) FROM answers WHERE question_id = ?', (question_id,))
        answer_count = c.fetchone()[0] or 0
        
        c.execute('''SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 2 
                                               WHEN vote_type = -1 THEN -1 
                                               ELSE 0 END), 0) 
                     FROM votes WHERE target_type = 'question' AND target_id = ?''', (question_id,))
        vote_score = c.fetchone()[0] or 0
        
        try:
            created_time = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
        except:
            created_time = datetime.now()
        
        hours_diff = max(1, (datetime.now() - created_time).total_seconds() / 3600)
        
        hot_score = (vote_score * 10 + answer_count * 5 + view_count) / (hours_diff ** 1.5)
        
        c.execute('UPDATE questions SET hot_score = ? WHERE id = ?', (hot_score, question_id))
        conn.commit()
        conn.close()
    except Exception as e:
        pass

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  username TEXT UNIQUE NOT NULL,
                  password TEXT NOT NULL,
                  email TEXT,
                  avatar TEXT,
                  bio TEXT,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS questions
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER NOT NULL,
                  title TEXT NOT NULL,
                  content TEXT NOT NULL,
                  tags TEXT NOT NULL,
                  is_closed INTEGER DEFAULT 0,
                  best_answer_id INTEGER DEFAULT NULL,
                  view_count INTEGER DEFAULT 0,
                  hot_score REAL DEFAULT 0,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (user_id) REFERENCES users (id))''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS answers
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  question_id INTEGER NOT NULL,
                  user_id INTEGER NOT NULL,
                  content TEXT NOT NULL,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (question_id) REFERENCES questions (id),
                  FOREIGN KEY (user_id) REFERENCES users (id))''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS answer_history
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  answer_id INTEGER NOT NULL,
                  content TEXT NOT NULL,
                  edited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (answer_id) REFERENCES answers (id))''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS votes
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER NOT NULL,
                  target_type TEXT NOT NULL,
                  target_id INTEGER NOT NULL,
                  vote_type INTEGER NOT NULL,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  UNIQUE(user_id, target_type, target_id))''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS follows
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER NOT NULL,
                  target_type TEXT NOT NULL,
                  target_id INTEGER NOT NULL,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  UNIQUE(user_id, target_type, target_id))''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS question_follows
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER NOT NULL,
                  question_id INTEGER NOT NULL,
                  last_check_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  UNIQUE(user_id, question_id),
                  FOREIGN KEY (user_id) REFERENCES users (id),
                  FOREIGN KEY (question_id) REFERENCES questions (id))''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS tags
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT UNIQUE NOT NULL,
                  question_count INTEGER DEFAULT 0,
                  follow_count INTEGER DEFAULT 0,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS notifications
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER NOT NULL,
                  type TEXT NOT NULL,
                  content TEXT NOT NULL,
                  related_id INTEGER,
                  is_read INTEGER DEFAULT 0,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS invitations
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  question_id INTEGER NOT NULL,
                  inviter_id INTEGER NOT NULL,
                  invitee_id INTEGER NOT NULL,
                  status TEXT DEFAULT 'pending',
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (question_id) REFERENCES questions (id),
                  FOREIGN KEY (inviter_id) REFERENCES users (id),
                  FOREIGN KEY (invitee_id) REFERENCES users (id))''')
    
    c.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS question_fts USING fts5
                 (title, content, tags, content='questions', content_rowid='id')''')
    
    conn.commit()
    
    try:
        c.execute("SELECT 1 FROM users LIMIT 1")
    except:
        pass
    else:
        if c.fetchone() is None:
            for i in range(1, 6):
                username = f'user{i}'
                password = hashlib.sha256('123456'.encode()).hexdigest()
                c.execute('INSERT INTO users (username, password, bio) VALUES (?, ?, ?)',
                         (username, password, f'This is the bio of {username}'))
    
    conn.commit()
    conn.close()

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d

class QARequestHandler(BaseHTTPRequestHandler):
    def _set_headers(self, content_type='text/html', status=200):
        self.send_response(status)
        self.send_header('Content-type', content_type)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        self.end_headers()
    
    def do_OPTIONS(self):
        self._set_headers()
    
    def _get_session_user(self):
        auth_header = self.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header[7:]
            conn = get_db_connection()
            c = conn.cursor()
            c.execute('SELECT * FROM users WHERE id = ?', (token,))
            user = c.fetchone()
            conn.close()
            if user:
                return dict(user)
        return None
    
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        
        if path == '/' or path == '/index.html':
            self._serve_file('templates/index.html', 'text/html')
        elif path == '/question.html':
            self._serve_file('templates/question.html', 'text/html')
        elif path == '/ask.html':
            self._serve_file('templates/ask.html', 'text/html')
        elif path == '/profile.html':
            self._serve_file('templates/profile.html', 'text/html')
        elif path == '/tags.html':
            self._serve_file('templates/tags.html', 'text/html')
        elif path == '/notifications.html':
            self._serve_file('templates/notifications.html', 'text/html')
        elif path.startswith('/static/'):
            file_path = path[1:]
            if path.endswith('.css'):
                self._serve_file(file_path, 'text/css')
            elif path.endswith('.js'):
                self._serve_file(file_path, 'application/javascript')
            else:
                self._serve_file(file_path, 'image/png')
        elif path == '/api/questions':
            self._get_questions(parsed.query)
        elif path == '/api/question':
            self._get_question_detail(parsed.query)
        elif path == '/api/tags':
            self._get_tags()
        elif path == '/api/search':
            self._search(parsed.query)
        elif path == '/api/notifications':
            self._get_notifications()
        elif path == '/api/user':
            self._get_user()
        elif path == '/api/following':
            self._get_following()
        elif path == '/api/feed':
            self._get_feed()
        else:
            self._set_headers(status=404)
            self.wfile.write(b'Not Found')
    
    def _serve_file(self, file_path, content_type):
        try:
            with open(file_path, 'rb') as f:
                content = f.read()
            self._set_headers(content_type)
            self.wfile.write(content)
        except FileNotFoundError:
            self._set_headers(status=404)
            self.wfile.write(b'File Not Found')
    
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        
        content_length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(content_length)
        
        if path == '/api/login':
            self._login(post_data)
        elif path == '/api/register':
            self._register(post_data)
        elif path == '/api/question':
            self._create_question(post_data)
        elif path == '/api/answer':
            self._create_answer(post_data)
        elif path == '/api/vote':
            self._vote(post_data)
        elif path == '/api/follow':
            self._follow(post_data)
        elif path == '/api/best-answer':
            self._set_best_answer(post_data)
        elif path == '/api/close-question':
            self._close_question(post_data)
        elif path == '/api/invite':
            self._invite_answer(post_data)
        elif path == '/api/mark-read':
            self._mark_read(post_data)
        else:
            self._set_headers(status=404)
            self.wfile.write(b'Not Found')
    
    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path
        
        content_length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(content_length)
        
        if path == '/api/question':
            self._update_question(post_data)
        elif path == '/api/answer':
            self._update_answer(post_data)
        else:
            self._set_headers(status=404)
            self.wfile.write(b'Not Found')
    
    def _login(self, post_data):
        data = json.loads(post_data.decode())
        username = data.get('username')
        password = data.get('password', '')
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        c.execute('SELECT * FROM users WHERE username = ? AND password = ?', (username, password_hash))
        user = c.fetchone()
        conn.close()
        
        if user:
            self._set_headers('application/json')
            self.wfile.write(json.dumps({'success': True, 'user': user}).encode())
        else:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Invalid credentials'}).encode())
    
    def _register(self, post_data):
        data = json.loads(post_data.decode())
        username = data.get('username')
        password = data.get('password', '')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        try:
            password_hash = hashlib.sha256(password.encode()).hexdigest()
            c.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password_hash))
            user_id = c.lastrowid
            conn.commit()
            
            c.execute('SELECT * FROM users WHERE id = ?', (user_id,))
            user = c.fetchone()
            conn.close()
            
            self._set_headers('application/json')
            self.wfile.write(json.dumps({'success': True, 'user': dict(user)}).encode())
        except sqlite3.IntegrityError:
            conn.close()
            self._set_headers('application/json', 400)
            self.wfile.write(json.dumps({'success': False, 'message': 'Username already exists'}).encode())
    
    def _get_user(self):
        user = self._get_session_user()
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'user': user}).encode())
    
    def _get_questions(self, query):
        params = parse_qs(query) if query else {}
        sort = params.get('sort', ['newest'])[0]
        tag = params.get('tag', [None])[0]
        user_id = params.get('user_id', [None])[0]
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        sql = '''SELECT q.*, u.username, 
                 (SELECT COUNT(*) FROM answers WHERE question_id = q.id) as answer_count,
                 (SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 WHEN vote_type = -1 THEN -1 ELSE 0 END), 0) 
                  FROM votes WHERE target_type = 'question' AND target_id = q.id) as vote_count
                 FROM questions q
                 JOIN users u ON q.user_id = u.id
                 WHERE 1=1'''
        args = []
        
        if tag:
            sql += ' AND q.tags LIKE ?'
            args.append(f'%{tag}%')
        
        if user_id:
            sql += ' AND q.user_id = ?'
            args.append(user_id)
        
        if sort == 'newest':
            sql += ' ORDER BY q.created_at DESC'
        elif sort == 'hot':
            sql += ' ORDER BY q.hot_score DESC, q.created_at DESC'
        elif sort == 'unanswered':
            sql += ' AND (SELECT COUNT(*) FROM answers WHERE question_id = q.id) = 0 ORDER BY q.created_at DESC'
        
        c.execute(sql, args)
        questions = c.fetchall()
        
        for q in questions:
            q['tags'] = json.loads(q['tags']) if q['tags'] else []
        
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'questions': questions}).encode())
    
    def _get_question_detail(self, query):
        params = parse_qs(query) if query else {}
        question_id = params.get('id', [None])[0]
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        c.execute('UPDATE questions SET view_count = view_count + 1 WHERE id = ?', (question_id,))
        conn.commit()
        
        threading.Thread(target=update_hot_score, args=(question_id,), daemon=True).start()
        
        c.execute('''SELECT q.*, u.username, u.avatar,
                    (SELECT COUNT(*) FROM answers WHERE question_id = q.id) as answer_count,
                    (SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 WHEN vote_type = -1 THEN -1 ELSE 0 END), 0) 
                     FROM votes WHERE target_type = 'question' AND target_id = q.id) as vote_count
                     FROM questions q
                     JOIN users u ON q.user_id = u.id
                     WHERE q.id = ?''', (question_id,))
        question = c.fetchone()
        
        if question:
            question['tags'] = json.loads(question['tags']) if question['tags'] else []
            
            c.execute('''SELECT a.*, u.username, u.avatar,
                        (SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 WHEN vote_type = -1 THEN -1 ELSE 0 END), 0) 
                         FROM votes WHERE target_type = 'answer' AND target_id = a.id) as vote_count
                         FROM answers a
                         JOIN users u ON a.user_id = u.id
                         WHERE a.question_id = ?
                         ORDER BY 
                             CASE WHEN a.id = ? THEN 0 ELSE 1 END,
                             vote_count DESC, a.created_at ASC''', 
                     (question_id, question['best_answer_id']))
            answers = c.fetchall()
            
            for a in answers:
                c.execute('SELECT * FROM answer_history WHERE answer_id = ? ORDER BY edited_at DESC', (a['id'],))
                a['history'] = c.fetchall()
        else:
            answers = []
        
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'question': question, 'answers': answers}).encode())
    
    def _create_question(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        title = data.get('title')
        content = data.get('content')
        tags = data.get('tags', [])
        
        conn = get_db_connection()
        c = conn.cursor()
        
        c.execute('INSERT INTO questions (user_id, title, content, tags) VALUES (?, ?, ?, ?)',
                 (user['id'], title, content, json.dumps(tags)))
        question_id = c.lastrowid
        
        c.execute('''INSERT INTO question_fts (rowid, title, content, tags) 
                     VALUES (?, ?, ?, ?)''', (question_id, title, content, ' '.join(tags)))
        
        for tag in tags:
            c.execute('INSERT OR IGNORE INTO tags (name) VALUES (?)', (tag,))
            c.execute('UPDATE tags SET question_count = question_count + 1 WHERE name = ?', (tag,))
        
        conn.commit()
        conn.close()
        
        threading.Thread(target=update_hot_score, args=(question_id,), daemon=True).start()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True, 'question_id': question_id}).encode())
    
    def _update_question(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        question_id = data.get('id')
        title = data.get('title')
        content = data.get('content')
        tags = data.get('tags', [])
        
        conn = get_db_connection()
        c = conn.cursor()
        
        c.execute('SELECT user_id FROM questions WHERE id = ?', (question_id,))
        q = c.fetchone()
        
        if not q or q['user_id'] != user['id']:
            conn.close()
            self._set_headers('application/json', 403)
            self.wfile.write(json.dumps({'success': False, 'message': 'Permission denied'}).encode())
            return
        
        c.execute('''UPDATE questions SET title = ?, content = ?, tags = ?, updated_at = CURRENT_TIMESTAMP
                     WHERE id = ?''', (title, content, json.dumps(tags), question_id))
        
        c.execute('''UPDATE question_fts SET title = ?, content = ?, tags = ?
                     WHERE rowid = ?''', (title, content, ' '.join(tags), question_id))
        
        conn.commit()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True}).encode())
    
    def _close_question(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        question_id = data.get('id')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        c.execute('SELECT user_id FROM questions WHERE id = ?', (question_id,))
        q = c.fetchone()
        
        if not q or q['user_id'] != user['id']:
            conn.close()
            self._set_headers('application/json', 403)
            self.wfile.write(json.dumps({'success': False, 'message': 'Permission denied'}).encode())
            return
        
        c.execute('UPDATE questions SET is_closed = 1 WHERE id = ?', (question_id,))
        conn.commit()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True}).encode())
    
    def _create_answer(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        question_id = data.get('question_id')
        content = data.get('content')
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        c.execute('SELECT is_closed, user_id FROM questions WHERE id = ?', (question_id,))
        q = c.fetchone()
        
        if q['is_closed']:
            conn.close()
            self._set_headers('application/json', 400)
            self.wfile.write(json.dumps({'success': False, 'message': 'Question is closed'}).encode())
            return
        
        c.execute('INSERT INTO answers (question_id, user_id, content) VALUES (?, ?, ?)',
                 (question_id, user['id'], content))
        answer_id = c.lastrowid
        
        c.execute('SELECT user_id FROM questions WHERE id = ?', (question_id,))
        question_owner = c.fetchone()
        
        if question_owner and question_owner['user_id'] != user['id']:
            c.execute('''INSERT INTO notifications (user_id, type, content, related_id)
                         VALUES (?, 'answer', ?, ?)''',
                     (question_owner['user_id'], f'{user["username"]} answered your question', question_id))
        
        mentions = re.findall(MENTION_PATTERN, content)
        for mention in mentions:
            c.execute('SELECT id FROM users WHERE username = ?', (mention,))
            mentioned_user = c.fetchone()
            if mentioned_user and mentioned_user['id'] != user['id']:
                c.execute('''INSERT INTO notifications (user_id, type, content, related_id)
                             VALUES (?, 'mention', ?, ?)''',
                         (mentioned_user['id'], f'{user["username"]} mentioned you in an answer', question_id))
        
        conn.commit()
        conn.close()
        
        import time
        time.sleep(0.1)
        threading.Thread(target=update_hot_score, args=(question_id,), daemon=True).start()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True, 'answer_id': answer_id}).encode())
    
    def _update_answer(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        answer_id = data.get('id')
        content = data.get('content')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        c.execute('SELECT user_id, content, question_id FROM answers WHERE id = ?', (answer_id,))
        a = c.fetchone()
        
        if not a or a['user_id'] != user['id']:
            conn.close()
            self._set_headers('application/json', 403)
            self.wfile.write(json.dumps({'success': False, 'message': 'Permission denied'}).encode())
            return
        
        c.execute('INSERT INTO answer_history (answer_id, content) VALUES (?, ?)',
                 (answer_id, a['content']))
        
        c.execute('UPDATE answers SET content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                 (content, answer_id))
        
        mentions = re.findall(MENTION_PATTERN, content)
        for mention in mentions:
            c.execute('SELECT id FROM users WHERE username = ?', (mention,))
            mentioned_user = c.fetchone()
            if mentioned_user and mentioned_user['id'] != user['id']:
                c.execute('''INSERT OR IGNORE INTO notifications (user_id, type, content, related_id)
                             VALUES (?, 'mention', ?, ?)''',
                         (mentioned_user['id'], f'{user["username"]} mentioned you in an answer', a['question_id']))
        
        conn.commit()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True}).encode())
    
    def _set_best_answer(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        question_id = data.get('question_id')
        answer_id = data.get('answer_id')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        c.execute('SELECT user_id FROM questions WHERE id = ?', (question_id,))
        q = c.fetchone()
        
        if not q or q['user_id'] != user['id']:
            conn.close()
            self._set_headers('application/json', 403)
            self.wfile.write(json.dumps({'success': False, 'message': 'Permission denied'}).encode())
            return
        
        c.execute('UPDATE questions SET best_answer_id = ? WHERE id = ?', (answer_id, question_id))
        
        c.execute('SELECT user_id FROM answers WHERE id = ?', (answer_id,))
        answer_owner = c.fetchone()
        if answer_owner:
            c.execute('''INSERT INTO notifications (user_id, type, content, related_id)
                         VALUES (?, 'best_answer', ?, ?)''',
                     (answer_owner['user_id'], f'Your answer was selected as best answer!', question_id))
        
        conn.commit()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True}).encode())
    
    def _vote(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        target_type = data.get('target_type')
        target_id = data.get('target_id')
        vote_type = data.get('vote_type')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        try:
            c.execute('''INSERT OR REPLACE INTO votes (user_id, target_type, target_id, vote_type)
                         VALUES (?, ?, ?, ?)''', (user['id'], target_type, target_id, vote_type))
            conn.commit()
        except:
            pass
        
        c.execute('''SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 WHEN vote_type = -1 THEN -1 ELSE 0 END), 0) 
                     FROM votes WHERE target_type = ? AND target_id = ?''', (target_type, target_id))
        count = c.fetchone()[0]
        conn.close()
        
        if target_type == 'question':
            threading.Thread(target=update_hot_score, args=(target_id,), daemon=True).start()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True, 'vote_count': count}).encode())
    
    def _follow(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        target_type = data.get('target_type')
        target_id = data.get('target_id')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        is_following = False
        
        if target_type == 'question':
            c.execute('SELECT id FROM question_follows WHERE user_id = ? AND question_id = ?',
                     (user['id'], target_id))
            exists = c.fetchone()
            
            if exists:
                c.execute('DELETE FROM question_follows WHERE user_id = ? AND question_id = ?',
                         (user['id'], target_id))
                is_following = False
            else:
                c.execute('INSERT INTO question_follows (user_id, question_id) VALUES (?, ?)',
                         (user['id'], target_id))
                is_following = True
        else:
            c.execute('SELECT id FROM follows WHERE user_id = ? AND target_type = ? AND target_id = ?',
                     (user['id'], target_type, target_id))
            exists = c.fetchone()
            
            if exists:
                c.execute('DELETE FROM follows WHERE user_id = ? AND target_type = ? AND target_id = ?',
                         (user['id'], target_type, target_id))
                is_following = False
            else:
                c.execute('INSERT INTO follows (user_id, target_type, target_id) VALUES (?, ?, ?)',
                         (user['id'], target_type, target_id))
                is_following = True
        
        if target_type == 'tag':
            c.execute('SELECT name FROM tags WHERE id = ?', (target_id,))
            tag = c.fetchone()
            if tag:
                c.execute('''UPDATE tags SET follow_count = 
                             (SELECT COUNT(*) FROM follows WHERE target_type = 'tag' AND target_id = ?)
                             WHERE id = ?''', (target_id, target_id))
        
        conn.commit()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True, 'is_following': is_following}).encode())
    
    def _get_tags(self):
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        c.execute('SELECT * FROM tags ORDER BY question_count DESC, follow_count DESC')
        tags = c.fetchall()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'tags': tags}).encode())
    
    def _search(self, query):
        params = parse_qs(query) if query else {}
        q = params.get('q', [''])[0]
        sort = params.get('sort', ['newest'])[0]
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        if q:
            c.execute('''SELECT q.*, u.username,
                         (SELECT COUNT(*) FROM answers WHERE question_id = q.id) as answer_count,
                         (SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 WHEN vote_type = -1 THEN -1 ELSE 0 END), 0) 
                          FROM votes WHERE target_type = 'question' AND target_id = q.id) as vote_count
                         FROM questions q
                         JOIN users u ON q.user_id = u.id
                         JOIN question_fts fts ON q.id = fts.rowid
                         WHERE question_fts MATCH ?
                         ORDER BY rank''', (q,))
        else:
            c.execute('''SELECT q.*, u.username,
                         (SELECT COUNT(*) FROM answers WHERE question_id = q.id) as answer_count,
                         (SELECT COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 WHEN vote_type = -1 THEN -1 ELSE 0 END), 0) 
                          FROM votes WHERE target_type = 'question' AND target_id = q.id) as vote_count
                         FROM questions q
                         JOIN users u ON q.user_id = u.id
                         ORDER BY q.created_at DESC''')
        
        questions = c.fetchall()
        for q_item in questions:
            q_item['tags'] = json.loads(q_item['tags']) if q_item['tags'] else []
        
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'questions': questions}).encode())
    
    def _get_notifications(self):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'notifications': []}).encode())
            return
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        c.execute('''SELECT q.id as question_id, q.title, MAX(a.created_at) as last_answer_time, u.username
                     FROM questions q
                     JOIN answers a ON a.question_id = q.id
                     JOIN question_follows qf ON qf.question_id = q.id
                     JOIN users u ON a.user_id = u.id
                     WHERE qf.user_id = ? AND a.created_at > qf.last_check_time
                     GROUP BY q.id, q.title, u.username
                     ORDER BY last_answer_time DESC''', (user['id'],))
        new_answer_notifications = c.fetchall()
        
        for n in new_answer_notifications:
            c.execute('''UPDATE question_follows SET last_check_time = CURRENT_TIMESTAMP
                         WHERE user_id = ? AND question_id = ?''', (user['id'], n['question_id']))
        
        conn.commit()
        
        c.execute('SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 50', (user['id'],))
        regular_notifications = c.fetchall()
        
        all_notifications = []
        
        for n in new_answer_notifications:
            all_notifications.append({
                'id': f'qf_{n["question_id"]}',
                'user_id': user['id'],
                'type': 'followed_answer',
                'content': f'{n["username"]} answered a question you follow: {n["title"]}',
                'related_id': n['question_id'],
                'is_read': 0,
                'created_at': n['last_answer_time']
            })
        
        all_notifications.extend(regular_notifications)
        all_notifications.sort(key=lambda x: x['created_at'], reverse=True)
        
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'notifications': all_notifications[:50]}).encode())
    
    def _mark_read(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False}).encode())
            return
        
        data = json.loads(post_data.decode())
        notification_id = data.get('id')
        
        if isinstance(notification_id, str) and notification_id.startswith('qf_'):
            self._set_headers('application/json')
            self.wfile.write(json.dumps({'success': True}).encode())
            return
        
        conn = get_db_connection()
        c = conn.cursor()
        c.execute('UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?', (notification_id, user['id']))
        conn.commit()
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'success': True}).encode())
    
    def _get_following(self):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'following': {'questions': [], 'users': [], 'tags': []}}).encode())
            return
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        c.execute('''SELECT q.id, q.title FROM question_follows qf
                     JOIN questions q ON qf.question_id = q.id
                     WHERE qf.user_id = ?''', (user['id'],))
        questions = c.fetchall()
        
        c.execute('''SELECT u.id, u.username FROM follows f
                     JOIN users u ON f.target_id = u.id
                     WHERE f.user_id = ? AND f.target_type = 'user' ''', (user['id'],))
        users = c.fetchall()
        
        c.execute('''SELECT t.id, t.name FROM follows f
                     JOIN tags t ON f.target_id = t.id
                     WHERE f.user_id = ? AND f.target_type = 'tag' ''', (user['id'],))
        tags = c.fetchall()
        
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'following': {'questions': questions, 'users': users, 'tags': tags}}).encode())
    
    def _get_feed(self):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'feed': []}).encode())
            return
        
        conn = get_db_connection()
        conn.row_factory = dict_factory
        c = conn.cursor()
        
        c.execute('''SELECT q.id, q.title, q.created_at, u.username, 'question' as type
                     FROM questions q
                     JOIN users u ON q.user_id = u.id
                     WHERE q.user_id IN (SELECT target_id FROM follows WHERE user_id = ? AND target_type = 'user')
                     
                     UNION ALL
                     
                     SELECT a.question_id as id, q.title, a.created_at, u.username, 'answer' as type
                     FROM answers a
                     JOIN questions q ON a.question_id = q.id
                     JOIN users u ON a.user_id = u.id
                     WHERE a.user_id IN (SELECT target_id FROM follows WHERE user_id = ? AND target_type = 'user')
                     
                     ORDER BY created_at DESC LIMIT 50''', (user['id'], user['id']))
        feed = c.fetchall()
        
        conn.close()
        
        self._set_headers('application/json')
        self.wfile.write(json.dumps({'feed': feed}).encode())
    
    def _invite_answer(self, post_data):
        user = self._get_session_user()
        if not user:
            self._set_headers('application/json', 401)
            self.wfile.write(json.dumps({'success': False, 'message': 'Not logged in'}).encode())
            return
        
        data = json.loads(post_data.decode())
        question_id = data.get('question_id')
        invitee_id = data.get('invitee_id')
        
        conn = get_db_connection()
        c = conn.cursor()
        
        c.execute('SELECT user_id FROM questions WHERE id = ?', (question_id,))
        q = c.fetchone()
        
        if not q or q['user_id'] != user['id']:
            conn.close()
            self._set_headers('application/json', 403)
            self.wfile.write(json.dumps({'success': False, 'message': 'Permission denied'}).encode())
            return
        
        try:
            c.execute('''INSERT INTO invitations (question_id, inviter_id, invitee_id)
                         VALUES (?, ?, ?)''', (question_id, user['id'], invitee_id))
            
            c.execute('''INSERT INTO notifications (user_id, type, content, related_id)
                         VALUES (?, 'invitation', ?, ?)''',
                     (invitee_id, f'{user["username"]} invited you to answer a question', question_id))
            
            conn.commit()
            conn.close()
            
            self._set_headers('application/json')
            self.wfile.write(json.dumps({'success': True}).encode())
        except:
            conn.close()
            self._set_headers('application/json', 400)
            self.wfile.write(json.dumps({'success': False, 'message': 'Invitation already sent'}).encode())
    
    def log_message(self, format, *args):
        pass

def run(server_class=HTTPServer, handler_class=QARequestHandler, port=8000):
    init_db()
    server_address = ('', port)
    httpd = server_class(server_address, handler_class)
    print(f'Starting server on port {port}...')
    print(f'Visit http://localhost:{port}')
    httpd.serve_forever()

if __name__ == '__main__':
    run()
