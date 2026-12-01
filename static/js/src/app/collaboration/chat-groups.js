// ==========================================================================
// NHÓM CHAT CHỦ ĐỘNG: tạo nhóm, nhóm cho công việc, thành viên, rời / giải tán
// Nhóm không tự sinh: người dùng tự tạo (Chat > Tạo nhóm) hoặc từ chi tiết công việc.
// ==========================================================================

let chatGroupState = {
    mode: 'create',        // 'create' | 'task' | 'members'
    roomId: null,
    task: null,
    selected: new Set(),   // user_id đang chọn
    locked: new Set(),     // user_id bắt buộc (thuộc công việc), không bỏ chọn được
    existing: new Set(),   // user_id đã trong nhóm (chế độ members)
    users: [],
    canManage: false,
    ownerId: null,
    busy: false,
};

function openChatRoomById(roomId) {
    const room = chatRoomsCache[roomId];
    openChatRoom(roomId, room ? room.name : 'Nhóm chat');
}

function _chatGroupEl(id) {
    return document.getElementById(id);
}

function _chatGroupShow(id, visible) {
    const el = _chatGroupEl(id);
    if (el) el.classList.toggle('hidden', !visible);
}

async function openChatGroupModal(mode, opts = {}) {
    const modal = _chatGroupEl('modal-chat-group');
    if (!modal) return;

    chatGroupState = {
        mode,
        roomId: opts.roomId || null,
        task: opts.task || null,
        selected: new Set(),
        locked: new Set(),
        existing: new Set(),
        users: [],
        canManage: false,
        ownerId: null,
        busy: false,
    };
    const myId = Number(window.CURRENT_USER?.id) || null;

    const nameInput = _chatGroupEl('chat-group-name');
    const searchInput = _chatGroupEl('chat-group-search');
    if (searchInput) searchInput.value = '';
    _chatGroupShow('chat-group-btn-leave', false);
    _chatGroupShow('chat-group-btn-dissolve', false);
    _chatGroupShow('chat-group-current-box', false);

    const submitBtn = _chatGroupEl('chat-group-btn-submit');
    const titleEl = _chatGroupEl('chat-group-modal-title');
    const pickLabel = _chatGroupEl('chat-group-pick-label');

    if (mode === 'task' && chatGroupState.task) {
        const t = chatGroupState.task;
        titleEl.textContent = 'Tạo nhóm chat cho công việc';
        pickLabel.textContent = 'Thành viên (người giao, người nhận, người theo dõi được thêm sẵn)';
        submitBtn.textContent = 'Tạo nhóm';
        _chatGroupShow('chat-group-name-box', true);
        _chatGroupShow('chat-group-pick-box', true);
        _chatGroupShow('chat-group-btn-submit', true);
        nameInput.value = `${t.code || ''} - ${t.title || ''}`.trim();
        [t.reporter, t.assignee, ...(t.followers || [])].forEach(id => {
            const n = Number(id);
            if (n && n !== myId) {
                chatGroupState.selected.add(n);
                chatGroupState.locked.add(n);
            }
        });
    } else if (mode === 'members') {
        titleEl.textContent = 'Thành viên nhóm';
        pickLabel.textContent = 'Thêm thành viên';
        submitBtn.textContent = 'Thêm thành viên';
        _chatGroupShow('chat-group-name-box', false);
        _chatGroupShow('chat-group-pick-box', false);
        _chatGroupShow('chat-group-btn-submit', false);
    } else {
        titleEl.textContent = 'Tạo nhóm chat';
        pickLabel.textContent = 'Chọn thành viên';
        submitBtn.textContent = 'Tạo nhóm';
        _chatGroupShow('chat-group-name-box', true);
        _chatGroupShow('chat-group-pick-box', true);
        _chatGroupShow('chat-group-btn-submit', true);
        nameInput.value = '';
    }

    modal.classList.remove('hidden');

    chatGroupState.users = (await ensureOfficeDirectoryLoaded()) || [];
    if (mode === 'members') {
        await refreshChatGroupMembers();
    } else {
        renderChatGroupPicker();
        if (nameInput && window.innerWidth >= 1024) setTimeout(() => nameInput.focus(), 80);
    }
}

function closeChatGroupModal() {
    _chatGroupShow('modal-chat-group', false);
}

function renderChatGroupPicker() {
    const listEl = _chatGroupEl('chat-group-pick-list');
    if (!listEl) return;
    const myId = Number(window.CURRENT_USER?.id) || null;
    const kw = (_chatGroupEl('chat-group-search')?.value || '').toLowerCase().trim();

    const rows = chatGroupState.users.filter(u => {
        const id = Number(u.user_id);
        if (id === myId || chatGroupState.existing.has(id)) return false;
        if (!kw) return true;
        return (u.full_name || '').toLowerCase().includes(kw) || (u.department_name || '').toLowerCase().includes(kw);
    });

    if (rows.length === 0) {
        listEl.innerHTML = '<div class="p-3 text-center text-slate-400 text-xs">Không tìm thấy nhân viên phù hợp.</div>';
    } else {
        listEl.innerHTML = rows.map(u => {
            const id = Number(u.user_id);
            const locked = chatGroupState.locked.has(id);
            return `
                <label class="flex items-center gap-2.5 px-3 py-2 min-h-[44px] lg:min-h-[36px] ${locked ? 'bg-teal-50/50' : 'hover:bg-teal-50/60 cursor-pointer'}">
                    <input type="checkbox" class="w-4 h-4 accent-teal-700 shrink-0" ${chatGroupState.selected.has(id) ? 'checked' : ''} ${locked ? 'disabled' : ''} onchange="toggleChatGroupMember(${id}, this.checked)">
                    <span class="min-w-0 flex-1">
                        <span class="block text-xs font-bold text-slate-800 truncate">${escapeHtml(u.full_name || '')}</span>
                        <span class="block text-[10.5px] text-slate-400 truncate">${escapeHtml(u.department_name || 'Văn phòng')}${locked ? ' - thuộc công việc' : ''}</span>
                    </span>
                </label>`;
        }).join('');
    }

    const hint = _chatGroupEl('chat-group-selected-hint');
    if (hint) {
        const extra = chatGroupState.selected.size - chatGroupState.locked.size;
        hint.textContent = chatGroupState.mode === 'task'
            ? `${chatGroupState.locked.size} thành viên thuộc công việc, chọn thêm ${extra} người.`
            : `Đã chọn ${chatGroupState.selected.size} thành viên (bạn là chủ nhóm).`;
    }
}

function toggleChatGroupMember(userId, checked) {
    if (chatGroupState.locked.has(userId)) return;
    if (checked) chatGroupState.selected.add(userId);
    else chatGroupState.selected.delete(userId);
    renderChatGroupPicker();
}

async function refreshChatGroupMembers() {
    const roomId = chatGroupState.roomId;
    if (!roomId) return;
    try {
        const res = await authFetch(`/api/collaboration/chat/rooms/${roomId}/members/`, { headers: getAuthHeaders() });
        const json = await res.json();
        if (!json.success) {
            showToast('error', json.message || 'Không tải được danh sách thành viên.');
            closeChatGroupModal();
            return;
        }
        applyChatGroupMembers(json);
    } catch (e) {
        console.error('Error loading chat members:', e);
    }
}

function applyChatGroupMembers(json) {
    const myId = Number(window.CURRENT_USER?.id) || null;
    chatGroupState.canManage = !!json.can_manage;
    chatGroupState.ownerId = json.owner_id;
    chatGroupState.existing = new Set((json.members || []).map(m => Number(m.id)));
    chatGroupState.selected = new Set();

    _chatGroupShow('chat-group-current-box', true);
    const listEl = _chatGroupEl('chat-group-current-list');
    listEl.innerHTML = (json.members || []).map(m => `
        <div class="flex items-center justify-between gap-2 px-3 py-1.5 min-h-[40px] bg-slate-50 rounded-xl border border-slate-100">
            <span class="min-w-0">
                <span class="block text-xs font-bold text-slate-800 truncate">${escapeHtml(m.full_name || m.username)}${m.is_owner ? ' <span class="text-teal-700 font-bold">(chủ nhóm)</span>' : ''}</span>
                <span class="block text-[10.5px] text-slate-400 truncate">${escapeHtml(m.department || 'Văn phòng')}</span>
            </span>
            ${json.can_manage && !m.is_owner ? `<button type="button" onclick="removeChatGroupMember(${Number(m.id)})" class="px-2.5 min-h-[44px] lg:min-h-[32px] text-rose-700 hover:bg-rose-50 rounded-lg text-[11px] font-bold cursor-pointer shrink-0">Bớt</button>` : ''}
        </div>
    `).join('');

    _chatGroupShow('chat-group-pick-box', chatGroupState.canManage);
    _chatGroupShow('chat-group-btn-submit', chatGroupState.canManage);
    _chatGroupShow('chat-group-btn-dissolve', chatGroupState.canManage);
    _chatGroupShow('chat-group-btn-leave', json.owner_id !== myId && chatGroupState.existing.has(myId));
    renderChatGroupPicker();
}

function openChatRoomMembers() {
    if (!chatActiveRoomId) return;
    openChatGroupModal('members', { roomId: chatActiveRoomId });
}

function _openRoomInChatWindow(room) {
    chatRoomsCache[room.id] = room;
    const win = document.getElementById('chat-floating-window');
    if (win && win.classList.contains('hidden')) toggleChatWindow();
    openChatRoom(room.id, room.name);
}

async function submitChatGroupModal() {
    const state = chatGroupState;
    if (state.busy) return;
    const btn = _chatGroupEl('chat-group-btn-submit');

    if (state.mode === 'members') {
        const ids = Array.from(state.selected);
        if (ids.length === 0) {
            showToast('warning', 'Hãy chọn thành viên cần thêm.');
            return;
        }
        state.busy = true;
        try {
            const res = await authFetch(`/api/collaboration/chat/rooms/${state.roomId}/members/`, {
                method: 'POST',
                headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({ user_ids: ids })
            });
            const json = await res.json();
            if (json.success) {
                showToast('success', json.message || 'Đã thêm thành viên.');
                applyChatGroupMembers(json);
            } else {
                showToast('error', json.message || 'Không thêm được thành viên.');
            }
        } catch (e) {
            console.error('Error adding chat members:', e);
        } finally {
            state.busy = false;
        }
        return;
    }

    const name = (_chatGroupEl('chat-group-name')?.value || '').trim();
    if (!name) {
        showToast('warning', 'Vui lòng nhập tên nhóm.');
        return;
    }
    const memberIds = Array.from(state.selected);
    if (state.mode === 'create' && memberIds.length === 0) {
        showToast('warning', 'Hãy chọn ít nhất một thành viên.');
        return;
    }

    const url = state.mode === 'task'
        ? `/api/collaboration/tasks/${state.task.id}/chat-room/`
        : '/api/collaboration/chat/rooms/';
    state.busy = true;
    if (btn) btn.disabled = true;
    try {
        const res = await authFetch(url, {
            method: 'POST',
            headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({ name, member_ids: memberIds })
        });
        const json = await res.json();
        if (json.success && json.data) {
            closeChatGroupModal();
            showToast('success', json.message || 'Đã tạo nhóm chat.');
            if (state.mode === 'task' && typeof closeTaskDetailDrawer === 'function') closeTaskDetailDrawer();
            _openRoomInChatWindow(json.data);
        } else {
            showToast('error', json.message || 'Không tạo được nhóm chat.');
        }
    } catch (e) {
        console.error('Error creating chat group:', e);
        showToast('error', 'Không tạo được nhóm chat.');
    } finally {
        state.busy = false;
        if (btn) btn.disabled = false;
    }
}

async function removeChatGroupMember(userId) {
    const ok = await showConfirmModal({
        type: 'warning',
        title: 'Bớt thành viên',
        message: 'Người này sẽ không còn thấy nhóm và tin nhắn mới. Tiếp tục?',
        confirmText: 'Bớt khỏi nhóm'
    });
    if (!ok) return;
    try {
        const res = await authFetch(`/api/collaboration/chat/rooms/${chatGroupState.roomId}/members/?user_id=${userId}`, {
            method: 'DELETE',
            headers: getAuthHeaders()
        });
        const json = await res.json();
        if (json.success) {
            showToast('success', json.message || 'Đã bớt thành viên.');
            applyChatGroupMembers(json);
        } else {
            showToast('error', json.message || 'Không bớt được thành viên.');
        }
    } catch (e) {
        console.error('Error removing chat member:', e);
    }
}

async function leaveChatGroup() {
    const ok = await showConfirmModal({
        type: 'warning',
        title: 'Rời nhóm chat',
        message: 'Bạn sẽ không còn thấy nhóm này. Chủ nhóm có thể thêm bạn lại sau.',
        confirmText: 'Rời nhóm'
    });
    if (!ok) return;
    try {
        const res = await authFetch(`/api/collaboration/chat/rooms/${chatGroupState.roomId}/leave/`, {
            method: 'POST',
            headers: getAuthHeaders()
        });
        const json = await res.json();
        if (json.success) {
            closeChatGroupModal();
            showToast('success', json.message || 'Đã rời nhóm chat.');
            showChatRoomsList();
        } else {
            showToast('error', json.message || 'Không rời được nhóm.');
        }
    } catch (e) {
        console.error('Error leaving chat group:', e);
    }
}

async function dissolveChatGroup() {
    const ok = await showConfirmModal({
        type: 'danger',
        title: 'Giải tán nhóm chat',
        message: 'Nhóm sẽ biến mất với mọi thành viên và không mở lại được. Tin nhắn vẫn được lưu trữ trong hệ thống. Tiếp tục?',
        confirmText: 'Giải tán nhóm',
        icon: 'ph-bold ph-users-three text-2xl'
    });
    if (!ok) return;
    try {
        const res = await authFetch(`/api/collaboration/chat/rooms/${chatGroupState.roomId}/`, {
            method: 'DELETE',
            headers: getAuthHeaders()
        });
        const json = await res.json();
        if (json.success) {
            closeChatGroupModal();
            showToast('success', json.message || 'Đã giải tán nhóm chat.');
            showChatRoomsList();
            if (typeof currentViewingTaskId !== 'undefined' && currentViewingTaskId && typeof openTaskDetailDrawer === 'function'
                && !document.getElementById('drawer-task-detail')?.classList.contains('hidden')) {
                openTaskDetailDrawer(currentViewingTaskId);
            }
        } else {
            showToast('error', json.message || 'Không giải tán được nhóm.');
        }
    } catch (e) {
        console.error('Error dissolving chat group:', e);
    }
}

// --------------------------------------------------------------------------
// Chi tiết công việc: nút "Tạo nhóm chat cho công việc này" / "Mở nhóm chat"
// --------------------------------------------------------------------------
let chatTaskDetail = null;

function renderTaskChatRoomButton(t) {
    chatTaskDetail = t;
    const wrap = _chatGroupEl('task-drawer-chat-wrapper');
    if (!wrap) return;

    const me = Number(window.CURRENT_USER?.id) || null;
    const memberIds = [t.reporter, t.assignee, ...(t.followers || [])].map(Number).filter(Boolean);
    const u = window.CURRENT_USER || {};
    const isManager = u.is_superuser === true || Number(u.hierarchy_level) >= 80 || (u.is_department_head === true && u.department === t.department);
    const allowed = !!me && (memberIds.includes(me) || isManager);
    wrap.classList.toggle('hidden', !allowed);
    wrap.style.display = allowed ? '' : 'none';
    if (!allowed) return;

    const textEl = _chatGroupEl('btn-task-chat-room-text');
    const hintEl = _chatGroupEl('task-drawer-chat-text');
    if (t.chat_room_info) {
        if (textEl) textEl.textContent = 'Mở nhóm';
        if (hintEl) hintEl.textContent = `Nhóm chat: ${t.chat_room_info.name}`;
    } else {
        if (textEl) textEl.textContent = 'Tạo nhóm chat cho công việc này';
        if (hintEl) hintEl.textContent = 'Thảo luận riêng cho công việc này trong một nhóm chat.';
    }
}

async function onTaskChatRoomClick() {
    const t = chatTaskDetail;
    if (!t) return;
    if (!t.chat_room_info) {
        openChatGroupModal('task', { task: t });
        return;
    }
    try {
        const res = await authFetch(`/api/collaboration/tasks/${t.id}/chat-room/`, {
            method: 'POST',
            headers: getAuthHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({})
        });
        const json = await res.json();
        if (json.success && json.data) {
            if (typeof closeTaskDetailDrawer === 'function') closeTaskDetailDrawer();
            _openRoomInChatWindow(json.data);
        } else {
            showToast('error', json.message || 'Không mở được nhóm chat.');
        }
    } catch (e) {
        console.error('Error opening task chat room:', e);
    }
}
