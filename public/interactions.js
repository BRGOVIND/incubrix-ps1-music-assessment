(() => {
  const mark = container => [...container.children].forEach((item, i) => item.style.setProperty('--stagger', `${Math.min(i, 5) * 35}ms`));
  for (const id of ['cards', 'library']) {
    const container = document.getElementById(id);
    if (container) { mark(container); new MutationObserver(() => mark(container)).observe(container, {childList:true}); }
  }
  const dialog = document.getElementById('dialog');
  if (dialog) {
    document.addEventListener('click', event => {
      const card = event.target.closest('.card');
      if (card) { const rect = card.getBoundingClientRect(); dialog.style.setProperty('--origin', `${rect.left < innerWidth / 2 ? 20 : 80}% 60%`); }
    }, true);
    const copy = document.createElement('button');
    copy.type = 'button'; copy.className = 'button copy-caption'; copy.textContent = 'Copy caption';
    copy.onclick = async () => {
      try { await navigator.clipboard.writeText(document.getElementById('caption').textContent); copy.textContent = 'Copied'; }
      catch { copy.textContent = 'Select caption text to copy'; }
    };
    dialog.append(copy);
    dialog.addEventListener('close', () => { copy.textContent = 'Copy caption'; });
    dialog.addEventListener('click', event => { if (event.target === dialog) { const r=dialog.getBoundingClientRect(); if(event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom) dialog.close(); } });
  }
})();
