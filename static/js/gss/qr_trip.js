/* Trang tài xế mở từ QR: xem lệnh, ghi chú điểm đến/cấm đường, đổi bước, tải chứng từ, quét kiện hàng lẻ. */
(function () {
  'use strict';
  var el = G.el, token = location.pathname.split('/').filter(Boolean)[1] || '';
  var API = '/api/qr/t/' + encodeURIComponent(token) + '/';
  var main = document.getElementById('main'), state = null, gps = null;
  // Vị trí (nếu tài xế cho phép) gắn vào ảnh chứng từ và mốc qua trạm – không bắt buộc
  if (navigator.geolocation) navigator.geolocation.getCurrentPosition(function (p) { gps = { lat: p.coords.latitude, lng: p.coords.longitude }; }, function () {}, { maximumAge: 300000, timeout: 8000 });
  function stamp(fd, source) {
    fd.append('device_time', new Date().toISOString());
    if (source) fd.append('capture_source', source);
    if (gps) { fd.append('lat', gps.lat.toFixed(6)); fd.append('lng', gps.lng.toFixed(6)); }
    return fd;
  }

  function load() {
    return G.api(API).then(function (j) { state = j.data; render(); })
      .catch(function (e) { G.clear(main).append(el('div', 'card center', e.status === 404 ? 'Mã QR không đúng hoặc đã bị vô hiệu hóa. Hãy liên hệ điều vận.' : e.message)); });
  }

  function kv(label, value) { var d = el('div'); d.append(el('div', 'mut small', label), el('div', 'b', value || '—')); return d; }
  function note(title, text) { var n = el('div', 'note'); n.append(el('b', null, title), document.createTextNode(text)); return n; }

  function render() {
    var s = state, frag = document.createDocumentFragment();
    document.title = 'Lệnh ' + s.trip_code;
    document.getElementById('t-title').textContent = 'Lệnh ' + s.trip_code;

    // 1. Lưu ý quan trọng nhất đặt lên đầu
    if (s.is_twin_container) {
      var twinMsg = 'Chuyến xe kéo 2 Container (2x20ft): ' + (s.container_number || 'Cont 1') + ' và ' + (s.container_number_2 || 'Cont 2') + '. Bác tài lưu ý chụp đủ chứng từ giao nhận riêng biệt cho từng container tương ứng.';
      frag.append(note('LƯU Ý XE KÉO 2 CONT (2x20ft)', twinMsg));
    }
    var contNote = [s.driver_note, s.vendor_note].filter(Boolean).join(' · ');
    var hasNote = !!(contNote || s.special_notes || s.destination_notes || s.road_restrictions);
    if (contNote) { var vn = note('Ghi chú cho cont này', contNote); vn.id = 'ghi-chu'; frag.append(vn); }
    if (s.special_notes) { var sn = note('Ghi chú Điều vận', s.special_notes); if (!contNote) sn.id = 'ghi-chu'; frag.append(sn); }
    if (s.destination_notes) frag.append(note('Lưu ý điểm đến', s.destination_notes));
    if (s.road_restrictions) frag.append(note('Cấm đường / giờ cấm tải', s.road_restrictions));
    if (hasNote && !frag.querySelector('#ghi-chu')) { var firstNote = frag.querySelector('.note'); if (firstNote) firstNote.id = 'ghi-chu'; }
    if (s.delivery_opening_hours) frag.append(note('Giờ nhận hàng tại nơi giao', s.delivery_opening_hours));

    // 2. Thông tin chuyến
    var info = el('section', 'card stack');
    var head = el('div', 'row between');
    head.append(el('div', 'b mono', s.container_number || '(chưa có số cont)'), el('span', 'pill p-info', s.step_label));
    info.append(head);
    if (s.swap_label) info.append(el('div', 'pill p-warn', s.swap_label));
    var g = el('div', 'fields');
    [['Nhận', s.pickup_location], ['Giao', s.delivery_location], ['Hạ rỗng', s.dropoff_location], ['Xe', s.tractor_plate + (s.trailer_plate ? ' / ' + s.trailer_plate : '')],
     ['Seal', s.seal_number], ['Loại cont', s.container_type]].forEach(function (p) { g.append(kv(p[0], p[1])); });
    info.append(g, el('div', 'row'));
    info.lastChild.append(G.demdetPill('DEM', s.dem), G.demdetPill('DET', s.det));
    if (hasNote) {
      var jump = el('button', 'btn', 'Xem ghi chú');
      jump.type = 'button';
      jump.addEventListener('click', function () {
        var n = document.getElementById('ghi-chu');
        if (n) { n.scrollIntoView({ behavior: 'smooth', block: 'center' }); n.style.outline = '3px solid #f59e0b'; setTimeout(function () { n.style.outline = ''; }, 1800); }
      });
      info.lastChild.append(jump);
    }
    // Liên hệ nhanh: điều phối và kho giao (chạm là gọi)
    var calls = [['Điều phối', s.dispatcher_name, s.dispatcher_phone], ['Kho giao', '', s.warehouse_phone]].filter(function (c) { return c[2]; });
    if (calls.length) {
      var crow = el('div', 'row');
      calls.forEach(function (c) {
        var a = el('a', 'btn', '☎ ' + c[0] + (c[1] && c[1] !== 'Hotline' ? ' ' + c[1] : '') + ': ' + c[2]);
        a.href = 'tel:' + String(c[2]).replace(/[^\d+]/g, '');
        crow.append(a);
      });
      info.append(crow);
    }
    frag.append(info);

    // 3. Tiến độ
    var steps = el('div', 'steps'), idx = s.steps.map(function (x) { return x.key; }).indexOf(s.step);
    s.steps.forEach(function (st, i) { steps.append(el('span', i < idx ? 'done' : i === idx ? 'cur' : '', st.label)); });
    var prog = el('section', 'card'); prog.append(el('h2', null, 'Tiến độ'), steps); frag.append(prog);

    // 4. Yêu cầu bổ sung / trạng thái chứng từ, rồi hành động chính
    var rc = requestsCard(); if (rc) frag.append(rc);
    if (s.locked) {
      frag.append(el('div', 'card center b', s.step === 'CANCELLED' ? 'Chuyến đã hủy.' : 'Chuyến đã hoàn tất. Cảm ơn anh/chị!'));
    } else if (s.action) frag.append(actionCard(s.action));

    // 5. Hàng lẻ có seal
    if (s.packages && s.packages.length) frag.append(packagesCard());
    // 6. Qua trạm / bãi (Đã bỏ kê chi phí do thuê trọn gói Vendor)
    if (!s.locked && s.step !== 'READY') frag.append(checkpointCard());
    G.clear(main).append(frag);
  }

  function compressImageFile(file) {
    return new Promise(function (resolve) {
      if (!file || !file.type || !file.type.startsWith('image/')) {
        return resolve(file);
      }
      var reader = new FileReader();
      reader.onload = function (e) {
        var img = new Image();
        img.onload = function () {
          var maxW = 1600, maxH = 1600;
          var w = img.width, h = img.height;
          if (w > maxW || h > maxH) {
            if (w > h) {
              h = Math.round((h * maxW) / w);
              w = maxW;
            } else {
              w = Math.round((w * maxH) / h);
              h = maxH;
            }
          }
          var canvas = document.createElement('canvas');
          canvas.width = w;
          canvas.height = h;
          var ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, w, h);
          canvas.toBlob(function (blob) {
            if (!blob) return resolve(file);
            var safeName = (file.name || 'photo.jpg').replace(/\.[^.]+$/, '') + '.jpg';
            var compressed = new File([blob], safeName, { type: 'image/jpeg', lastModified: Date.now() });
            resolve(compressed);
          }, 'image/jpeg', 0.82);
        };
        img.onerror = function () { resolve(file); };
        img.src = e.target.result;
      };
      reader.onerror = function () { resolve(file); };
      reader.readAsDataURL(file);
    });
  }

  // Nút chụp chứng từ theo (chặng, loại): tải đúng loại vào đúng chặng, rồi làm mới trạng thái
  function typeButtons(stage) {
    return ((state.stage_doc_types || {})[stage] || []).map(function (t) {
      return { key: t.key, label: '📷 Chụp ' + t.label + (t.required ? ' (Bắt buộc)' : '') };
    });
  }

  function docButton(stage, docItem) {
    var docBtn = el('button', 'btn sec', docItem.label);
    docBtn.type = 'button';
    docBtn.style.textAlign = 'left';
    docBtn.style.padding = '10px 14px';
    docBtn.style.fontSize = '13px';
    var fileInp = el('input');
    fileInp.type = 'file';
    fileInp.accept = 'image/*';
    fileInp.setAttribute('capture', 'environment');
    fileInp.className = 'hidden';
    fileInp.onchange = function () {
      var rawFiles = Array.from(fileInp.files || []);
      if (!rawFiles.length) return;
      docBtn.disabled = true;
      docBtn.textContent = 'Đang xử lý & tối ưu ảnh…';
      Promise.all(rawFiles.map(compressImageFile)).then(function (files) {
        var fd = stamp(new FormData(), state.staff ? 'staff_upload' : 'camera');
        fd.append('stage', stage);
        fd.append('document_type', docItem.key);
        files.forEach(function (f) { fd.append('files', f, f.name); });
        docBtn.textContent = 'Đang tải ảnh lên…';
        return G.api('/api/qr/t/' + encodeURIComponent(token) + '/attachments/', { method: 'POST', body: fd });
      }).then(function (j) {
        state.counts = j.counts || state.counts; state.action = j.action; state.doc_requests = j.doc_requests || []; state.doc_review = j.doc_review || state.doc_review;
        G.toast('Đã tải lên ' + docItem.label.replace('📷 Chụp ', ''), 'ok'); load();
      }).catch(function (e) {
        G.toast(e.message || 'Lỗi tải ảnh', 'bad');
        docBtn.disabled = false;
        docBtn.textContent = docItem.label;
      });
    };
    docBtn.onclick = function () { fileInp.click(); };
    return [docBtn, fileInp];
  }

  // Điều vận trả lại chứng từ: hiện lý do + nút chụp lại đúng loại, đúng chặng
  function requestsCard() {
    var reqs = state.doc_requests || [], rv = state.doc_review || {};
    if (!reqs.length && !(rv.pending || rv.verified)) return null;
    var card = el('section', 'card stack');
    if (reqs.length) {
      card.append(el('h2', null, 'Điều vận yêu cầu bổ sung chứng từ'));
      reqs.forEach(function (r) {
        var box = el('div', 'note');
        box.append(el('b', null, r.type_label + ' (' + r.stage_label + ')'), document.createTextNode(' — ' + r.reason));
        card.append(box);
        docButton(r.stage, { key: r.type, label: '📷 Chụp lại ' + r.type_label }).forEach(function (n) { card.append(n); });
      });
    } else {
      card.append(el('h2', null, 'Chứng từ đã gửi'));
    }
    var line = [];
    if (rv.pending) line.push('chờ đối chiếu ' + rv.pending);
    if (rv.verified) line.push('đã duyệt ' + rv.verified);
    if (line.length) card.append(el('div', 'small mut', 'Trạng thái: ' + line.join(' · ')));
    return card;
  }

  function actionCard(a) {
    var card = el('section', 'card stack'), fields = {};
    card.append(el('h2', null, 'Bước tiếp theo: ' + a.label));
    if (a.needs_container_number) {
      var w = el('div'), l = el('label', 'f', 'Số container *'), i = el('input', 'in mono'); i.autocapitalize = 'characters'; i.maxLength = 30;
      l.htmlFor = i.id = 'f-cont'; w.append(l, i); card.append(w); fields.container_number = i;
    }
    if (a.needs_files) {
      // Loại chứng từ của chặng do máy chủ cấp (loại đầu = bắt buộc); chọn loại nào thì lưu đúng loại + đúng chặng
      var docs = typeButtons(a.stage);
      var stageTitle = { PICKUP: 'Nhận cont / hàng', DELIVERY: 'Giao hàng tại kho', EMPTY_RETURN: 'Hạ rỗng / hạ bãi' }[a.stage] || '';
      var box = el('div', 'stack');
      box.style.background = '#f8fafc';
      box.style.padding = '12px';
      box.style.borderRadius = '12px';
      box.style.border = '1px solid #e2e8f0';
      box.append(el('div', 'b small', 'Chứng từ bắt buộc cho chặng: ' + stageTitle));
      var count = state.counts[a.stage] || 0;
      box.append(el('div', 'small ' + (count > 0 ? 'okmsg' : 'err'), count > 0 ? ('✓ Đã tải ' + count + ' chứng từ hợp lệ') : '⚠ Bác tài cần chụp chứng từ để mở nút xác nhận bước'));

      var btnGrid = el('div', 'stack');
      docs.forEach(function (docItem) { docButton(a.stage, docItem).forEach(function (n) { btnGrid.append(n); }); });
      box.append(btnGrid);
      card.append(box);
    }
    var swap = null;
    if (a.allows_swap) {
      var chk = el('label', 'row'), cb = el('input'); cb.type = 'checkbox'; cb.style.width = cb.style.height = '24px';
      chk.append(cb, el('span', 'b', 'Đổi số cont hạ rỗng (hạ vỏ khác)'));
      var box = el('div', 'stack hidden'), n = el('input', 'in mono'), r = el('input', 'in');
      n.placeholder = 'Số cont thực tế hạ rỗng'; n.autocapitalize = 'characters'; r.placeholder = 'Lý do đổi vỏ (bắt buộc)';
      box.append(n, r); cb.onchange = function () { box.classList.toggle('hidden', !cb.checked); };
      card.append(chk, box); swap = { cb: cb, n: n, r: r };
    }
    var msg = el('div', 'err'), btn = el('button', 'btn big', a.label); btn.type = 'button';
    btn.disabled = !a.ready;
    if (!a.ready) card.append(el('div', 'small mut', 'Hãy tải ít nhất 1 chứng từ để mở nút chuyển bước.'));
    btn.onclick = function () {
      var origLabel = btn.textContent;
      msg.textContent = ''; btn.disabled = true; btn.textContent = 'Đang xác nhận…';
      var body = { to: a.to, fields: {} };
      if (fields.container_number) body.fields.container_number = fields.container_number.value;
      if (swap && swap.cb.checked) body.swap = { new_number: swap.n.value, reason: swap.r.value };
      G.api(API + 'step/', { method: 'POST', body: body }).then(function (j) {
        G.toast(j.message, 'ok'); return load();
      }).catch(function (e) {
        if (!e.status && !navigator.onLine && G.offlineQueue) {
          return G.offlineQueue.enqueue(API + 'step/', { method: 'POST', body: body }).then(function () {
            G.toast('Mất sóng – đã lưu tạm xác nhận bước, sẽ tự đồng bộ khi có mạng.', 'ok');
          });
        }
        msg.textContent = e.message; btn.disabled = false; btn.textContent = origLabel;
      });
    };
    card.append(msg, btn);
    return card;
  }

  // ----- hàng lẻ -----
  function packagesCard() {
    var s = state, sum = s.package_summary, card = el('section', 'card stack');
    var phase = ['READY', 'ARRIVED_AT_PICKUP'].indexOf(s.step) >= 0 ? 'PICKUP' : 'DELIVERY';
    card.append(el('h2', null, 'Kiện hàng lẻ có seal — bốc ' + sum.loaded + '/' + sum.total + ' · giao ' + sum.delivered + '/' + sum.total));
    if (sum.problem) card.append(el('div', 'pill p-bad', sum.problem + ' kiện có vấn đề (hỏng/thiếu/sai seal)'));
    var tw = el('div', 'tw'), t = el('table');
    var hr = el('tr'); ['Kiện', 'Seal', 'Tình trạng'].forEach(function (h) { hr.append(el('th', null, h)); }); t.append(hr);
    s.packages.forEach(function (p) {
      var tr = el('tr'), cls = p.status === 'DELIVERED' ? 'p-ok' : (p.status === 'DAMAGED' || p.status === 'MISSING') ? 'p-bad' : p.status === 'CREATED' ? 'p-none' : 'p-info';
      tr.append(el('td', null, p.index + '/' + p.total), el('td', 'mono', p.seal_number)); var td = el('td'); td.append(el('span', 'pill ' + cls, p.status_label)); tr.append(td); t.append(tr);
    });
    tw.append(t); card.append(tw);
    var area = el('div'), btn = el('button', 'btn big', phase === 'PICKUP' ? 'Quét kiện khi bốc lên xe' : 'Quét kiện khi giao');
    btn.type = 'button';
    btn.onclick = function () {
      btn.classList.add('hidden');
      var sc = G.scanner(area, function (text) { sc.stop(); onPackageScanned(text, phase, area, btn); }, function (e) { G.clear(area).append(el('div', 'err', e.message)); btn.classList.remove('hidden'); });
    };
    card.append(btn, area);
    return card;
  }

  function onPackageScanned(text, phase, area, btn) {
    var tok = G.tokenFromQr(text);
    if (!tok || tok.charAt(0) !== 'P') { G.clear(area).append(el('div', 'err', 'Đây không phải tem QR của kiện hàng.')); btn.classList.remove('hidden'); return; }
    var box = el('div', 'stack'), seal = el('input', 'in mono'), dmg = el('input'), lab = el('label', 'row');
    seal.placeholder = 'Nhập số seal đọc trên kiện'; seal.autocapitalize = 'characters';
    dmg.type = 'checkbox'; dmg.style.width = dmg.style.height = '24px'; lab.append(dmg, el('span', null, 'Seal rách / kiện hỏng'));
    var msg = el('div'), ok = el('button', 'btn big', 'Xác nhận kiện'); ok.type = 'button';
    ok.onclick = function () {
      ok.disabled = true;
      G.api('/api/qr/p/' + encodeURIComponent(tok) + '/scan/', { method: 'POST', body: { phase: phase, seal_seen: seal.value, damaged: dmg.checked, trip_token: token } })
        .then(function (j) {
          var bad = j.result === 'FAIL'; G.toast(bad ? 'CẢNH BÁO: ' + j.warnings.join(' ') : (j.warnings[0] || 'Kiện hợp lệ ✓'), bad ? 'bad' : 'ok');
          if (navigator.vibrate) navigator.vibrate(bad ? [200, 100, 200] : 60);
          return load();
        }).catch(function (e) { msg.className = 'err'; msg.textContent = e.message; ok.disabled = false; });
    };
    var info = el('div', 'b', 'Đã đọc tem kiện. ' + (phase === 'DELIVERY' ? 'Đối chiếu số seal thực tế trên kiện:' : 'Xác nhận bốc kiện lên xe.'));
    box.append(info); if (phase === 'DELIVERY') box.append(seal); box.append(lab, msg, ok);
    G.clear(area).append(box);
  }


  function checkpointCard() {
    var card = el('section', 'card stack'), sel = el('select', 'in'), other = el('input', 'in');
    card.append(el('h2', null, 'Qua trạm / bãi'));
    sel.setAttribute('aria-label', 'Trạm hoặc bãi'); other.placeholder = 'Tên trạm / bãi khác'; other.className = 'in hidden';
    sel.append(new Option('— Chọn nơi đang qua —', ''));
    (state.checkpoint_places || []).concat(['Kho Sóng Thần', 'Nhà máy']).forEach(function (p) { sel.append(new Option(p, p)); });
    sel.append(new Option('Nơi khác…', '__other'));
    sel.onchange = function () { other.classList.toggle('hidden', sel.value !== '__other'); };
    var btn = el('button', 'btn', 'Ghi nhận đã qua'); btn.type = 'button';
    btn.onclick = function () {
      var place = sel.value === '__other' ? other.value.trim() : sel.value;
      if (!place) { G.toast('Chọn nơi đang qua.', 'bad'); return; }
      btn.disabled = true;
      var fd = stamp(new FormData(), ''); fd.append('place', place);
      G.api(API + 'checkpoint/', { method: 'POST', body: fd })
        .then(function (j) { G.toast(j.message, 'ok'); sel.value = ''; })
        .catch(function (e) {
          if (!e.status && !navigator.onLine && G.offlineQueue) {
            return G.offlineQueue.enqueue(API + 'checkpoint/', { method: 'POST', body: fd }).then(function () {
              G.toast('Mất sóng – đã lưu tạm mốc qua trạm, sẽ tự đồng bộ khi có mạng.', 'ok'); sel.value = '';
            });
          }
          G.toast(!e.status && !navigator.onLine ? 'Mất sóng – thử lại khi có mạng.' : e.message, 'bad');
        })
        .then(function () { btn.disabled = false; });
    };
    card.append(sel, other, btn);
    return card;
  }

  // Phần Kê chi phí đã gỡ bỏ hoàn toàn theo nghiệp vụ thuê trọn gói Vendor

  load();
})();
