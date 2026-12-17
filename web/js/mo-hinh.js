(function () {
  'use strict';

  var CAMERA_PRESETS = {
    iso:   { label: 'Tổng thể', yaw: -0.52, pitch: 0.42, zoom: 1.05, pan: [170, -10, 38] },
    front: { label: 'Mặt trước', yaw: 0.0, pitch: 0.08, zoom: 1.18, pan: [170, 0, 42] },
    top:   { label: 'Từ trên', yaw: 0.0, pitch: 1.46, zoom: 1.05, pan: [170, -12, 35] },
    laser: { label: 'Cụm Laser', yaw: -0.68, pitch: 0.34, zoom: 2.35, pan: [12, 0, 62] },
    ldr:   { label: 'Cụm LDR', yaw: 0.62, pitch: 0.34, zoom: 2.35, pan: [315, 0, 58] }
  };

  function decodeMesh(b64) {
    var bin = atob(b64);
    var u8 = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    var q = new Int16Array(u8.buffer);
    var v = new Float32Array(q.length * 2);
    for (var j = 0; j < q.length; j += 9) {
      var a = [q[j] / 50, q[j + 1] / 50, q[j + 2] / 50];
      var b = [q[j + 3] / 50, q[j + 4] / 50, q[j + 5] / 50];
      var c = [q[j + 6] / 50, q[j + 7] / 50, q[j + 8] / 50];
      var ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
      var vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
      var nx = uy * vz - uz * vy;
      var ny = uz * vx - ux * vz;
      var nz = ux * vy - uy * vx;
      var nl = Math.hypot(nx, ny, nz) || 1;
      nx /= nl; ny /= nl; nz /= nl;
      var base = j * 2;
      v[base]      = a[0]; v[base + 1]  = a[1]; v[base + 2]  = a[2];
      v[base + 3]  = nx;   v[base + 4]  = ny;   v[base + 5]  = nz;
      v[base + 6]  = b[0]; v[base + 7]  = b[1]; v[base + 8]  = b[2];
      v[base + 9]  = nx;   v[base + 10] = ny;   v[base + 11] = nz;
      v[base + 12] = c[0]; v[base + 13] = c[1]; v[base + 14] = c[2];
      v[base + 15] = nx;   v[base + 16] = ny;   v[base + 17] = nz;
    }
    return v;
  }

  function mulMat4(a, b) {
    var r = new Float32Array(16);
    for (var i = 0; i < 4; i++) {
      for (var j = 0; j < 4; j++) {
        var s = 0;
        for (var k = 0; k < 4; k++) s += a[k * 4 + i] * b[j * 4 + k];
        r[j * 4 + i] = s;
      }
    }
    return r;
  }

  function esc(str) {
    return String(str || '').replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  }

  function initViewer(box) {
    if (!window.MO_HINH || !window.MO_HINH.length) {
      box.textContent = 'Chưa nạp được dữ liệu mô hình 3D (mo-hinh-data.js).';
      return;
    }
    var groups = window.MO_HINH_GROUPS || [];
    var isFull = box.hasAttribute('data-full-viewer');

    box.classList.add('mo-hinh');
    if (isFull) box.classList.add('mh-full');

    box.innerHTML =
      '<div class="mh-layout">' +
        '<div class="mh-stage">' +
          '<canvas tabindex="0" role="img" aria-label="Mô hình 3D sa bàn Hermex 500mm. Kéo chuột trái xoay, cuộn phóng to/thu nhỏ, chuột phải dịch chuyển, bấm vào bộ phận xem thông số."></canvas>' +
          '<div class="mh-hud-top">' +
            '<div class="mh-presets">' +
              Object.keys(CAMERA_PRESETS).map(function (k) {
                return '<button type="button" data-cam="' + k + '">' + CAMERA_PRESETS[k].label + '</button>';
              }).join('') +
            '</div>' +
            '<div class="mh-quick">' +
              '<button type="button" data-act="zoom-in" title="Phóng to">+</button>' +
              '<button type="button" data-act="zoom-out" title="Thu nhỏ">&minus;</button>' +
              '<button type="button" data-act="toggle-panel" aria-pressed="true">Bảng chi tiết</button>' +
            '</div>' +
          '</div>' +
          '<div class="mh-hud-bottom">' +
            '<label class="mh-slider-wrap"><span>Tách lắp ráp</span>' +
              '<input type="range" data-range="explode" min="0" max="100" value="0">' +
              '<strong data-val="explode">0%</strong>' +
            '</label>' +
            '<button type="button" data-act="laser" aria-pressed="true">Tia laser</button>' +
            '<button type="button" data-act="refs" aria-pressed="true">Linh kiện ref</button>' +
            '<button type="button" data-act="show-all">Hiện tất cả</button>' +
            '<button type="button" data-act="reset-all">Đặt lại</button>' +
          '</div>' +
          '<div class="mh-tip">Kéo trái: xoay · Cuộn: phóng/thu · Shift+kéo / chuột phải: di chuyển · <strong>Click bộ phận: xem thông số</strong></div>' +
        '</div>' +
        '<aside class="mh-sidebar" aria-label="Bảng thông số và danh sách bộ phận">' +
          '<div class="mh-inspector" data-inspector>' +
            '<div class="mh-empty"><strong>Chọn 1 bộ phận trên mô hình 3D</strong><p>Bấm trực tiếp vào bất kỳ chi tiết nào (đế laser, bánh răng, trạm xoay, phễu LDR, hộp mạch...) để xem kích thước, vật liệu, vai trò và kéo dịch chuyển riêng bộ phận đó.</p></div>' +
          '</div>' +
          '<div class="mh-tree-head">' +
            '<span>Bật / Tắt từng cụm &amp; bộ phận (' + window.MO_HINH.length + ')</span>' +
          '</div>' +
          '<div class="mh-tree" data-tree></div>' +
        '</aside>' +
      '</div>';

    var cv = box.querySelector('canvas');
    var inspectorEl = box.querySelector('[data-inspector]');
    var treeEl = box.querySelector('[data-tree]');
    var explodeSlider = box.querySelector('[data-range="explode"]');
    var explodeValEl = box.querySelector('[data-val="explode"]');
    var sidebarEl = box.querySelector('.mh-sidebar');

    var gl = cv.getContext('webgl', { antialias: true, alpha: true, preserveDrawingBuffer: true });
    if (!gl) {
      box.textContent = 'Trình duyệt này không hỗ trợ WebGL để hiển thị mô hình 3D.';
      return;
    }

    function compileShader(type, src) {
      var sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      return sh;
    }

    // Main shaded program (2-light studio shading + subtle specular + selection highlight)
    var mainProg = gl.createProgram();
    gl.attachShader(mainProg, compileShader(gl.VERTEX_SHADER,
      'attribute vec3 p, n;' +
      'uniform mat4 m;' +
      'uniform vec3 o;' +
      'varying vec3 vn;' +
      'void main(){ vn = n; gl_Position = m * vec4(p + o, 1.0); }'
    ));
    gl.attachShader(mainProg, compileShader(gl.FRAGMENT_SHADER,
      'precision mediump float;' +
      'uniform vec3 c, l1, l2, vdir;' +
      'uniform float a, glow, sel;' +
      'varying vec3 vn;' +
      'void main(){' +
      '  vec3 n = normalize(vn);' +
      '  float d1 = max(dot(n, l1), 0.0);' +
      '  float d1b = max(dot(-n, l1), 0.0) * 0.45;' +
      '  float d2 = max(dot(n, l2), 0.0) * 0.42;' +
      '  float hemi = 0.28 + 0.16 * max(n.z, 0.0);' +
      '  vec3 h = normalize(l1 + vdir);' +
      '  float spec = pow(max(abs(dot(n, h)), 0.0), 22.0) * 0.22;' +
      '  vec3 lit = c * (hemi + 0.62 * max(d1, d1b) + d2) + vec3(spec);' +
      '  vec3 base = mix(lit, c * 1.15, glow);' +
      '  vec3 finalCol = mix(base, mix(base, vec3(1.0, 0.85, 0.28), 0.45) + vec3(0.12, 0.09, 0.0), sel);' +
      '  gl_FragColor = vec4(finalCol, a);' +
      '}'
    ));
    gl.linkProgram(mainProg);

    // Offscreen color-ID picking program for accurate click-to-select
    var pickProg = gl.createProgram();
    gl.attachShader(pickProg, compileShader(gl.VERTEX_SHADER,
      'attribute vec3 p;' +
      'uniform mat4 m;' +
      'uniform vec3 o;' +
      'void main(){ gl_Position = m * vec4(p + o, 1.0); }'
    ));
    gl.attachShader(pickProg, compileShader(gl.FRAGMENT_SHADER,
      'precision mediump float;' +
      'uniform vec3 idCol;' +
      'void main(){ gl_FragColor = vec4(idCol, 1.0); }'
    ));
    gl.linkProgram(pickProg);

    var locMain = {};
    ['m', 'o', 'c', 'l1', 'l2', 'vdir', 'a', 'glow', 'sel'].forEach(function (k) {
      locMain[k] = gl.getUniformLocation(mainProg, k);
    });
    var apMain = gl.getAttribLocation(mainProg, 'p');
    var anMain = gl.getAttribLocation(mainProg, 'n');

    var locPick = {
      m: gl.getUniformLocation(pickProg, 'm'),
      o: gl.getUniformLocation(pickProg, 'o'),
      idCol: gl.getUniformLocation(pickProg, 'idCol')
    };
    var apPick = gl.getAttribLocation(pickProg, 'p');

    // Picking framebuffer
    var pickFbo = gl.createFramebuffer();
    var pickTex = gl.createTexture();
    var pickRb = gl.createRenderbuffer();
    var pickW = 0, pickH = 0;

    function ensurePickBuffer(w, h) {
      if (pickW === w && pickH === h) return;
      pickW = w; pickH = h;
      gl.bindTexture(gl.TEXTURE_2D, pickTex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

      gl.bindRenderbuffer(gl.RENDERBUFFER, pickRb);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, w, h);

      gl.bindFramebuffer(gl.FRAMEBUFFER, pickFbo);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pickTex, 0);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, pickRb);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }

    var parts = window.MO_HINH.map(function (p, idx) {
      var verts = decodeMesh(p.v);
      var buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
      var ex = p.explode || [0, 0, 35];
      var exLen = Math.hypot(ex[0], ex[1], ex[2]) || 1;
      return {
        id: idx + 1,
        ten: p.ten,
        meta: p,
        buf: buf,
        count: verts.length / 6,
        color: p.mau || [0.5, 0.55, 0.7],
        alpha: typeof p.alpha === 'number' ? p.alpha : 1.0,
        explode: ex,
        axis: [ex[0] / exLen, ex[1] / exLen, ex[2] / exLen],
        visible: true,
        customOffset: 0 // mm doc theo truc thao lap rieng cua bo phan
      };
    });

    var partByName = {};
    parts.forEach(function (p) { partByName[p.ten] = p; });

    // State
    var yaw = CAMERA_PRESETS.iso.yaw;
    var pitch = CAMERA_PRESETS.iso.pitch;
    var zoom = CAMERA_PRESETS.iso.zoom;
    var pan = CAMERA_PRESETS.iso.pan.slice();
    var targetExplode = 0;
    var curExplode = 0;
    var showLaser = true;
    var showRefs = true;
    var selectedPart = null;
    var focusedGroup = null;
    var rafPending = false;
    var lastMvp = null;

    function getPartOffset(p) {
      var ex = p.explode;
      var c = p.customOffset;
      return [
        ex[0] * curExplode + p.axis[0] * c,
        ex[1] * curExplode + p.axis[1] * c,
        ex[2] * curExplode + p.axis[2] * c
      ];
    }

    function isPartRendered(p) {
      if (!p.visible) return false;
      if (p.ten === 'ref_tia_laser' && (!showLaser || curExplode > 0.08)) return false;
      if (p.meta.kind === 'ref' && !showRefs) return false;
      return true;
    }

    function computeMvp(w, h) {
      var asp = w / h;
      var fov = 0.50;
      var f = 1 / Math.tan(fov * 0.5);
      var dist = Math.max(
        (320 + 45 * curExplode) / (asp * Math.tan(fov * 0.5)),
        (160 + 55 * curExplode) / Math.tan(fov * 0.5)
      ) / zoom;
      var cy = Math.cos(yaw), sy = Math.sin(yaw);
      var cp = Math.cos(pitch), sp = Math.sin(pitch);
      var T = [
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, 0,
        -pan[0], -pan[1], -(pan[2] + 22 * curExplode), 1
      ];
      var Rz = [
        cy, sy, 0, 0,
        -sy, cy, 0, 0,
        0, 0, 1, 0,
        0, 0, 0, 1
      ];
      var Rx = [
        1, 0, 0, 0,
        0, sp, -cp, 0,
        0, cp, sp, 0,
        0, 0, -dist, 1
      ];
      var near = 8, far = 7000;
      var P = [
        f / asp, 0, 0, 0,
        0, f, 0, 0,
        0, 0, (far + near) / (near - far), -1,
        0, 0, 2 * far * near / (near - far), 0
      ];
      return mulMat4(P, mulMat4(Rx, mulMat4(Rz, T)));
    }

    function render() {
      rafPending = false;
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      var w = Math.round(cv.clientWidth * dpr);
      var h = Math.round(cv.clientHeight * dpr);
      if (!w || !h) return;
      if (cv.width !== w || cv.height !== h) {
        cv.width = w;
        cv.height = h;
      }
      if (Math.abs(targetExplode - curExplode) > 0.002) {
        curExplode += (targetExplode - curExplode) * 0.18;
        scheduleRender();
      } else {
        curExplode = targetExplode;
      }

      lastMvp = computeMvp(w, h);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, w, h);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

      gl.useProgram(mainProg);
      gl.enableVertexAttribArray(apMain);
      gl.enableVertexAttribArray(anMain);
      gl.uniformMatrix4fv(locMain.m, false, lastMvp);
      gl.uniform3f(locMain.l1, 0.48, -0.58, 0.66);
      gl.uniform3f(locMain.l2, -0.62, 0.45, 0.35);
      var vx = Math.sin(yaw) * Math.cos(pitch);
      var vy = -Math.cos(yaw) * Math.cos(pitch);
      var vz = Math.sin(pitch);
      gl.uniform3f(locMain.vdir, vx, vy, vz);

      // Ve vat duc truoc, vat ban trong suot sau
      var drawList = parts.filter(isPartRendered).sort(function (a, b) {
        var aa = (focusedGroup && a.meta.group !== focusedGroup) ? 0.14 : a.alpha;
        var ba = (focusedGroup && b.meta.group !== focusedGroup) ? 0.14 : b.alpha;
        return ba - aa;
      });

      drawList.forEach(function (p) {
        var dimmed = focusedGroup && p.meta.group !== focusedGroup;
        var isSel = selectedPart === p;
        var off = getPartOffset(p);
        var a = dimmed ? 0.12 : p.alpha;
        gl.uniform3f(locMain.o, off[0], off[1], off[2]);
        gl.uniform3fv(locMain.c, p.color);
        gl.uniform1f(locMain.a, a);
        gl.uniform1f(locMain.glow, p.meta.kind === 'laser' ? 1.0 : 0.0);
        gl.uniform1f(locMain.sel, isSel ? 1.0 : 0.0);
        gl.depthMask(a >= 0.95);
        gl.bindBuffer(gl.ARRAY_BUFFER, p.buf);
        gl.vertexAttribPointer(apMain, 3, gl.FLOAT, false, 24, 0);
        gl.vertexAttribPointer(anMain, 3, gl.FLOAT, false, 24, 12);
        gl.drawArrays(gl.TRIANGLES, 0, p.count);
      });
      gl.depthMask(true);
    }

    function pickAt(clientX, clientY) {
      var rect = cv.getBoundingClientRect();
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      var w = cv.width, h = cv.height;
      if (!w || !h || !lastMvp) return null;
      var px = Math.round((clientX - rect.left) * dpr);
      var py = Math.round((rect.height - (clientY - rect.top)) * dpr);
      if (px < 0 || py < 0 || px >= w || py >= h) return null;

      ensurePickBuffer(w, h);
      gl.bindFramebuffer(gl.FRAMEBUFFER, pickFbo);
      gl.viewport(0, 0, w, h);
      gl.disable(gl.BLEND);
      gl.enable(gl.DEPTH_TEST);
      gl.depthMask(true);
      gl.clearColor(0, 0, 0, 1);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

      gl.useProgram(pickProg);
      gl.disableVertexAttribArray(anMain);
      gl.enableVertexAttribArray(apPick);
      gl.uniformMatrix4fv(locPick.m, false, lastMvp);

      parts.forEach(function (p) {
        if (!isPartRendered(p)) return;
        var off = getPartOffset(p);
        var id = p.id;
        gl.uniform3f(locPick.o, off[0], off[1], off[2]);
        gl.uniform3f(locPick.idCol, (id & 255) / 255, ((id >> 8) & 255) / 255, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, p.buf);
        gl.vertexAttribPointer(apPick, 3, gl.FLOAT, false, 24, 0);
        gl.drawArrays(gl.TRIANGLES, 0, p.count);
      });

      var pixel = new Uint8Array(4);
      gl.readPixels(px, py, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      var pickedId = pixel[0] + (pixel[1] << 8);
      if (pickedId > 0 && pickedId <= parts.length) {
        return parts[pickedId - 1];
      }
      return null;
    }

    function scheduleRender() {
      if (!rafPending) {
        rafPending = true;
        requestAnimationFrame(render);
      }
    }

    function updateInspector() {
      if (!selectedPart) {
        inspectorEl.innerHTML =
          '<div class="mh-empty"><strong>Chọn 1 bộ phận trên mô hình 3D</strong>' +
          '<p>Bấm trực tiếp vào bất kỳ chi tiết nào (đế laser, bánh răng, trạm xoay, phễu LDR, hộp mạch...) để xem kích thước, vật liệu, vai trò và di dời riêng bộ phận đó.</p></div>';
        return;
      }
      var m = selectedPart.meta;
      var grpName = '';
      groups.forEach(function (g) { if (g.id === m.group) grpName = g.name; });
      var kindTag = m.kind === 'print_red' ? 'PETG Đỏ' : (m.kind === 'print_black' ? 'PETG Đen' : (m.kind === 'laser' ? 'Quang học' : 'Linh kiện / Ref'));
      inspectorEl.innerHTML =
        '<div class="mh-card">' +
          '<div class="mh-card-head">' +
            '<span class="mh-badge mh-b-' + esc(m.kind) + '">' + esc(kindTag) + '</span>' +
            '<span class="mh-grp-tag">' + esc(grpName) + '</span>' +
          '</div>' +
          '<h4>' + esc(m.label) + '</h4>' +
          '<dl class="mh-specs">' +
            '<div><dt>Vật liệu</dt><dd>' + esc(m.material) + '</dd></div>' +
            '<div><dt>Kích thước</dt><dd>' + esc(m.dims) + '</dd></div>' +
            (m.tolerance ? '<div><dt>Dung sai / Lắp</dt><dd>' + esc(m.tolerance) + '</dd></div>' : '') +
            '<div><dt>Số lượng · Thể tích</dt><dd>' + esc(m.qty) + ' cái · ~' + esc(m.volume_cm3) + ' cm³</dd></div>' +
          '</dl>' +
          '<p class="mh-role">' + esc(m.role) + '</p>' +
          '<div class="mh-part-move">' +
            '<label><span>Di dời bộ phận này (xa / gần)</span><strong>' + Math.round(selectedPart.customOffset) + ' mm</strong></label>' +
            '<input type="range" data-part-offset min="-40" max="140" value="' + Math.round(selectedPart.customOffset) + '">' +
          '</div>' +
          '<div class="mh-card-actions">' +
            '<button type="button" data-part-act="focus">Phóng tới chi tiết</button>' +
            '<button type="button" data-part-act="hide">' + (selectedPart.visible ? 'Ẩn bộ phận' : 'Hiện bộ phận') + '</button>' +
            '<button type="button" data-part-act="reset-pos">Về vị trí gốc</button>' +
          '</div>' +
        '</div>';

      var offInput = inspectorEl.querySelector('[data-part-offset]');
      if (offInput) {
        offInput.addEventListener('input', function () {
          selectedPart.customOffset = Number(offInput.value);
          var st = inspectorEl.querySelector('.mh-part-move strong');
          if (st) st.textContent = Math.round(selectedPart.customOffset) + ' mm';
          scheduleRender();
        });
      }
    }

    function renderTree() {
      treeEl.innerHTML = groups.map(function (g) {
        var gParts = g.parts.map(function (n) { return partByName[n]; }).filter(Boolean);
        var allVis = gParts.every(function (p) { return p.visible; });
        var isFoc = focusedGroup === g.id;
        return (
          '<details class="mh-grp" ' + (isFull ? 'open' : '') + ' data-grp="' + esc(g.id) + '">' +
            '<summary>' +
              '<button type="button" class="mh-eye ' + (allVis ? 'on' : 'off') + '" data-grp-eye="' + esc(g.id) + '" title="Bật/tắt cả cụm">' + (allVis ? '👁' : '✕') + '</button>' +
              '<span class="mh-grp-name">' + esc(g.name) + '</span>' +
              '<button type="button" class="mh-hl ' + (isFoc ? 'on' : '') + '" data-grp-hl="' + esc(g.id) + '" title="Làm nổi cụm này">Nổi</button>' +
            '</summary>' +
            '<ul class="mh-plist">' +
              gParts.map(function (p) {
                var selCls = selectedPart === p ? ' selected' : '';
                var offCls = p.visible ? '' : ' muted';
                return (
                  '<li class="mh-pitem' + selCls + offCls + '">' +
                    '<button type="button" class="mh-eye ' + (p.visible ? 'on' : 'off') + '" data-part-eye="' + esc(p.ten) + '" title="Bật/tắt bộ phận">' + (p.visible ? '👁' : '✕') + '</button>' +
                    '<button type="button" class="mh-pname" data-part-sel="' + esc(p.ten) + '">' + esc(p.meta.label) + '</button>' +
                  '</li>'
                );
              }).join('') +
            '</ul>' +
          '</details>'
        );
      }).join('');
    }

    function selectPart(p) {
      selectedPart = p;
      updateInspector();
      treeEl.querySelectorAll('.mh-pitem').forEach(function (li) {
        var btn = li.querySelector('[data-part-sel]');
        li.classList.toggle('selected', !!(p && btn && btn.dataset.partSel === p.ten));
      });
      scheduleRender();
    }

    function applyCamera(key) {
      var c = CAMERA_PRESETS[key] || CAMERA_PRESETS.iso;
      yaw = c.yaw; pitch = c.pitch; zoom = c.zoom; pan = c.pan.slice();
      scheduleRender();
    }

    // Pointer interactions (rotate, pan, wheel zoom, click-pick)
    var drag = null;
    var downPos = null;
    cv.addEventListener('contextmenu', function (e) { e.preventDefault(); });
    cv.addEventListener('pointerdown', function (e) {
      downPos = [e.clientX, e.clientY];
      var mode = (e.button === 2 || e.shiftKey) ? 'pan' : 'rot';
      drag = { x: e.clientX, y: e.clientY, mode: mode };
      cv.setPointerCapture(e.pointerId);
    });
    cv.addEventListener('pointermove', function (e) {
      if (!drag) return;
      var dx = e.clientX - drag.x;
      var dy = e.clientY - drag.y;
      drag.x = e.clientX;
      drag.y = e.clientY;
      if (drag.mode === 'rot') {
        yaw += dx * 0.008;
        pitch = Math.max(-0.25, Math.min(1.54, pitch + dy * 0.006));
      } else {
        var k = 0.65 / zoom;
        var cy = Math.cos(yaw), sy = Math.sin(yaw);
        pan[0] -= (dx * cy) * k;
        pan[1] -= (dx * sy) * k;
        pan[2] += dy * k;
      }
      scheduleRender();
    });
    cv.addEventListener('pointerup', function (e) {
      if (downPos) {
        var moved = Math.hypot(e.clientX - downPos[0], e.clientY - downPos[1]);
        if (moved < 6 && e.button === 0) {
          var hit = pickAt(e.clientX, e.clientY);
          selectPart(hit);
        }
      }
      drag = null;
      downPos = null;
    });
    cv.addEventListener('pointercancel', function () { drag = null; downPos = null; });
    cv.addEventListener('wheel', function (e) {
      e.preventDefault();
      var factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      zoom = Math.max(0.55, Math.min(4.2, zoom * factor));
      scheduleRender();
    }, { passive: false });

    cv.addEventListener('keydown', function (e) {
      var k = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, 0.1], ArrowDown: [0, -0.1] }[e.key];
      if (k) {
        yaw += k[0];
        pitch = Math.max(-0.25, Math.min(1.54, pitch + k[1]));
      } else if (e.key === '+' || e.key === '=') {
        zoom = Math.min(4.2, zoom * 1.2);
      } else if (e.key === '-') {
        zoom = Math.max(0.55, zoom / 1.2);
      } else {
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      scheduleRender();
    });

    explodeSlider.addEventListener('input', function () {
      targetExplode = Number(explodeSlider.value) / 100;
      explodeValEl.textContent = explodeSlider.value + '%';
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) curExplode = targetExplode;
      scheduleRender();
    });

    box.addEventListener('click', function (e) {
      var btn = e.target.closest('button');
      if (!btn) return;
      e.stopPropagation();

      if (btn.dataset.cam) {
        applyCamera(btn.dataset.cam);
        return;
      }
      if (btn.dataset.act) {
        var act = btn.dataset.act;
        if (act === 'zoom-in') { zoom = Math.min(4.2, zoom * 1.25); }
        else if (act === 'zoom-out') { zoom = Math.max(0.55, zoom / 1.25); }
        else if (act === 'toggle-panel') {
          var collapsed = sidebarEl.classList.toggle('collapsed');
          btn.setAttribute('aria-pressed', String(!collapsed));
        } else if (act === 'laser') {
          showLaser = !showLaser;
          btn.setAttribute('aria-pressed', String(showLaser));
        } else if (act === 'refs') {
          showRefs = !showRefs;
          btn.setAttribute('aria-pressed', String(showRefs));
        } else if (act === 'show-all') {
          parts.forEach(function (p) { p.visible = true; });
          showLaser = true; showRefs = true; focusedGroup = null;
          box.querySelector('[data-act="laser"]').setAttribute('aria-pressed', 'true');
          box.querySelector('[data-act="refs"]').setAttribute('aria-pressed', 'true');
          renderTree(); updateInspector();
        } else if (act === 'reset-all') {
          applyCamera('iso');
          targetExplode = 0; curExplode = 0;
          explodeSlider.value = '0'; explodeValEl.textContent = '0%';
          parts.forEach(function (p) { p.visible = true; p.customOffset = 0; });
          showLaser = true; showRefs = true; focusedGroup = null; selectedPart = null;
          box.querySelector('[data-act="laser"]').setAttribute('aria-pressed', 'true');
          box.querySelector('[data-act="refs"]').setAttribute('aria-pressed', 'true');
          renderTree(); updateInspector();
        }
        scheduleRender();
        return;
      }
      if (btn.dataset.grpEye) {
        e.preventDefault();
        var gid = btn.dataset.grpEye;
        var gObj = groups.filter(function (g) { return g.id === gid; })[0];
        if (gObj) {
          var gParts = gObj.parts.map(function (n) { return partByName[n]; }).filter(Boolean);
          var anyOn = gParts.some(function (p) { return p.visible; });
          gParts.forEach(function (p) { p.visible = !anyOn; });
          renderTree(); updateInspector(); scheduleRender();
        }
        return;
      }
      if (btn.dataset.grpHl) {
        e.preventDefault();
        var hid = btn.dataset.grpHl;
        focusedGroup = (focusedGroup === hid) ? null : hid;
        renderTree(); scheduleRender();
        return;
      }
      if (btn.dataset.partEye) {
        var pt = partByName[btn.dataset.partEye];
        if (pt) {
          pt.visible = !pt.visible;
          renderTree(); updateInspector(); scheduleRender();
        }
        return;
      }
      if (btn.dataset.partSel) {
        var ps = partByName[btn.dataset.partSel];
        if (ps) selectPart(ps);
        return;
      }
      if (btn.dataset.partAct && selectedPart) {
        var pa = btn.dataset.partAct;
        if (pa === 'hide') {
          selectedPart.visible = !selectedPart.visible;
          renderTree(); updateInspector(); scheduleRender();
        } else if (pa === 'reset-pos') {
          selectedPart.customOffset = 0;
          updateInspector(); scheduleRender();
        } else if (pa === 'focus') {
          var ctr = selectedPart.meta.center || [170, 0, 45];
          pan = [ctr[0], ctr[1], ctr[2]];
          zoom = 2.4;
          scheduleRender();
        }
      }
    });

    renderTree();
    updateInspector();
    new ResizeObserver(scheduleRender).observe(cv);
    scheduleRender();
  }

  document.querySelectorAll('[data-mo-hinh]').forEach(initViewer);
})();
