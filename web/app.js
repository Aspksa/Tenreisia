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
async function refresh(first=false){state=await api("state");if(first)$("draft").value=state.draft;renderCategories();renderNotes();renderCloud();renderMessages();
  if(state.uncertain)$("chat-warning").textContent="Есть запросы с неизвестным результатом. Автоповтор отключён.";
}
function openNote(n){editing=n?.id||null;$("note-heading").textContent=n?"Редактировать запись":"Новая запись";$("note-title").value=n?.title||"";$("note-body").value=n?.body||"";$("note-error").textContent="";$("note-category").replaceChildren(...state.categories.map(c=>{const o=el("option","",c);o.value=c;return o;}));$("note-category").value=n?.category||section||state.categories[0];$("delete-note").hidden=!n;$("note-dialog").showModal();$("note-title").focus();}
const mobile=window.matchMedia("(max-width:670px)");
function adjustChat(){
  const open=!$("chat-panel").hidden;const modal=open&&mobile.matches;
  document.body.classList.toggle("mobile-chat-open",modal);
  for(const node of document.querySelectorAll(".top,.nav,.workspace"))node.inert=modal;
}
function toggleChat(open){
  $("chat-panel").hidden=!open;$("empress-panel").hidden=open;$("open-chat").setAttribute("aria-expanded",String(open));
  adjustChat();
  if(open){
    $("close-chat").focus({preventScroll:true});
    $("messages").scrollTop=$("messages").scrollHeight;
  }else{
    $("open-chat").focus({preventScroll:true});
  }
}
$("open-chat").onclick=()=>toggleChat(true);
$("close-chat").onclick=()=>toggleChat(false);
$("portrait-close").onclick=()=>toggleChat(false);
mobile.addEventListener("change",adjustChat);
document.addEventListener("keydown",event=>{
  if(event.key==="Escape"&&!$("chat-panel").hidden&&!document.querySelector("dialog[open]")){
    event.preventDefault();toggleChat(false);
  }
  if(event.key==="Tab"&&mobile.matches&&!$("chat-panel").hidden&&!document.querySelector("dialog[open]")){
    const focusable=[...$("chat-panel").querySelectorAll("button:not(:disabled),select:not(:disabled),textarea:not(:disabled)")].filter(e=>e.getClientRects().length);
    if(focusable.length){const first=focusable[0],last=focusable.at(-1);
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
    }
  }
});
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
refresh(true).catch(e=>toast(e.message));
