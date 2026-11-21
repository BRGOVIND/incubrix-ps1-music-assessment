(() => {
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
for(const area of document.querySelectorAll('.launch-visual')){
 const video=area.querySelector('video');const image=area.querySelector(':scope > img');const toggle=area.querySelector('.motion-toggle');
 function play(){if(video&&!reduced.matches){if(!video.src)video.src=video.dataset.src;video.play().then(()=>{toggle.textContent='Pause motion';toggle.setAttribute('aria-pressed','true')}).catch(()=>{toggle.textContent='Play motion'})}}
 if(video){play();toggle.onclick=()=>{if(video.paused){if(!video.src)video.src=video.dataset.src;video.play().catch(()=>{});toggle.textContent='Pause motion';toggle.setAttribute('aria-pressed','true')}else{video.pause();toggle.textContent='Play motion';toggle.setAttribute('aria-pressed','false')}};reduced.addEventListener('change',()=>{if(reduced.matches){video.pause();toggle.textContent='Play motion';toggle.setAttribute('aria-pressed','false')}});document.addEventListener('visibilitychange',()=>{if(document.hidden){video.pause();toggle.textContent='Play motion';toggle.setAttribute('aria-pressed','false')}})}
 area.querySelectorAll('[data-media]').forEach(button=>button.onclick=()=>{area.querySelectorAll('[data-media]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));if(video){video.pause();video.poster=button.dataset.poster;video.dataset.src=button.dataset.media;video.removeAttribute('src');video.load();play()}else {image.src=button.dataset.media;image.alt=["Growth spelled in wooden letter tiles","Social apps on a phone","Social media letter tiles"][Number(button.dataset.media.match(/growth-(\d)/)[1])-1]}});
}
})();
