(() => {
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
for(const area of document.querySelectorAll('.launch-visual')){
 const video=area.querySelector('video');const image=area.querySelector(':scope > img');const toggle=area.querySelector('.motion-toggle');
 function play(){if(video&&!reduced.matches){if(!video.src)video.src=video.dataset.src;video.play().then(()=>{toggle.textContent='Pause motion';toggle.setAttribute('aria-pressed','true')}).catch(()=>{toggle.textContent='Play motion'})}}
 if(video){play();toggle.onclick=()=>{if(video.paused){if(!video.src)video.src=video.dataset.src;video.play().catch(()=>{});toggle.textContent='Pause motion';toggle.setAttribute('aria-pressed','true')}else{video.pause();toggle.textContent='Play motion';toggle.setAttribute('aria-pressed','false')}};reduced.addEventListener('change',()=>{if(reduced.matches){video.pause();toggle.textContent='Play motion';toggle.setAttribute('aria-pressed','false')}});document.addEventListener('visibilitychange',()=>{if(document.hidden){video.pause();toggle.textContent='Play motion';toggle.setAttribute('aria-pressed','false')}})}
 area.querySelectorAll('[data-media]').forEach(button=>button.onclick=()=>{area.querySelectorAll('[data-media]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));if(video){video.pause();video.poster=button.dataset.poster;video.dataset.src=button.dataset.media;video.removeAttribute('src');video.load();play()}else {image.src=button.dataset.media;image.alt=["Growth spelled in wooden letter tiles","Social apps on a phone","Social media letter tiles"][Number(button.dataset.media.match(/growth-(\d)/)[1])-1]}});
}
})();

(() => {
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 document.querySelectorAll('.launch-hero').forEach(scene=>{
  const replay=document.createElement('button');replay.className='replay-scene';replay.type='button';replay.textContent='Replay intro';scene.append(replay);
  replay.onclick=()=>{if(reduced.matches)return;scene.getAnimations({subtree:true}).forEach(animation=>{animation.cancel();animation.play()})};
  const image=scene.querySelector('.launch-visual > img');
  if(image)scene.querySelectorAll('[data-media]').forEach(button=>button.addEventListener('click',()=>{if(!reduced.matches)image.animate([{opacity:.1,transform:'scale(1.05)'},{opacity:.65,transform:'scale(1)'}],{duration:650,easing:'ease-out'})}));
 });
 const video=document.querySelector('.entry-backdrop');const button=document.querySelector('.entry-motion');
 if(video&&button){
  async function start(){if(!video.src)video.src=video.dataset.src;try{await video.play();button.textContent='Pause background';button.setAttribute('aria-pressed','true')}catch{button.textContent='Play background'}}
  if(!reduced.matches)start();
  button.onclick=()=>{if(video.paused)start();else{video.pause();button.textContent='Play background';button.setAttribute('aria-pressed','false')}};
  reduced.addEventListener('change',()=>{if(reduced.matches){video.pause();button.textContent='Play background';button.setAttribute('aria-pressed','false')}});
  document.addEventListener('visibilitychange',()=>{if(document.hidden){video.pause();button.textContent='Play background';button.setAttribute('aria-pressed','false')}});
 }
})();
