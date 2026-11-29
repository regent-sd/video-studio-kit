// The Studio look: light or dark, the page menu and the switch. Runs in <head>, before the page paints.
// The choice is kept per Mac under videoStudio.theme (the same key as the Video Review editor); with none saved,
// the page follows the Mac's own setting. Edit here, then run: .venv/bin/python -I review/theme/apply.py
(function () {
  var KEY = 'videoStudio.theme', d = document.documentElement;
  var mq = window.matchMedia ? matchMedia('(prefers-color-scheme: dark)') : null;
  function saved() { try { var t = localStorage.getItem(KEY); return t === 'light' || t === 'dark' ? t : null; } catch (e) { return null; } }
  d.dataset.theme = saved() || (mq && mq.matches ? 'dark' : 'light');
  var NAV = [
    ['Studio', '/studio', 'M3 10.5 12 3l9 7.5M5 9.5V20h14V9.5'],
    ['Review', '/', 'M4 4h16v16H4zM8 4v16M16 4v16M4 9h4M4 15h4M16 9h4M16 15h4'],
    ['Footage', '/library', 'M3 8h18v12H3zM6 5h12M8 2h8'],
    ['Grade', '/grade', 'M12 3a9 9 0 1 1 0 18a9 9 0 0 1 0-18zM12 3v18M12 8h6M12 12h8.5M12 16h6'],
    ['Radar', '/radar', 'M12 12l6-6M21 12a9 9 0 1 1-9-9M17 12a5 5 0 1 1-5-5'],
    ['Assets', '/assets', 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15.5 9.5h.01']
  ];
  var SUN = 'M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4';
  var MOON = 'M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z';
  function icon(p) { return '<svg class="vs-i" viewBox="0 0 24 24" aria-hidden="true"><path d="' + p + '"/></svg>'; }
  window.studioSetTheme = function (t, save) {
    d.dataset.theme = t;
    if (save) { try { localStorage.setItem(KEY, t); } catch (e) { /* private window */ } }
    var bs = document.querySelectorAll('.themetog button');
    for (var i = 0; i < bs.length; i++) bs[i].setAttribute('aria-pressed', String(bs[i].getAttribute('data-set') === t));
    try { window.dispatchEvent(new CustomEvent('studio-theme', { detail: t })); } catch (e) { /* old browser */ }
  };
  function build() {
    var navs = document.querySelectorAll('.pagenav');
    for (var i = 0; i < navs.length; i++) {
      var here = navs[i].getAttribute('data-page');
      navs[i].innerHTML = NAV.map(function (x) {
        return '<a href="' + x[1] + '" title="' + x[0] + '"' + (x[0] === here ? ' class="on" aria-current="page"' : '') + '>' + icon(x[2]) + '<span>' + x[0] + '</span></a>';
      }).join('');
    }
    var togs = document.querySelectorAll('.themetog');
    for (var j = 0; j < togs.length; j++) {
      togs[j].innerHTML = '<button type="button" data-set="light" aria-label="Light theme" title="Light">' + icon(SUN) + '</button>'
        + '<button type="button" data-set="dark" aria-label="Dark theme" title="Dark">' + icon(MOON) + '</button>';
      togs[j].addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) window.studioSetTheme(b.getAttribute('data-set'), true); });
    }
    window.studioSetTheme(d.dataset.theme, false);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
  if (mq && mq.addEventListener) mq.addEventListener('change', function (e) { if (!saved()) window.studioSetTheme(e.matches ? 'dark' : 'light', false); });
  // another window switched (the Mac app keeps several open): follow it
  window.addEventListener('storage', function (e) { if (e.key === KEY && (e.newValue === 'light' || e.newValue === 'dark')) window.studioSetTheme(e.newValue, false); });
})();
