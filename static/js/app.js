let currentUser = null;
let currentQuestionId = null;

function getAuthToken() {
    return localStorage.getItem('authToken');
}

function setAuthToken(userId) {
    localStorage.setItem('authToken', userId);
}

function clearAuthToken() {
    localStorage.removeItem('authToken');
}

function apiRequest(url, method = 'GET', data = null) {
    const headers = {
        'Content-Type': 'application/json'
    };
    
    const token = getAuthToken();
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }
    
    const options = {
        method,
        headers
    };
    
    if (data) {
        options.body = JSON.stringify(data);
    }
    
    return fetch(url, options).then(res => res.json());
}

function checkAuth() {
    const token = getAuthToken();
    if (token) {
        apiRequest('/api/user')
            .then(data => {
                if (data.user) {
                    currentUser = data.user;
                    updateAuthUI();
                }
            });
    }
}

function handleLogin(e) {
    e.preventDefault();
    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;
    
    apiRequest('/api/login', 'POST', { username, password })
        .then(data => {
            if (data.success) {
                currentUser = data.user;
                setAuthToken(data.user.id);
                updateAuthUI();
                loadQuestions();
            } else {
                alert('登录失败：' + (data.message || '用户名或密码错误'));
            }
        });
}

function showRegister() {
    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;
    
    if (!username || !password) {
        alert('请输入用户名和密码');
        return;
    }
    
    apiRequest('/api/register', 'POST', { username, password })
        .then(data => {
            if (data.success) {
                currentUser = data.user;
                setAuthToken(data.user.id);
                updateAuthUI();
                loadQuestions();
                alert('注册成功！');
            } else {
                alert('注册失败：' + (data.message || '用户名已存在'));
            }
        });
}

function logout() {
    currentUser = null;
    clearAuthToken();
    updateAuthUI();
    window.location.href = '/';
}

function updateAuthUI() {
    const authPanel = document.getElementById('authPanel');
    const userPanel = document.getElementById('userPanel');
    const welcomeUser = document.getElementById('welcomeUser');
    const userSection = document.getElementById('userSection');
    
    if (currentUser) {
        if (authPanel) authPanel.style.display = 'none';
        if (userPanel) userPanel.style.display = 'block';
        if (welcomeUser) welcomeUser.textContent = '欢迎，' + currentUser.username;
        if (userSection) userSection.innerHTML = `<span>${currentUser.username}</span>`;
    } else {
        if (authPanel) authPanel.style.display = 'block';
        if (userPanel) userPanel.style.display = 'none';
        if (userSection) userSection.innerHTML = '';
    }
}

function parseMarkdown(text) {
    if (!text) return '';
    
    let html = text
        .replace(/^### (.*$)/gim, '<h3>$1</h3>')
        .replace(/^## (.*$)/gim, '<h2>$1</h2>')
        .replace(/^# (.*$)/gim, '<h1>$1</h1>')
        .replace(/\*\*(.*)\*\*/gim, '<strong>$1</strong>')
        .replace(/\*(.*)\*/gim, '<em>$1</em>')
        .replace(/`([^`]+)`/g, '<code>$1</code>');
    
    html = html.replace(/```([\s\S]*?)```/g, function(match, code) {
        return '<pre><code>' + code + '</code></pre>';
    });
    
    html = html.replace(/\n\n/g, '</p><p>');
    html = html.replace(/\n/g, '<br>');
    html = '<p>' + html + '</p>';
    
    return html;
}

function loadQuestions(sort = 'newest', tag = null) {
    let url = '/api/questions?sort=' + sort;
    if (tag) url += '&tag=' + encodeURIComponent(tag);
    
    apiRequest(url)
        .then(data => {
            const container = document.getElementById('questionsList');
            if (!container) return;
            
            if (data.questions.length === 0) {
                container.innerHTML = '<div class="card"><p>暂无问题，快来提问吧！</p></div>';
                return;
            }
            
            container.innerHTML = data.questions.map(q => `
                <div class="question-item">
                    <a href="/question.html?id=${q.id}" class="question-title">${escapeHtml(q.title)}</a>
                    <div class="question-meta">
                        <span>提问者：${escapeHtml(q.username)}</span>
                        <span>${q.created_at}</span>
                    </div>
                    <div class="question-stats">
                        <span class="stat">👍 ${q.vote_count || 0}</span>
                        <span class="stat">💬 ${q.answer_count || 0}</span>
                        <span class="stat">👁 ${q.view_count || 0}</span>
                    </div>
                    <div class="tag-list">
                        ${(q.tags || []).map(t => `<span class="tag" onclick="filterByTag('${escapeHtml(t)}')">${escapeHtml(t)}</span>`).join('')}
                    </div>
                </div>
            `).join('');
        });
}

function filterByTag(tag) {
    loadQuestions('newest', tag);
}

function loadQuestionDetail() {
    const params = new URLSearchParams(window.location.search);
    const id = params.get('id');
    if (!id) return;
    
    currentQuestionId = id;
    
    apiRequest(`/api/question?id=${id}`)
        .then(data => {
            const q = data.question;
            if (!q) {
                document.getElementById('questionDetail').innerHTML = '<p>问题不存在</p>';
                return;
            }
            
            document.getElementById('questionDetail').innerHTML = `
                <h1>${escapeHtml(q.title)}</h1>
                <div class="vote-section">
                    <button class="vote-btn up" onclick="vote('question', ${q.id}, 1)">▲</button>
                    <span class="vote-count">${q.vote_count || 0}</span>
                    <button class="vote-btn down" onclick="vote('question', ${q.id}, -1)">▼</button>
                </div>
                <div class="question-body">
                    ${parseMarkdown(q.content)}
                </div>
                <div class="question-meta">
                    <span>提问者：${escapeHtml(q.username)}</span>
                    <span>${q.created_at}</span>
                    ${q.is_closed ? '<span style="color: #dc3545;">已关闭</span>' : ''}
                </div>
                <div class="tag-list">
                    ${(q.tags || []).map(t => `<span class="tag">${escapeHtml(t)}</span>`).join('')}
                </div>
            `;
            
            if (currentUser && q.user_id === currentUser.id) {
                document.getElementById('editQuestionBtn').style.display = 'block';
                document.getElementById('closeQuestionBtn').style.display = 'block';
            }
            
            if (currentUser) {
                document.getElementById('answerFormSection').style.display = q.is_closed ? 'none' : 'block';
                document.getElementById('inviteBtn').style.display = q.is_closed ? 'none' : 'block';
            }
            
            const answers = data.answers || [];
            document.getElementById('answerCount').textContent = answers.length;
            
            if (answers.length > 0) {
                document.getElementById('answersSection').style.display = 'block';
                document.getElementById('answersList').innerHTML = answers.map(a => `
                    <div class="answer-item ${a.id === q.best_answer_id ? 'best-answer' : ''}">
                        ${a.id === q.best_answer_id ? '<span class="best-answer-badge">✓ 最佳答案</span>' : ''}
                        <div class="vote-section">
                            <button class="vote-btn up" onclick="vote('answer', ${a.id}, 1)">▲</button>
                            <span class="vote-count">${a.vote_count || 0}</span>
                            <button class="vote-btn down" onclick="vote('answer', ${a.id}, -1)">▼</button>
                        </div>
                        <div class="answer-meta">
                            <span>${escapeHtml(a.username)}</span>
                            <span>${a.created_at}</span>
                        </div>
                        <div class="answer-content">
                            ${parseMarkdown(a.content)}
                        </div>
                        <div class="answer-actions">
                            ${currentUser && q.user_id === currentUser.id && !q.is_closed ? 
                                `<button class="set-best-btn" onclick="setBestAnswer(${a.id})">设为最佳答案</button>` : ''}
                            ${currentUser && a.user_id === currentUser.id ? 
                                `<button class="btn-secondary" style="width:auto;padding:5px 10px;" onclick="showEditAnswer(${a.id}, '${escapeHtml(a.content.replace(/'/g, "\\'"))}')">编辑</button>` : ''}
                        </div>
                        ${a.history && a.history.length > 0 ? `
                            <div class="edit-history">
                                <h4>编辑历史（${a.history.length}次）</h4>
                                ${a.history.slice(0, 3).map(h => `<div class="history-item"><span class="history-time">${h.edited_at}</span></div>`).join('')}
                            </div>
                        ` : ''}
                    </div>
                `).join('');
            }
        });
}

function submitAnswer() {
    if (!currentUser) {
        alert('请先登录');
        return;
    }
    
    const content = document.getElementById('answerContent').value;
    if (!content.trim()) {
        alert('请输入回答内容');
        return;
    }
    
    apiRequest('/api/answer', 'POST', {
        question_id: currentQuestionId,
        content: content
    }).then(data => {
        if (data.success) {
            alert('回答成功！');
            document.getElementById('answerContent').value = '';
            loadQuestionDetail();
        } else {
            alert('回答失败：' + (data.message || ''));
        }
    });
}

function vote(targetType, targetId, voteType) {
    if (!currentUser) {
        alert('请先登录');
        return;
    }
    
    apiRequest('/api/vote', 'POST', {
        target_type: targetType,
        target_id: targetId,
        vote_type: voteType
    }).then(data => {
        if (data.success) {
            if (window.location.pathname.includes('question.html')) {
                loadQuestionDetail();
            } else {
                loadQuestions();
            }
        }
    });
}

function toggleFollowQuestion() {
    if (!currentUser) {
        alert('请先登录');
        return;
    }
    
    apiRequest('/api/follow', 'POST', {
        target_type: 'question',
        target_id: currentQuestionId
    }).then(data => {
        if (data.success) {
            const btn = document.getElementById('followQuestionBtn');
            btn.textContent = data.is_following ? '取消关注' : '关注问题';
        }
    });
}

function setBestAnswer(answerId) {
    if (!confirm('确定要设为最佳答案吗？')) return;
    
    apiRequest('/api/best-answer', 'POST', {
        question_id: currentQuestionId,
        answer_id: answerId
    }).then(data => {
        if (data.success) {
            alert('设置成功！');
            loadQuestionDetail();
        }
    });
}

function closeQuestion() {
    if (!confirm('确定要关闭这个问题吗？关闭后将无法再回答。')) return;
    
    apiRequest('/api/close-question', 'POST', {
        id: currentQuestionId
    }).then(data => {
        if (data.success) {
            alert('问题已关闭！');
            loadQuestionDetail();
        }
    });
}

let editingAnswerId = null;

function showEditAnswer(answerId, content) {
    editingAnswerId = answerId;
    const newContent = prompt('编辑回答：', content);
    if (newContent !== null && newContent.trim()) {
        apiRequest('/api/answer', 'PUT', {
            id: answerId,
            content: newContent
        }).then(data => {
            if (data.success) {
                alert('编辑成功！');
                loadQuestionDetail();
            }
        });
    }
}

function showEditQuestion() {
    const modal = document.getElementById('editModal');
    if (modal) modal.style.display = 'flex';
    
    apiRequest(`/api/question?id=${currentQuestionId}`)
        .then(data => {
            const q = data.question;
            document.getElementById('editTitle').value = q.title;
            document.getElementById('editContent').value = q.content;
            document.getElementById('editTags').value = q.tags.join(', ');
        });
}

function closeEditModal() {
    document.getElementById('editModal').style.display = 'none';
}

function saveEditQuestion() {
    const title = document.getElementById('editTitle').value;
    const content = document.getElementById('editContent').value;
    const tagsStr = document.getElementById('editTags').value;
    const tags = tagsStr.split(',').map(t => t.trim()).filter(t => t);
    
    if (!title.trim() || !content.trim()) {
        alert('标题和内容不能为空');
        return;
    }
    
    apiRequest('/api/question', 'PUT', {
        id: currentQuestionId,
        title: title,
        content: content,
        tags: tags
    }).then(data => {
        if (data.success) {
            alert('保存成功！');
            closeEditModal();
            loadQuestionDetail();
        }
    });
}

function showInviteModal() {
    const modal = document.getElementById('inviteModal');
    if (modal) modal.style.display = 'flex';
    
    apiRequest('/api/questions')
        .then(data => {
            const usernames = new Set();
            data.questions.forEach(q => {
                if (q.username !== currentUser.username) {
                    usernames.add(JSON.stringify({ id: q.user_id, username: q.username }));
                }
            });
            
            const users = Array.from(usernames).map(s => JSON.parse(s));
            
            document.getElementById('inviteUserList').innerHTML = users.map(u => `
                <div class="invite-user-item">
                    <span>${escapeHtml(u.username)}</span>
                    <button class="btn-primary" style="padding:5px 15px;" onclick="inviteUser(${u.id})">邀请</button>
                </div>
            `).join('') || '<p>暂无其他用户可邀请</p>';
        });
}

function closeInviteModal() {
    document.getElementById('inviteModal').style.display = 'none';
}

function inviteUser(userId) {
    apiRequest('/api/invite', 'POST', {
        question_id: currentQuestionId,
        invitee_id: userId
    }).then(data => {
        if (data.success) {
            alert('邀请已发送！');
            closeInviteModal();
        } else {
            alert('邀请失败：' + (data.message || ''));
        }
    });
}

function submitQuestion(e) {
    e.preventDefault();
    
    if (!currentUser) {
        alert('请先登录');
        return;
    }
    
    const title = document.getElementById('questionTitle').value;
    const content = document.getElementById('questionContent').value;
    const tagsStr = document.getElementById('questionTags').value;
    const tags = tagsStr.split(',').map(t => t.trim()).filter(t => t);
    
    if (!title.trim() || !content.trim()) {
        alert('标题和内容不能为空');
        return;
    }
    
    apiRequest('/api/question', 'POST', { title, content, tags })
        .then(data => {
            if (data.success) {
                alert('提问成功！');
                window.location.href = `/question.html?id=${data.question_id}`;
            } else {
                alert('提问失败');
            }
        });
}

function searchQuestions() {
    const query = document.getElementById('searchInput').value;
    if (query.trim()) {
        apiRequest(`/api/search?q=${encodeURIComponent(query)}`)
            .then(data => {
                const container = document.getElementById('questionsList');
                if (container) {
                    if (data.questions.length === 0) {
                        container.innerHTML = '<div class="card"><p>未找到相关问题</p></div>';
                        return;
                    }
                    
                    container.innerHTML = data.questions.map(q => `
                        <div class="question-item">
                            <a href="/question.html?id=${q.id}" class="question-title">${escapeHtml(q.title)}</a>
                            <div class="question-meta">
                                <span>提问者：${escapeHtml(q.username)}</span>
                                <span>${q.created_at}</span>
                            </div>
                            <div class="question-stats">
                                <span class="stat">👍 ${q.vote_count || 0}</span>
                                <span class="stat">💬 ${q.answer_count || 0}</span>
                                <span class="stat">👁 ${q.view_count || 0}</span>
                            </div>
                            <div class="tag-list">
                                ${(q.tags || []).map(t => `<span class="tag">${escapeHtml(t)}</span>`).join('')}
                            </div>
                        </div>
                    `).join('');
                }
            });
    }
}

function loadHotTags() {
    apiRequest('/api/tags')
        .then(data => {
            const container = document.getElementById('hotTags');
            if (!container) return;
            
            const tags = data.tags.slice(0, 8);
            container.innerHTML = tags.map(t => `
                <span class="tag" onclick="filterByTag('${escapeHtml(t.name)}')">
                    ${escapeHtml(t.name)} (${t.question_count})
                </span>
            `).join('');
        });
}

function loadAllTags() {
    apiRequest('/api/tags')
        .then(data => {
            const container = document.getElementById('allTags');
            if (!container) return;
            
            container.innerHTML = data.tags.map(t => `
                <div class="tag-card">
                    <div class="tag-name" onclick="window.location.href='/?tag=${encodeURIComponent(t.name)}'">${escapeHtml(t.name)}</div>
                    <div class="tag-stats">
                        <span>${t.question_count} 个问题</span>
                        <span>${t.follow_count} 人关注</span>
                    </div>
                    ${currentUser ? `<button class="btn-secondary" style="margin-top:10px;" onclick="followTag(${t.id})">关注标签</button>` : ''}
                </div>
            `).join('');
        });
}

function followTag(tagId) {
    if (!currentUser) {
        alert('请先登录');
        return;
    }
    
    apiRequest('/api/follow', 'POST', {
        target_type: 'tag',
        target_id: tagId
    }).then(data => {
        if (data.success) {
            alert(data.is_following ? '关注成功！' : '取消关注成功！');
            loadAllTags();
        }
    });
}

function loadUserProfile() {
    if (!currentUser) return;
    
    document.getElementById('profileUsername').textContent = currentUser.username.charAt(0);
    document.getElementById('profileName').textContent = currentUser.username;
    document.getElementById('profileBio').textContent = currentUser.bio || '这个人很懒，什么都没写~';
    
    apiRequest(`/api/questions?user_id=${currentUser.id}`)
        .then(data => {
            document.getElementById('questionCount').textContent = data.questions.length;
            const container = document.getElementById('userQuestionsList');
            if (container) {
                container.innerHTML = data.questions.map(q => `
                    <div class="question-item">
                        <a href="/question.html?id=${q.id}" class="question-title">${escapeHtml(q.title)}</a>
                        <div class="question-meta">
                            <span>${q.created_at}</span>
                        </div>
                        <div class="question-stats">
                            <span class="stat">👍 ${q.vote_count || 0}</span>
                            <span class="stat">💬 ${q.answer_count || 0}</span>
                        </div>
                    </div>
                `).join('') || '<p>暂无提问</p>';
            }
        });
    
    loadFollowing();
    loadFeed();
}

function loadFollowing() {
    if (!currentUser) return;
    
    apiRequest('/api/following')
        .then(data => {
            const following = data.following || {};
            
            const questionsContainer = document.getElementById('followingQuestions');
            if (questionsContainer) {
                questionsContainer.innerHTML = (following.questions || []).map(q => `
                    <div style="padding:8px 0;border-bottom:1px solid #eee;">
                        <a href="/question.html?id=${q.id}" style="color:#333;text-decoration:none;">${escapeHtml(q.title)}</a>
                    </div>
                `).join('') || '<p style="color:#999;">暂无关注的问题</p>';
            }
            
            const usersContainer = document.getElementById('followingUsers');
            if (usersContainer) {
                usersContainer.innerHTML = (following.users || []).map(u => `
                    <div style="padding:8px 0;border-bottom:1px solid #eee;">${escapeHtml(u.username)}</div>
                `).join('') || '<p style="color:#999;">暂无关注的用户</p>';
            }
            
            const tagsContainer = document.getElementById('followingTags');
            if (tagsContainer) {
                tagsContainer.innerHTML = (following.tags || []).map(t => `
                    <span class="tag">${escapeHtml(t.name)}</span>
                `).join('') || '<p style="color:#999;">暂无关注的标签</p>';
            }
        });
}

function loadFeed() {
    if (!currentUser) return;
    
    apiRequest('/api/feed')
        .then(data => {
            const container = document.getElementById('feedList');
            if (!container) return;
            
            container.innerHTML = (data.feed || []).map(item => `
                <div class="feed-item">
                    <div class="feed-type">${item.type === 'question' ? '新提问' : '新回答'}</div>
                    <a href="/question.html?id=${item.id}" class="feed-title">${escapeHtml(item.title)}</a>
                    <div class="feed-meta">
                        <span>${escapeHtml(item.username)}</span>
                        <span>${item.created_at}</span>
                    </div>
                </div>
            `).join('') || '<div class="card"><p>暂无动态，去关注一些用户吧！</p></div>';
        });
}

function showTab(tabName) {
    document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.style.display = 'none');
    
    event.target.classList.add('active');
    document.getElementById(tabName + 'Tab').style.display = 'block';
}

function loadNotifications() {
    if (!currentUser) return;
    
    apiRequest('/api/notifications')
        .then(data => {
            const container = document.getElementById('notificationsList');
            if (!container) return;
            
            container.innerHTML = (data.notifications || []).map(n => `
                <div class="notification-item ${!n.is_read ? 'unread' : ''}" onclick="markAsRead(${n.id})">
                    <div class="notification-icon">
                        ${n.type === 'answer' ? '💬' : n.type === 'best_answer' ? '🏆' : n.type === 'invitation' ? '📨' : '📢'}
                    </div>
                    <div class="notification-content">
                        <div class="notification-text">${escapeHtml(n.content)}</div>
                        <div class="notification-time">${n.created_at}</div>
                    </div>
                </div>
            `).join('') || '<div class="card"><p>暂无通知</p></div>';
        });
}

function markAsRead(notificationId) {
    apiRequest('/api/mark-read', 'POST', { id: notificationId })
        .then(() => {
            loadNotifications();
        });
}

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

document.addEventListener('DOMContentLoaded', function() {
    if (window.location.pathname === '/' || window.location.pathname === '/index.html') {
        checkAuth();
        loadQuestions();
        loadHotTags();
    }
});

document.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && e.target.id === 'searchInput') {
        searchQuestions();
    }
});
