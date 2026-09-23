/* The palette, for JavaScript.
 *
 * WHY THIS EXISTS. 160 semantic colour literals lived inside <script> blocks —
 * '#4ade80' for up, '#f87171' for down, '#8a99ad' for muted — and they are the
 * reason the site had six greens and five reds. The CSS could be unified in one
 * place; the JS could not, because every inline script had its own copy.
 *
 * READ FROM CSS, NEVER RE-DECLARED. The values come out of app.css's :root at
 * load, so a token changed there changes the charts too. A second list of hexes
 * here would be exactly the drift this file was written to end.
 *
 * Works in BOTH contexts, which is the point: a CSS string can take
 * 'var(--long)', but a canvas fillStyle cannot — it needs a real colour. These
 * are resolved strings, so they are valid in a style attribute, in
 * ctx.fillStyle, and in a charting library's options object alike.
 *
 * Loaded in <head> right after app.css, so the stylesheet is parsed and the
 * custom properties resolve before any inline script runs.
 */
window.WOLF = (function () {
    var cs = getComputedStyle(document.documentElement);
    function t(name, fallback) {
        var v = (cs.getPropertyValue(name) || '').trim();
        /* A fallback per entry, not one shared default: a page that somehow
           loads this without app.css must still get the right colour rather
           than a uniform grey that looks deliberate. */
        return v || fallback;
    }
    return {
        long:       t('--long', '#4ade80'),
        short:      t('--short', '#f87171'),
        upSoft:     t('--up-soft', '#86efac'),
        downSoft:   t('--down-soft', '#fca5a5'),
        muted:      t('--wolf-muted', '#93a3b8'),
        dim:        t('--wolf-dim', '#64748b'),
        text:       t('--wolf-text', '#f3f5f8'),
        gold:       t('--wolf-gold', '#ffd257'),
        champagne:  t('--wolf-champagne', '#f0d49a'),
        blue:       t('--wolf-blue', '#29ddff'),
        violet:     t('--wolf-violet', '#a78bfa'),
        teal:       t('--wolf-teal', '#2dd4bf'),
        orange:     t('--wolf-orange', '#fb923c'),
        amber:      t('--wolf-amber', '#f59e0b'),
        magenta:    t('--wolf-magenta', '#f472b6'),
        card:       t('--wolf-card', 'rgba(28,31,40,0.94)'),
        border:     t('--wolf-border', 'rgba(255,255,255,0.10)'),
        slate:      t('--wolf-slate', '#0a0b0f'),
        /* Direction, by sign, in one place — the ternary that was written out
           by hand ~90 times in index.html alone. */
        dir: function (v) { return v > 0 ? this.long : v < 0 ? this.short : this.muted; }
    };
})();
