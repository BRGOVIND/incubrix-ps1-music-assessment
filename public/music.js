const get = id => document.getElementById(id);
const audio = get("audio");
let selected = 0;
function selectPart(part, resume = false) {
  const oldTime = resume ? audio.currentTime : 0;
  const playing = resume && !audio.paused;
  audio.src = "../assets/" + music[selected].id + "/" + part + ".mp3";
  audio.onloadedmetadata = () => {
    audio.currentTime = Math.min(oldTime, audio.duration);
    if (playing) audio.play().catch(() => {});
  };
  for (const b of get("parts").children) b.setAttribute("aria-pressed", b.dataset.part === part);
}
function selectTrack(index) {
  selected = index;
  const track = music[index];
  get("title").textContent = track.style;
  get("edition").textContent = String(index+1).padStart(2,"0");
  get("prompt").textContent = track.prompt;
  get("spec").replaceChildren(...[track.key, track.bpm+" BPM", track.duration+" sec"].map(label => {
    const span = document.createElement("span"); span.textContent = label; return span;
  }));
  get("wave").replaceChildren(...track.peaks.map(peak => {
    const bar = document.createElement("i"); bar.style.height = Math.max(5,peak*100)+"%"; return bar;
  }));
  get("download").href = "../assets/"+track.id+"/mix.mp3";
  get("download").download = track.style+"-mix.mp3";
  for (const [i,b] of [...get("library").children].entries()) b.setAttribute("aria-pressed",i===index);
  selectPart("mix");
}
for (const part of ["mix","drums","bass","harmony","melody"]) {
  const b=document.createElement("button"); b.dataset.part=part; b.textContent=part==="mix"?"Full mix":part;
  b.onclick=()=>selectPart(part,true); get("parts").append(b);
}
music.forEach((track,i)=>{
  const b=document.createElement("button"); b.className="track";
  b.innerHTML="<span></span><strong></strong><time></time>";
  b.children[0].textContent=String(i+1).padStart(2,"0");
  b.children[1].textContent=track.style;
  b.children[2].textContent=Math.floor(track.duration/60)+":"+String(track.duration%60).padStart(2,"0");
  b.onclick=()=>selectTrack(i); get("library").append(b);
});
selectTrack(0);

