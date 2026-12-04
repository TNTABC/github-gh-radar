/* =========================================================
   glass-picks.js — 连体玻璃选择器 行为层 v2
   用法：
     GlassPicks.mount(el, { mode:'multi'|'single', exclusive:true, closeOnSelect:true, onChange })
     或给容器加 data-gp-group 自动初始化
   实例方法：values() / labels() / set(vals) / clear() / open(value) / closeAll() / destroy()

   v2 说明：DOM 变成「一个壳 + 壳内的按钮 + 壳内的身体」，
   行为层接口完全没变，老代码不用改。
   ========================================================= */
(function (global, doc) {
  'use strict';

  var DEFAULTS = {
    mode: 'multi',
    exclusive: true,
    closeOnSelect: true,
    onChange: null
  };

  var uid = 0;

  function toArray(nl) { return Array.prototype.slice.call(nl); }

  function mount(root, options) {
    if (!root) throw new Error('GlassPicks.mount: 容器不存在');
    if (root.__glassPicks) return root.__glassPicks;

    var opts = Object.assign({}, DEFAULTS, options || {});
    if (root.dataset.mode) opts.mode = root.dataset.mode;
    if (root.dataset.exclusive === 'false') opts.exclusive = false;
    if (root.dataset.closeOnSelect === 'false') opts.closeOnSelect = false;

    var inst = {
      root: root,
      opts: opts,

      units: function () { return toArray(root.querySelectorAll('.gp')); },

      values: function () {
        return toArray(root.querySelectorAll('.gp.is-on')).map(function (gp) {
          return gp.dataset.value || '';
        }).filter(Boolean);
      },

      labels: function () {
        return toArray(root.querySelectorAll('.gp.is-on')).map(function (gp) {
          var v = gp.querySelector('.gp-value');
          if (v && v.textContent.trim()) return v.textContent.trim();
          var l = gp.querySelector('.gp-label');
          return (l ? l.textContent : (gp.dataset.value || '')).trim();
        });
      },

      set: function (vals) {
        var list = [].concat(vals || []);
        inst.units().forEach(function (gp) {
          var on = list.indexOf(gp.dataset.value) > -1;
          setOn(gp, on, true);
        });
        emit();
        return inst;
      },

      clear: function () { return inst.set([]); },

      open: function (value) {
        var gp = root.querySelector('.gp[data-value="' + value + '"]');
        if (gp) openPanel(gp);
        return inst;
      },

      closeAll: function () { closeAll(null); return inst; },

      destroy: function () {
        root.removeEventListener('click', onClick);
        root.removeEventListener('keydown', onKey);
        doc.removeEventListener('click', onDocClick, true);
        delete root.__glassPicks;
      }
    };

    function emit() {
      if (typeof opts.onChange === 'function') opts.onChange(inst.values(), inst);
    }

    function btn(gp) { return gp.querySelector('.gp-btn'); }

    function setOn(gp, on, silent) {
      if (on && opts.mode === 'single') {
        inst.units().forEach(function (other) {
          if (other !== gp) markOff(other);
        });
      }
      gp.classList.toggle('is-on', !!on);
      var b = btn(gp);
      if (b) b.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (!silent) emit();
    }

    function markOff(gp) {
      gp.classList.remove('is-on');
      var b = btn(gp);
      if (b) b.setAttribute('aria-pressed', 'false');
    }

    /* 打开面板：壳长高，按钮位置不动，所以没有任何布局位移 */
    function openPanel(gp) {
      if (opts.exclusive) closeAll(gp);
      gp.classList.add('is-open');
      var b = btn(gp);
      if (b) b.setAttribute('aria-expanded', 'true');
    }

    function closePanel(gp) {
      gp.classList.remove('is-open');
      var b = btn(gp);
      if (b) b.setAttribute('aria-expanded', 'false');
    }

    function closeAll(except) {
      inst.units().forEach(function (gp) {
        if (gp !== except && gp.classList.contains('is-open')) closePanel(gp);
      });
    }

    function onClick(e) {
      var gp = e.target.closest ? e.target.closest('.gp') : null;
      if (!gp || !root.contains(gp)) return;

      /* 1) 面板里的选项 */
      var opt = e.target.closest('.gp-opt');
      if (opt) {
        var multi = gp.dataset.multi === 'true';
        var nextOn = opt.getAttribute('aria-checked') !== 'true';

        if (!multi) {
          toArray(gp.querySelectorAll('.gp-opt')).forEach(function (o) {
            o.setAttribute('aria-checked', 'false');
          });
        }
        opt.setAttribute('aria-checked', nextOn ? 'true' : 'false');

        var slot = gp.querySelector('.gp-value');
        if (slot) {
          slot.textContent = nextOn
            ? (opt.dataset.label || opt.textContent.trim())
            : (gp.dataset.placeholder || '未选择');
        }
        gp.dataset.choice = nextOn ? (opt.dataset.value || '') : '';
        setOn(gp, nextOn);

        if (opts.closeOnSelect && !multi) closePanel(gp);
        return;
      }

      /* 2) 确认按钮 */
      if (e.target.closest('.gp-apply')) { closePanel(gp); return; }

      /* 3) 按钮本体 */
      var b = e.target.closest('.gp-btn');
      if (!b) return;

      if (gp.dataset.role === 'expand') {
        gp.classList.contains('is-open') ? closePanel(gp) : openPanel(gp);
      } else {
        setOn(gp, !gp.classList.contains('is-on'));
      }
    }

    function onKey(e) {
      var gp = e.target.closest ? e.target.closest('.gp') : null;
      if (!gp) return;

      if (e.key === 'Escape') {
        closePanel(gp);
        var b = btn(gp);
        if (b) b.focus();
        return;
      }
      if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('gp-btn')) {
        e.preventDefault();
        e.target.click();
        return;
      }
      if (e.key === 'ArrowDown' && gp.classList.contains('is-open')) {
        var first = gp.querySelector('.gp-opt');
        if (first) { e.preventDefault(); first.focus(); }
      }
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        if (e.target.classList.contains('gp-opt')) {
          e.preventDefault();
          var opts2 = toArray(gp.querySelectorAll('.gp-opt'));
          var i = opts2.indexOf(e.target);
          var n = e.key === 'ArrowDown' ? i + 1 : i - 1;
          if (opts2[n]) opts2[n].focus();
        }
      }
    }

    function onDocClick(e) {
      if (!root.contains(e.target)) closeAll(null);
    }

    /* 初始化 ARIA：给壳里的身体补上 id 与关联 */
    inst.units().forEach(function (gp) {
      var b = btn(gp);
      if (!b) return;
      b.setAttribute('aria-pressed', gp.classList.contains('is-on') ? 'true' : 'false');
      if (gp.dataset.role === 'expand') {
        b.setAttribute('aria-expanded', gp.classList.contains('is-open') ? 'true' : 'false');
        b.setAttribute('aria-haspopup', 'true');
        var body = gp.querySelector('.gp-body');
        if (body) {
          if (!body.id) body.id = 'gp-body-' + (++uid);
          b.setAttribute('aria-controls', body.id);
        }
      }
    });

    root.addEventListener('click', onClick);
    root.addEventListener('keydown', onKey);
    doc.addEventListener('click', onDocClick, true);

    root.__glassPicks = inst;
    return inst;
  }

  function autoInit(scope) {
    toArray((scope || doc).querySelectorAll('[data-gp-group]')).forEach(function (el) {
      mount(el, {});
    });
  }

  global.GlassPicks = { mount: mount, autoInit: autoInit, version: '2.0.0' };

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', function () { autoInit(); });
  } else {
    autoInit();
  }
})(window, document);
