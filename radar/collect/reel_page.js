// Radar: read one reel's own page (/reel/<code>/ on Instagram).
// Run by Claude in the owner's own signed-in Chrome (Claude in Chrome) with javascript_tool, after the page has loaded.
// It only reads the page: it never clicks, likes, follows, comments or calls Instagram's private API.
// Reads the numbers beside the first reel on the page (likes, comments, reposts, sends) and its caption.
// Returns a JSON string for `radar.py detail`. Saves and watch time are not shown for other people's reels.
(() => {
  const LABELS = ['Like', 'Unlike', 'Comment', 'Repost', 'Share', 'Save', 'Remove'];
  const like = document.querySelector('svg[aria-label="Like"], svg[aria-label="Unlike"]');
  if (!like) return JSON.stringify({ error: 'no like button found: is the page loaded and signed in?' });
  let col = like.parentElement;
  while (col && !(col.querySelector('svg[aria-label="Comment"]') && col.querySelector('svg[aria-label="Share"]'))) col = col.parentElement;
  if (!col) return JSON.stringify({ error: 'no action column found' });
  const acts = (s) => [...s.querySelectorAll('svg[aria-label]')].filter((x) => LABELS.includes(x.getAttribute('aria-label'))).length;
  const val = (label) => {
    const s = col.querySelector('svg[aria-label="' + label + '"]');
    if (!s) return '';
    let p = s.parentElement, best = '';
    while (p && p !== col && acts(p) === 1) {
      const t = p.innerText.replace(/\s+/g, ' ').trim();
      if (t) best = t;
      p = p.parentElement;
    }
    return best;
  };
  const box = col.parentElement;
  const who = box ? ([...box.querySelectorAll('a[href^="/"]')].map((a) => a.innerText.trim()).find((t) => /^[\w.]+$/.test(t)) || '') : '';
  // The page's own description holds the caption exactly: ... on November 25, 2026: "caption".
  let caption = '';
  const og = (document.querySelector('meta[property="og:description"]') || {}).content || '';
  const m = og.match(/: "([\s\S]*)"\.?\s*$/);
  if (m) caption = m[1];
  if (!caption && box) {
    const c = [...box.querySelectorAll('[role="presentation"] [dir="auto"], h1')].map((e) => e.innerText.trim()).filter((t) => t && t !== who);
    caption = c.sort((x, y) => y.length - x.length)[0] || '';
  }
  return JSON.stringify({
    code: location.pathname.match(/\/reels?\/([\w-]+)/)[1], handle: who,
    likes: val('Like') || val('Unlike'), comments: val('Comment'), reposts: val('Repost'), sends: val('Share'),
    caption: caption.replace(/\s+/g, ' ').slice(0, 300),
  });
})()
