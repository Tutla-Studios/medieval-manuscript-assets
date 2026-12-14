for (const b of document.querySelectorAll('[data-copy]')) b.addEventListener('click', async () => {
  const was = b.textContent;
  try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'Credit line copied'; }
  catch { prompt('Copy this credit line:', b.dataset.copy); }
  setTimeout(() => b.textContent = was, 1800);
});
