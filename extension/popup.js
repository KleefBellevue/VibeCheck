// Popup: score any handle. If the active tab is a bsky.app profile, prefill it.
const form = document.getElementById('f'), input = document.getElementById('h');
form.onsubmit = e => {
  e.preventDefault();
  const h = input.value.trim().replace(/^@/, '');
  if (h) VCPanel.render(document.getElementById('out'), h);
};
if (globalThis.chrome?.tabs) {
  chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
    const m = tab?.url?.match(/^https:\/\/bsky\.app\/profile\/([^/?#]+)/);
    if (m) input.value = decodeURIComponent(m[1]);
  });
}
