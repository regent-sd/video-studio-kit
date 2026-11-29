// Radar: read one account's Reels tab (/<handle>/reels/ on Instagram).
// Run by Claude in the owner's own signed-in Chrome (Claude in Chrome) with javascript_tool. It only reads what the
// page already shows: each reel's view count, and the likes and comments the tile shows when the mouse is over it.
// It never clicks, likes, follows, comments or calls Instagram's private API.
// Returns plain text for `radar.py ingest`: a first line "radar1 <handle> <followers> <rows>", then one
// line per reel: "<code> <views> <likes> <comments> [p]" (p = pinned, - = not shown).
// The Chrome tool cuts long results, so the whole text is also kept in window.__radar: when the
// result ends with "MORE", read the rest with window.__radar.slice(900) (then 1800, ...) and join the pieces.
// Change the last line's number to scroll for older reels (0 = the first screenful, about 12-16 reels;
// 2 = about 36, for an account's first check).
await (async (scrolls) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const seen = new Map();
  const grab = async () => {
    for (const a of document.querySelectorAll('a[href*="/reel/"]')) {
      const m = (a.getAttribute('href') || '').match(/\/reel\/([\w-]+)/);
      if (!m || seen.has(m[1])) continue;
      const views = a.innerText.replace(/\s+/g, ' ').trim();
      const pinned = !!a.querySelector('[aria-label*="Pinned"]');
      const r = a.getBoundingClientRect();
      const o = { bubbles: true, cancelable: true, view: window, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
      a.dispatchEvent(new PointerEvent('pointerover', o));
      a.dispatchEvent(new MouseEvent('mouseover', o));
      let lis = [];
      for (let i = 0; i < 8; i++) {
        await wait(60);
        lis = [...a.querySelectorAll('li')].map((l) => l.innerText.replace(/\s+/g, ' ').trim());
        if (lis.length >= 2) break;
      }
      a.dispatchEvent(new MouseEvent('mouseout', o));
      a.dispatchEvent(new PointerEvent('pointerout', o));
      // Two numbers = likes, comments. One number = the creator hides likes, so it is comments.
      const likes = lis.length >= 2 ? lis[0] : '';
      const comments = lis.length >= 2 ? lis[1] : (lis[0] || '');
      seen.set(m[1], [m[1], views, likes, comments, pinned ? 1 : 0]);
    }
  };
  await grab();
  for (let i = 0; i < scrolls; i++) {
    const all = document.querySelectorAll('a[href*="/reel/"]');
    if (all.length) all[all.length - 1].scrollIntoView();
    window.scrollTo(0, document.body.scrollHeight);
    await wait(2200);
    await grab();
  }
  window.scrollTo(0, 0);
  const head = (document.querySelector('header') || document.body).innerText;
  const f = head.match(/([\d.,]+[KMB]?)\s+followers/i);
  const rows = [...seen.values()].map((r) => [r[0], r[1] || '-', r[2] || '-', r[3] || '-'].join(' ').replace(/,/g, '') + (r[4] ? ' p' : ''));
  window.__radar = ['radar1 ' + location.pathname.split('/')[1] + ' ' + (f ? f[1].replace(/,/g, '') : '-') + ' ' + rows.length, ...rows].join('\n');
  return window.__radar.length > 900 ? window.__radar.slice(0, 900) + 'MORE' : window.__radar;
})(0)
