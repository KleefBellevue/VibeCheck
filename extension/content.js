// On bsky.app profile pages, adds a small "VibeCheck" button that opens
// the panel as an overlay. bsky.app is a single-page app, so we watch the URL.
(function () {
  let btn, overlay, lastHandle = null;
  const handleFromUrl = () => (location.pathname.match(/^\/profile\/([^/]+)/) || [])[1];

  function closeOverlay() { if (overlay) { overlay.remove(); overlay = null; } }

  function ensureButton() {
    const handle = handleFromUrl();
    if (handle === lastHandle) return;
    lastHandle = handle;
    closeOverlay();
    if (!handle) { if (btn) btn.style.display = 'none'; return; }
    if (!btn) {
      btn = document.createElement('button');
      btn.textContent = 'VibeCheck';
      Object.assign(btn.style, { position: 'fixed', right: '20px', bottom: '20px', zIndex: 2147483646,
        padding: '9px 16px', borderRadius: '999px', border: '1px solid #3b2a21', background: '#1d1814',
        color: '#f4efe8', font: '500 14px Inter, system-ui, sans-serif', cursor: 'pointer',
        boxShadow: '0 4px 14px rgba(29,24,20,.25)' });
      btn.onclick = open;
      document.body.appendChild(btn);
    }
    btn.style.display = 'block';
  }

  function open() {
    closeOverlay();
    overlay = document.createElement('div');
    Object.assign(overlay.style, { position: 'fixed', right: '20px', bottom: '70px', width: '400px',
      maxWidth: 'calc(100vw - 40px)', maxHeight: 'calc(100vh - 100px)', overflow: 'auto',
      zIndex: 2147483647, borderRadius: '14px', boxShadow: '0 12px 40px rgba(29,24,20,.3)' });
    document.body.appendChild(overlay);
    VCPanel.render(overlay, decodeURIComponent(lastHandle), { onClose: closeOverlay });
  }

  ensureButton();
  setInterval(ensureButton, 800);
})();
