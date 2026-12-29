"use strict";
const $=id=>document.getElementById(id);
const token=document.querySelector("meta[name=tenreisia-token]").content;
let state={notes:[],messages:[],categories:[],cloud:{models:[]},draft:""},section="",editing=null,preview=null,toastTimer,modelId="",sending=false,draftQueue=Promise.resolve();
async function api(path,body) {
  const r=await fetch("/api/"+path,{method:body===undefined?"GET":"POST",headers:{"X-Tenreisia":token,"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});
  const data=await r.json();if(!r.ok)throw Error(data.error||"Ошибка приложения.");return data;
}
function el(tag,cls,txt){const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n;}
function toast(msg){$("toast").textContent=msg;$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,3500);}
function choose(s){section=s;renderNotes();renderCategories();}
const icons=["◇","✧","◉","▣","✳︎","♡"];
function renderCategories(){
  $("categories").replaceChildren();
  state.categories.forEach((c,i)=>{
    const b=el("button","nav-item"+(section===c?" active":""));b.append(el("span","",icons[i]||"◇"),document.createTextNode(c),el("b","",state.notes.filter(n=>n.category===c).length));b.onclick=()=>choose(c);$("categories").append(b);
  });
  $("all").classList.toggle("active",!section);$("total").textContent=state.notes.length;
  $("noteCount").textContent=state.notes.length;$("categoryCount").textContent=state.categories.length;$("messageCount").textContent=state.message_count;
}
function renderNotes(){
  $("workspace-title").textContent=section||"Пространство знаний";$("list-label").textContent=section||"Все разделы";const q=$("search").value.trim().toLocaleLowerCase();
  const notes=state.notes.filter(n=>(!section||n.category===section)&&(!q||(n.title+" "+n.body).toLocaleLowerCase().includes(q)));
  $("notes").replaceChildren();
  if(!notes.length){const box=el("div","empty");box.append(el("div","symbol","◇"),el("h3","",q?"Ничего не найдено":"Пока здесь тихо"),el("p","",q?"Попробуй другой запрос.":"Добавь первую запись. Она останется в твоей локальной базе."));$("notes").append(box);return;}
  for(const n of notes){const b=el("button","note-card");b.append(el("small","",n.category),el("h3","",n.title),el("p","",n.body||"Без текста"));b.onclick=()=>openNote(n);$("notes").append(b);}
}
function renderCloud(){
  $("cloud-status").textContent=state.cloud.connected?"Cloud.ru подключён":"Модель не подключена";
  $("model").replaceChildren();$("model").append(el("option","",state.cloud.connected?"Выбери модель":"Не подключена"));$("model").firstChild.value="";
  state.cloud.models.forEach(m=>{const o=el("option","",m.id);o.value=m.id;$("model").append(o);});
  $("model").value=state.cloud.models.some(m=>m.id===modelId)?modelId:"";$("disconnect").disabled=!state.cloud.connected;
  $("send").disabled=sending||!state.cloud.connected;
}
function renderMessages(){
  const target=$("messages");const stay=target.scrollHeight-target.scrollTop-target.clientHeight<80;
  if(!state.messages.length){
    const w=el("div","welcome");w.append(el("div","crest","✦"),el("h3","","Добро пожаловать."),el("p","",state.cloud.connected?"Выбери модель и начни разговор.":"Здесь будет наш разговор. Подключи модель Cloud.ru, чтобы начать общение."));
    if(!state.cloud.connected){const b=el("button","secondary","Подключить модель");b.onclick=openSettings;w.append(b);}target.replaceChildren(w);
  }else{
    target.replaceChildren(...state.messages.map(m=>{const b=el("article","message "+m.role);b.append(el("div","label",m.role==="user"?"Ты":"Тэнрейсия"),el("p","",m.content));return b;}));
    if(stay)target.scrollTop=target.scrollHeight;
  }
}
async function refresh(first=false){state=await api("state");if(first){$("draft").value=state.draft;avatarPosition=state.avatar_position||{x:1,y:1};}avatarPrefs=state.avatar_preferences||avatarPrefs;desktopActive=!!state.desktop?.active;renderCategories();renderNotes();renderCloud();renderMessages();renderAvatar();
  if(state.uncertain)$("chat-warning").textContent="Есть запросы с неизвестным результатом. Автоповтор отключён.";
}
function openNote(n){editing=n?.id||null;$("note-heading").textContent=n?"Редактировать запись":"Новая запись";$("note-title").value=n?.title||"";$("note-body").value=n?.body||"";$("note-error").textContent="";$("note-category").replaceChildren(...state.categories.map(c=>{const o=el("option","",c);o.value=c;return o;}));$("note-category").value=n?.category||section||state.categories[0];$("delete-note").hidden=!n;$("note-dialog").showModal();$("note-title").focus();}
let avatarPosition={x:1,y:1},avatarPrefs={size:240,opacity:100,particles:25,motion:true},desktopActive=false,drag=null,suppressClick=false,avatarRevision=0,avatarQueue=Promise.resolve(),longPressTimer=null;
const panel=$("empress-panel"),avatar=$("open-chat"),chat=$("chat-panel");
const clamp=v=>Math.min(1,Math.max(0,v));
function setAvatarPosition(){
  if(panel.hidden)return;
  const rect=panel.getBoundingClientRect(),gap=8;
  const maxX=Math.max(gap,window.innerWidth-rect.width-gap);
  const maxY=Math.max(gap,window.innerHeight-rect.height-gap);
  panel.style.left=Math.round(gap+(maxX-gap)*avatarPosition.x)+"px";
  panel.style.top=Math.round(gap+(maxY-gap)*avatarPosition.y)+"px";
  panel.style.right="auto";panel.style.bottom="auto";
}
function positionFromPixels(x,y){
  const r=panel.getBoundingClientRect(),gap=8;
  avatarPosition={x:clamp((x-gap)/Math.max(1,window.innerWidth-r.width-2*gap)),
                  y:clamp((y-gap)/Math.max(1,window.innerHeight-r.height-2*gap))};
  setAvatarPosition();
}
function renderAvatar(){
  panel.hidden=desktopActive||chat.open;
  renderAvatarEffects();
  $("desktop-launch").hidden=!state.desktop?.supported||desktopActive;
  $("desktop-return").hidden=!desktopActive;
  $("return-avatar").hidden=!desktopActive;
  syncAvatarControls();
  if(!panel.hidden)setAvatarPosition();
}
function toggleChat(open){
  if(open&&!chat.open){
    chat.showModal();document.body.classList.add("chat-open");avatar.setAttribute("aria-expanded","true");
    renderAvatar();$("messages").scrollTop=$("messages").scrollHeight;
  }else if(!open&&chat.open){chat.close();}
}
chat.addEventListener("close",()=>{document.body.classList.remove("chat-open");avatar.setAttribute("aria-expanded","false");renderAvatar();
  if(!desktopActive)avatar.focus({preventScroll:true});else $("return-avatar").focus({preventScroll:true});
});
function openAvatarSettings(){
  if(!$("avatar-dialog").open&&!chat.open){renderAvatar();$("avatar-dialog").showModal();}
}
avatar.addEventListener("contextmenu",event=>{event.preventDefault();clearTimeout(longPressTimer);suppressClick=true;setTimeout(()=>suppressClick=false,350);openAvatarSettings();});
avatar.addEventListener("keydown",event=>{if(event.key==="ContextMenu"||(event.shiftKey&&event.key==="F10")){event.preventDefault();openAvatarSettings();}});
avatar.onclick=event=>{if(event.detail===0&&!$("avatar-dialog").open)toggleChat(true);};
$("close-chat").onclick=()=>toggleChat(false);
$("portrait-close").onclick=()=>toggleChat(false);
avatar.addEventListener("pointerdown",e=>{
  if(e.button!==0||!e.isPrimary)return;
  const r=panel.getBoundingClientRect();drag={id:e.pointerId,x:e.clientX,y:e.clientY,left:r.left,top:r.top,moved:false};
  suppressClick=false;avatar.setPointerCapture(e.pointerId);
  clearTimeout(longPressTimer);
  if(e.pointerType==="touch")longPressTimer=setTimeout(()=>{
    if(!drag||drag.moved)return;
    drag.longPressed=true;suppressClick=true;openAvatarSettings();
  },550);
});
avatar.addEventListener("pointermove",e=>{
  if(!drag||drag.id!==e.pointerId)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(drag.longPressed||(!drag.moved&&Math.hypot(dx,dy)<7))return;
  clearTimeout(longPressTimer);drag.moved=true;panel.classList.add("dragging");
  positionFromPixels(drag.left+dx,drag.top+dy);
});
function endDrag(e){
  if(!drag||drag.id!==e.pointerId)return;
  const moved=drag.moved,longPressed=drag.longPressed;clearTimeout(longPressTimer);drag=null;panel.classList.remove("dragging");
  if(longPressed){suppressClick=true;setTimeout(()=>suppressClick=false,400);return;}
  if(moved){suppressClick=true;setTimeout(()=>suppressClick=false,350);
    const revision=++avatarRevision;const pos={...avatarPosition};
    avatarQueue=avatarQueue.catch(()=>{}).then(()=>api("avatar-position",pos)).catch(()=>{if(revision===avatarRevision)toast("Положение не сохранено.");});
  }else if(e.type==="pointerup"&&!$("avatar-dialog").open){suppressClick=false;setTimeout(()=>{if(!$("avatar-dialog").open)toggleChat(true);},0);}
}
avatar.addEventListener("pointerup",endDrag);avatar.addEventListener("pointercancel",endDrag);avatar.addEventListener("lostpointercapture",endDrag);
window.addEventListener("resize",setAvatarPosition);
$("desktop-launch").onclick=async()=>{
  $("desktop-launch").disabled=true;
  try{if(prefsTimer)persistAvatarPrefs();await prefsQueue;const r=await api("desktop/show",{});desktopActive=r.active;renderAvatar();$("avatar-dialog").close();toast("Аватар на рабочем столе");}
  catch(e){toast(e.message);}finally{$("desktop-launch").disabled=false;}
};
$("desktop-return").onclick=async()=>{
  try{const r=await api("desktop/hide",{});desktopActive=r.active;const latest=await api("state");avatarPrefs=latest.avatar_preferences||avatarPrefs;renderAvatar();$("avatar-dialog").close();toast("Аватар снова на сайте");}catch(e){toast(e.message);}
};
$("return-avatar").onclick=openAvatarSettings;
$("reset-avatar").onclick=async()=>{
  avatarPosition={x:1,y:1};renderAvatar();
  avatarQueue=avatarQueue.catch(()=>{}).then(()=>api("avatar-position",{x:1,y:1})).catch(e=>toast(e.message));await avatarQueue;
};
const avatarSizes=[160,180,200,220,240,280,320,360,400,440];
let prefsQueue=Promise.resolve(),prefsTimer=null,prefsRevision=0;
function renderAvatarEffects(){
  panel.style.setProperty("--avatar-width",avatarPrefs.size+"px");
  panel.style.setProperty("--avatar-mobile-width",Math.round(avatarPrefs.size*.60)+"px");
  const preview=document.querySelector(".preview-art");
  preview.style.setProperty("--preview-width",Math.round(116+((avatarPrefs.size-160)/280)*62)+"px");
  for(const art of document.querySelectorAll(".avatar-art")){
    art.dataset.motion=String(avatarPrefs.motion);
    art.style.setProperty("--portrait-opacity",String(avatarPrefs.opacity/100));
    const count=Math.ceil(avatarPrefs.particles*12/100);
    const layer=art.querySelector(".avatar-particles");
    layer.style.setProperty("--particle-strength",String(.35+avatarPrefs.particles*.005));
    if(layer.childElementCount!==count){
      layer.replaceChildren();
      for(let i=0;i<count;i++){
        const star=document.createElement("i");
        const angle=i*2.399963;
        star.style.setProperty("--x",(50+Math.cos(angle)*(40+(i%3)*3))+"%");
        star.style.setProperty("--y",(50+Math.sin(angle)*(36+(i%4)*3))+"%");
        star.style.setProperty("--delay",(-i*.47)+"s");
        star.style.setProperty("--duration",(4.6+(i%4)*.7)+"s");
        star.style.setProperty("--spark-size",(1.6+i%3*.65)+"px");
        layer.append(star);
      }
    }
  }
}
function syncAvatarControls(){
  $("avatar-size-range").value=String(avatarSizes.indexOf(avatarPrefs.size));
  $("avatar-size-range").setAttribute("aria-valuetext",avatarPrefs.size+" пикселей");
  $("avatar-size-value").textContent=avatarPrefs.size+" px";
  $("avatar-opacity").value=String(avatarPrefs.opacity);$("avatar-opacity-value").textContent=avatarPrefs.opacity+"%";
  $("avatar-particles").value=String(avatarPrefs.particles);$("avatar-particles-value").textContent=avatarPrefs.particles+"%";
  $("avatar-motion").checked=avatarPrefs.motion;
}
function persistAvatarPrefs(){
  clearTimeout(prefsTimer);prefsTimer=null;
  const revision=++prefsRevision,copy={...avatarPrefs};
  $("avatar-save-state").textContent="Сохранение…";
  prefsQueue=prefsQueue.catch(()=>{}).then(()=>api("avatar-preferences",copy)).then(()=>{
    if(revision===prefsRevision)$("avatar-save-state").textContent="Сохранено локально";
  }).catch(e=>{if(revision===prefsRevision)$("avatar-save-state").textContent=e.message;});
}
function changeAvatarPrefs(){
  avatarPrefs={size:avatarSizes[Number($("avatar-size-range").value)],
    opacity:Number($("avatar-opacity").value),particles:Number($("avatar-particles").value),motion:$("avatar-motion").checked};
  renderAvatar();
  $("avatar-save-state").textContent="Сохранение…";clearTimeout(prefsTimer);prefsTimer=setTimeout(persistAvatarPrefs,220);
}
for(const id of ["avatar-size-range","avatar-opacity","avatar-particles","avatar-motion"]){
  $(id).addEventListener("input",changeAvatarPrefs);
  $(id).addEventListener("change",()=>{changeAvatarPrefs();persistAvatarPrefs();});
}
$("avatar-dialog").addEventListener("close",()=>{if(prefsTimer)persistAvatarPrefs();});
setInterval(async()=>{if(!desktopActive)return;try{const r=await api("desktop/status");if(!r.active){desktopActive=false;const latest=await api("state");avatarPrefs=latest.avatar_preferences||avatarPrefs;renderAvatar();}}catch{}},2500);
function openSettings(){$("api-key").value="";$("cloud-error").textContent="";$("cloud-dialog").showModal();}
function saveDraft(){const v=$("draft").value;draftQueue=draftQueue.catch(()=>{}).then(async()=>{await api("draft",{text:v});$("draft-state").textContent="Сохранено локально";}).catch(()=>{$("draft-state").textContent="Не сохранено — проверь запуск";});return draftQueue;}
$("draft").addEventListener("input",()=>{$("draft-state").textContent="Сохранение…";saveDraft();});
$("all").onclick=()=>choose("");$("search").oninput=renderNotes;$("new-note").onclick=()=>openNote();$("settings").onclick=openSettings;$("chat-settings").onclick=openSettings;$("welcome-settings").onclick=openSettings;
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(""+b.dataset.close).close());
$("note-form").onsubmit=async e=>{e.preventDefault();try{await api("note",{id:editing,title:$("note-title").value,body:$("note-body").value,category:$("note-category").value});$("note-dialog").close();await refresh();toast("Запись сохранена");}catch(err){$("note-error").textContent=err.message;}};
$("delete-note").onclick=async()=>{if(!confirm("Удалить эту запись из локальной базы?"))return;try{await api("delete",{id:editing});$("note-dialog").close();await refresh();toast("Запись удалена");}catch(err){$("note-error").textContent=err.message;}};
$("cloud-form").onsubmit=async e=>{e.preventDefault();$("connect").disabled=true;$("cloud-error").textContent="Загружаем каталог…";const key=$("api-key").value;$("api-key").value="";try{state.cloud=await api("connect",{key});modelId="";renderCloud();renderMessages();$("cloud-dialog").close();toast("Каталог моделей загружен");}catch(err){$("cloud-error").textContent=err.message;}finally{$("connect").disabled=false;}};
$("disconnect").onclick=async()=>{try{state.cloud=await api("disconnect",{});modelId="";renderCloud();renderMessages();$("cloud-dialog").close();toast("Модель отключена");}catch(err){$("cloud-error").textContent=err.message;}};
$("model").onchange=e=>modelId=e.target.value;
$("send").onclick=async()=>{if(sending)return;try{preview=await api("preview",{text:$("draft").value,model:$("model").value});$("preview-model").textContent=preview.model;$("preview-text").textContent=preview.messages.map(m=>m.role.toUpperCase()+"\n"+m.content).join("\n\n");$("preview-dialog").showModal();}catch(err){toast(err.message);}};
$("approve").onclick=async()=>{if(!preview||sending)return;sending=true;$("approve").disabled=true;$("send").disabled=true;
  const p=preview;preview=null;$("preview-dialog").close();$("chat-warning").textContent="Тэнрейсия готовит ответ…";
  const requestId=crypto.randomUUID();try{await saveDraft();const r=await api("send",{token:p.token,request_id:requestId,approved:true});if(r.state==="done"){const sent=p.messages.at(-1).content;if($("draft").value.trim()===sent){$("draft").value="";await saveDraft();}await refresh();$("messages").scrollTop=$("messages").scrollHeight;$("chat-warning").textContent=state.uncertain?"Есть запросы с неизвестным результатом.":"";
  }else{$("chat-warning").textContent="Ответ не подтверждён. Повторную отправку не выполняю.";}}catch(err){$("chat-warning").textContent="Результат не подтверждён. "+err.message;}finally{sending=false;$("approve").disabled=false;renderCloud();}};
refresh(true).then(()=>{if(new URLSearchParams(location.search).get("chat")==="1")toggleChat(true);}).catch(e=>toast(e.message));
