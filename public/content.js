const get = id => document.getElementById(id);
const dialog = get("dialog");
function openPost(post) {
  const file = "../assets/posts/"+post.final_file_url.split("/").pop();
  get("info").textContent=post.platform+" · "+post.format;
  get("postTitle").textContent=post.hook;
  get("caption").textContent=post.caption;
  get("preview").replaceChildren();
  if(post.format!=="Text post"){
    const media=document.createElement(post.format==="Graphic"?"img":"video");
    media.src=file;
    if(media.tagName==="VIDEO") media.controls=true;
    else media.alt=post.hook;
    get("preview").append(media);
  }
  get("assetDownload").href=file; dialog.showModal();
}
function showPosts(){
  const rows=posts.filter(p=>(get("platform").selectedIndex===0||p.platform===get("platform").value)&&(get("format").selectedIndex===0||p.format===get("format").value));
  get("count").textContent=rows.length+" of "+posts.length+" assets";
  get("cards").replaceChildren(...rows.map(post=>{
    const b=document.createElement("button"); b.className="card";
    b.innerHTML="<small></small><strong></strong><span></span>";
    b.children[0].textContent=post.platform;
    b.children[1].textContent=post.hook;
    b.children[2].textContent=post.format+"  ·  "+new Date(post.scheduled_date).toLocaleDateString("en-GB",{day:"numeric",month:"short",timeZone:"UTC"})+"  ↗";
    b.onclick=()=>openPost(post); return b;
  }));
  if(!rows.length) get("cards").textContent="No assets match these filters.";
}
get("close").onclick=()=>dialog.close();
dialog.onclose=()=>get("preview").replaceChildren();
get("platform").onchange=showPosts; get("format").onchange=showPosts;
showPosts();

