/* 🐺 Lobo — the Wolf Scanner pup.

   A mascot on a tool whose whole pitch is "we publish the losing trades" has
   one hard rule: it is NEVER a signal. Lobo's face mirrors state the page is
   already showing (the BTC regime chip, the session clock, an empty list) and
   nothing else. It does not cheer a coin, it does not predict, and its tips
   are the same principles the rest of the site is built on.

   Everything is drawn here as inline SVG with class-named parts, and every
   colour comes from app.css (.lobo { --pup-* }), which derives them from the
   palette tokens. There is no hex in this file on purpose: the theme test can
   only keep the palette in one place if the mascot does not bring its own.

   Motion is small and opt-out:
     · a blink every few seconds, skipped while the tab is hidden;
     · a tail wag / hop only in answer to something (a tap, a mood change);
     · prefers-reduced-motion turns all of it off, not down.

   API (window.Lobo):
     Lobo.svg(opts)          → markup string, for static use
     Lobo.mount(host, opts)  → controller {set, mood, wag, hop, blink, look, poke}
     Lobo.nap(size)          → a small sleeping pup, decorative, for empty states
     <span data-lobo="mood"> → mounted on load (data-lobo-poke: taps wag)
     Lobo.tips()             → the honest tip list, in the page language
     Lobo.T(zh, en)          → the page-language picker the tips use
*/
(function () {
    'use strict';

    var REDUCED = !!(window.matchMedia &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches);

    var MOODS = ['calm', 'happy', 'worried', 'sleepy', 'shy', 'think', 'wink', 'howl'];

    /* Pages that load i18n.js get window.wolfT. The two public pages that do
       not are single-language, so their <html lang> decides. */
    function T(zh, en) {
        if (typeof window.wolfT === 'function') return window.wolfT(zh, en);
        var l = (document.documentElement.getAttribute('lang') || 'en').toLowerCase();
        return l.indexOf('zh') === 0 ? zh : en;
    }

    function esc(s) {
        return String(s).replace(/[&<>"]/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c];
        });
    }

    /* ── The drawing ──────────────────────────────────────────────────────
       viewBox 0 0 120 120. Parts that only exist in some moods carry
       data-show="mood mood …"; app.css hides them unless the host's m-<mood>
       class is listed. Order is paint order: tail, body, then the head group
       (which tilts as one piece for the howl). */
    function parts(peek) {
        var sit = 'calm happy worried sleepy think wink howl';
        return '' +
        // tail — behind everything
        '<g class="lb-tail">' +
          '<path class="f-fur s-line" d="M80 106C98 108 110 94 107 76C106 69 101 65 97 67C100 76 97 88 84 95Z"/>' +
          '<path class="f-cream" d="M106.6 74.5C105.4 68.6 101 65.3 97.4 67.1C98.6 70.8 99 74.6 98.7 78.4C101.8 78.2 104.6 76.9 106.6 74.5Z"/>' +
        '</g>' +
        // body + chest fluff + bandana
        '<path class="f-fur s-line" d="M36 121C34 100 44 86 60 86C76 86 86 100 84 121Z"/>' +
        '<path class="f-cream" d="M49 96L53.5 100.5L57 95.5L60 100.5L63 95.5L66.5 100.5L71 96C73 104 73 112 71 121L49 121C47 112 47 104 49 96Z"/>' +
        '<g class="lb-scarf">' +
          '<path class="f-scarf" d="M39 86C50 93 70 93 81 86L83 93C71 100 49 100 37 93Z"/>' +
          '<path class="f-scarf-deep" d="M53 96.5L67 96.5L60 108.5Z"/>' +
          '<circle class="f-gold" cx="60" cy="100.5" r="1.7"/>' +
        '</g>' +
        // sitting paws
        '<g class="lb-paws" data-show="' + sit + '">' +
          '<ellipse class="f-cream s-line" cx="48" cy="116.5" rx="8" ry="5"/>' +
          '<ellipse class="f-cream s-line" cx="72" cy="116.5" rx="8" ry="5"/>' +
          '<path class="s-toe" d="M45.5 113.8v3M50.5 113.8v3M69.5 113.8v3M74.5 113.8v3"/>' +
        '</g>' +
        // head — tilts as one piece
        '<g class="lb-head">' +
          '<g class="lb-ear lb-ear-l">' +
            '<path class="f-fur s-line" d="M31 44C26 31 24 17 28 9C30 6 33 6.5 36 9C42 14 48 21 52 28Z"/>' +
            '<path class="f-inner" d="M33.5 37C31.5 29 31 20 33 14.5C37 18 42 23 45.5 28.5Z"/>' +
          '</g>' +
          '<g class="lb-ear lb-ear-r">' +
            '<path class="f-fur s-line" d="M89 44C94 31 96 17 92 9C90 6 87 6.5 84 9C78 14 72 21 68 28Z"/>' +
            '<path class="f-inner" d="M86.5 37C88.5 29 89 20 87 14.5C83 18 78 23 74.5 28.5Z"/>' +
          '</g>' +
          // cowlick, then the head over its base
          '<path class="f-fur s-line" d="M53 25C54 19 58 15 62 13C61 17 62.5 19 66 18C65.5 22 63.5 24.5 61 25.5Z"/>' +
          '<path class="f-fur s-line" d="M60 22C80 22 94 34 95 52L101.5 57.5L94.5 61L98.5 67L90 68.5C85 78 74 84 60 84C46 84 35 78 30 68.5L21.5 67L25.5 61L18.5 57.5L25 52C26 34 40 22 60 22Z"/>' +
          // darker saddle on the crown, cream mask below — the husky face
          '<path class="f-deep" d="M60 23.2C73.5 23.2 85 29.5 90.5 40C82 36.4 72.5 35.6 66.5 38.2L60 41.4L53.5 38.2C47.5 35.6 38 36.4 29.5 40C35 29.5 46.5 23.2 60 23.2Z"/>' +
          '<path class="f-cream" d="M60 40C63.5 46.5 69 50 77 51.5C85.5 53 90 59 88 66C84.5 76 73.5 82 60 82C46.5 82 35.5 76 32 66C30 59 34.5 53 43 51.5C51 50 56.5 46.5 60 40Z"/>' +
          // the scanner gem
          '<path class="f-gem" d="M60 27.6L62.7 31.6L60 35.6L57.3 31.6Z"/>' +
          '<ellipse class="f-blush lb-blush" cx="38.5" cy="67.5" rx="5.6" ry="3.2"/>' +
          '<ellipse class="f-blush lb-blush" cx="81.5" cy="67.5" rx="5.6" ry="3.2"/>' +
          // eyes: open (with the look group the login page steers) …
          '<g class="lb-eo lb-eo-l" data-show="calm worried think wink"><g class="lb-look">' +
            '<ellipse class="f-ink" cx="46" cy="58" rx="5.4" ry="6.6"/>' +
            '<circle class="f-shine" cx="47.9" cy="55.3" r="2"/>' +
            '<circle class="f-shine" cx="44.3" cy="60.7" r=".95"/>' +
          '</g></g>' +
          '<g class="lb-eo lb-eo-r" data-show="calm worried think"><g class="lb-look">' +
            '<ellipse class="f-ink" cx="74" cy="58" rx="5.4" ry="6.6"/>' +
            '<circle class="f-shine" cx="75.9" cy="55.3" r="2"/>' +
            '<circle class="f-shine" cx="72.3" cy="60.7" r=".95"/>' +
          '</g></g>' +
          // … happy arcs, closed arcs, worried brows
          '<path class="s-ink" data-show="happy" d="M40 59.5Q46 51.5 52 59.5"/>' +
          '<path class="s-ink" data-show="happy wink" d="M68 59.5Q74 51.5 80 59.5"/>' +
          '<path class="s-ink" data-show="sleepy shy howl" d="M40 57Q46 62.5 52 57M68 57Q74 62.5 80 57"/>' +
          '<path class="s-brow" data-show="worried" d="M39.5 49.8Q45 46.6 51 45.4M69 45.4Q75 46.6 80.5 49.8"/>' +
          // nose
          '<path class="f-ink" d="M54.5 64.5C54.5 62 65.5 62 65.5 64.5C65.5 67.5 61.5 69.5 60 69.5C58.5 69.5 54.5 67.5 54.5 64.5Z"/>' +
          '<ellipse class="f-shine" cx="58" cy="63.7" rx="1.8" ry=".9" opacity=".7"/>' +
          // mouths
          '<path class="s-mouth" data-show="calm think wink" d="M60 69.5V71.4M53.5 71Q56.75 75 60 71.4Q63.25 75 66.5 71"/>' +
          '<g data-show="happy">' +
            '<path class="f-ink" d="M52.5 70.5Q60 82 67.5 70.5Q60 73.5 52.5 70.5Z"/>' +
            '<path class="f-tongue" d="M55.8 74.6Q60 79.2 64.2 74.6Q60 72.9 55.8 74.6Z"/>' +
          '</g>' +
          '<path class="s-mouth" data-show="worried" d="M60 69.5V71M53.5 74Q56.75 71 60 73Q63.25 75 66.5 72"/>' +
          '<path class="s-mouth" data-show="sleepy shy" d="M60 69.5V71.2M56.5 72.5Q60 75 63.5 72.5"/>' +
          '<ellipse class="f-ink" data-show="howl" cx="60" cy="74.6" rx="3.2" ry="4.3"/>' +
          // paws up over the eyes — "I'm not looking"
          '<g class="lb-pawsup" data-show="shy">' + paw(44, 59, -14) + paw(76, 59, 14) + '</g>' +
        '</g>' +
        // peeking over an edge: paws on the ledge, in front of the chin
        (peek
          ? '<g class="lb-ledge" data-show="' + sit + '">' +
              '<ellipse class="f-cream s-line" cx="35" cy="80" rx="9.5" ry="6.2"/>' +
              '<ellipse class="f-cream s-line" cx="85" cy="80" rx="9.5" ry="6.2"/>' +
              '<path class="s-toe" d="M31.5 75.6v3.2M35.5 75v3.2M39.5 75.6v3.2M80.5 75.6v3.2M84.5 75v3.2M88.5 75.6v3.2"/>' +
            '</g>'
          : '') +
        // mood props
        '<g class="lb-zzz" data-show="sleepy">' +
          '<text class="t-z t-z1" x="93" y="31">z</text>' +
          '<text class="t-z t-z2" x="100" y="21">z</text>' +
          '<text class="t-z t-z3" x="106" y="11">Z</text>' +
        '</g>' +
        '<g class="lb-spark" data-show="happy">' +
          '<path class="f-gem" d="M101 23l1.7 4.1 4.1 1.7-4.1 1.7-1.7 4.1-1.7-4.1-4.1-1.7 4.1-1.7z"/>' +
          '<path class="f-gold" d="M17 27l1.3 3.1 3.1 1.3-3.1 1.3-1.3 3.1-1.3-3.1-3.1-1.3 3.1-1.3z"/>' +
        '</g>' +
        '<text class="t-q" data-show="think" x="105" y="40">?</text>' +
        '<path class="f-moon" data-show="howl" d="M22 5a10 10 0 1 0 9 15a8 8 0 0 1-9-15z"/>';
    }

    /* A paw held up palm-out: pad + three toe beans, so it cannot be read
       as a pair of spectacles (which a plain outlined oval was). */
    function paw(cx, cy, tilt) {
        return '<g transform="rotate(' + tilt + ' ' + cx + ' ' + cy + ')">' +
            '<ellipse class="f-cream s-line" cx="' + cx + '" cy="' + cy + '" rx="11" ry="10"/>' +
            '<ellipse class="f-inner" cx="' + cx + '" cy="' + (cy + 3) + '" rx="4.6" ry="3.6"/>' +
            '<circle class="f-inner" cx="' + (cx - 5.4) + '" cy="' + (cy - 3.6) + '" r="2.1"/>' +
            '<circle class="f-inner" cx="' + cx + '" cy="' + (cy - 5.6) + '" r="2.2"/>' +
            '<circle class="f-inner" cx="' + (cx + 5.4) + '" cy="' + (cy - 3.6) + '" r="2.1"/>' +
            '</g>';
    }

    function svg(opts) {
        opts = opts || {};
        var a11y = opts.decorative
            ? 'aria-hidden="true" focusable="false"'
            : 'role="img" aria-label="' + esc(opts.label || 'Lobo') + '"';
        return '<svg class="lobo-svg" viewBox="0 0 120 120" ' + a11y + '>' +
            parts(!!opts.peek) + '</svg>';
    }

    /* ── Honest tips. Nothing here is about a coin or a direction. ─────── */
    function tips() {
        return [
            T('勝率高不等於賺錢 —— 先看期望值。', 'A high win rate is not profit — check expectancy.'),
            T('空的是常態。沒訊號，也是一種訊號。', 'Empty is normal. No signal is a signal too.'),
            T('每一則訊號都會被結算，講錯的也算。', 'Every signal gets settled — the wrong ones too.'),
            T('先想停損，再想目標。', 'Stop first, target second.'),
            T('倉位大小，比進場點更重要。', 'Position size matters more than the entry.'),
            T('「今天別做」也是一個決定。', '"Not today" is a decision too.'),
            T('回測漂亮不代表實盤會一樣。', 'A pretty backtest is not a live record.'),
            T('我是吉祥物，不是投資建議 🐾', "I'm a mascot, not financial advice 🐾")
        ];
    }

    /* ── Controller ──────────────────────────────────────────────────────── */
    function mount(host, opts) {
        if (!host) return null;
        opts = opts || {};
        host.classList.add('lobo');
        if (opts.peek) host.classList.add('lobo-peek');
        host.innerHTML = svg(opts);
        var current = null, timers = {}, pokes = [];

        function later(key, ms, fn) {
            clearTimeout(timers[key]);
            timers[key] = setTimeout(fn, ms);
        }
        function pulse(cls, ms) {
            if (REDUCED) return;
            host.classList.remove(cls);
            void host.getBoundingClientRect();      // restart the animation
            host.classList.add(cls);
            later(cls, ms, function () { host.classList.remove(cls); });
        }
        var api = {
            el: host,
            mood: function () { return current; },
            set: function (m) {
                if (MOODS.indexOf(m) < 0) m = 'calm';
                if (m === current) return api;
                MOODS.forEach(function (x) { host.classList.remove('m-' + x); });
                host.classList.add('m-' + m);
                var was = current;
                current = m;
                if (m === 'happy' && was) api.wag();
                return api;
            },
            wag: function () { pulse('wag', 1700); return api; },
            hop: function () { pulse('hop', 600); return api; },
            blink: function () { pulse('blink', 160); return api; },
            /* Steer the pupils, each axis in −1…1. Reduced motion keeps the
               direction (it is information, not decoration) without easing. */
            look: function (x, y) {
                var dx = Math.max(-1, Math.min(1, x || 0)) * 2.6,
                    dy = Math.max(-1, Math.min(1, y || 0)) * 2.2;
                host.querySelectorAll('.lb-look').forEach(function (g) {
                    g.style.transform = (dx || dy) ? 'translate(' + dx + 'px,' + dy + 'px)' : '';
                });
                return api;
            },
            /* A tap. Five inside two seconds is a howl. Returns true then. */
            poke: function () {
                var now = Date.now();
                pokes = pokes.filter(function (t) { return now - t < 2000; });
                pokes.push(now);
                if (pokes.length >= 5) {
                    pokes = [];
                    var back = current === 'howl' ? 'calm' : current;
                    api.set('howl');
                    pulse('howling', 2600);
                    later('howl', 2600, function () { api.set(back || 'calm'); });
                    return true;
                }
                api.wag().hop();
                return false;
            }
        };
        api.set(opts.mood || 'calm');

        // Idle blink. Nothing else moves while idle.
        if (!REDUCED && !opts.still) {
            (function next() {
                later('idle', 3200 + Math.random() * 4200, function () {
                    if (!host.isConnected) return;
                    if (!document.hidden) api.blink();
                    next();
                });
            })();
        }
        return api;
    }

    /* A small sleeping pup for "nothing here right now" — decorative, so the
       sentence next to it is what a screen reader hears. */
    function nap(size) {
        var cls = size === 'inline' ? 'lobo-nap lobo-nap-inline' : 'lobo-nap';
        return '<span class="' + cls + '" aria-hidden="true"><span class="lobo m-sleepy">' +
            svg({decorative: true}) + '</span></span>';
    }

    /* Server-rendered slots: <span data-lobo="sleepy"></span> becomes a pup
       once this file runs. Without JS the slot is simply empty. */
    function upgrade(root) {
        (root || document).querySelectorAll('[data-lobo]:not(.lobo)').forEach(function (el) {
            var api = mount(el, {mood: el.getAttribute('data-lobo') || 'calm',
                                 decorative: el.hasAttribute('aria-hidden'),
                                 still: el.hasAttribute('data-lobo-still')});
            // data-lobo-poke: a tap wags (and five quick ones howl)
            if (el.hasAttribute('data-lobo-poke')) el.addEventListener('click', api.poke);
        });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { upgrade(); });
    } else {
        upgrade();
    }

    window.Lobo = {svg: svg, mount: mount, nap: nap, tips: tips, upgrade: upgrade,
                   T: T, MOODS: MOODS, REDUCED: REDUCED};
})();
