"use strict";
const $=id=>document.getElementById(id);
const token=document.querySelector("meta[name=tenreisia-token]").content;
let state={notes:[],messages:[],categories:[],cloud:{models:[]},draft:""},section="",editing=null,toastTimer,modelId="",sending=false;
async function api(path,body) {
  const r=await fetch("/api/"+path,{method:body===undefined?"GET":"POST",headers:{"X-Tenreisia":token,"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});
  const data=await r.json();if(!r.ok){const err=Error(data.error||"Ошибка приложения.");err.status=r.status;throw err;}return data;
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
function syncSendState(){
  const selected=state.cloud.models.some(m=>m.id===modelId);
  $("send").disabled=sending||!state.cloud.connected||!selected||!$("draft").value.trim();
  $("send").title=!state.cloud.connected||!selected?"Выбери модель в настройках":"Отправить · Ctrl+Enter";
}
function renderCloud(){
  const selected=state.cloud.models.some(m=>m.id===modelId);
  const label=selected?"Модель выбрана":state.cloud.connected?"Выбери модель в настройках":"Модель не подключена";
  $("cloud-status").setAttribute("aria-label",label);$("cloud-status").title=label;
  $("cloud-status").classList.toggle("ready",selected);
  $("model-status").textContent=state.cloud.connected?"Cloud.ru подключён":"Cloud.ru не подключён";
  $("disconnect").hidden=!state.cloud.connected;
  $("model").replaceChildren();$("model").append(el("option","",state.cloud.connected?"Выбери модель":"Не подключена"));$("model").firstChild.value="";
  state.cloud.models.forEach(m=>{const o=el("option","",m.id);o.value=m.id;$("model").append(o);});
  $("model").value=state.cloud.models.some(m=>m.id===modelId)?modelId:"";$("disconnect").disabled=!state.cloud.connected;
  renderDiagnostic();
  syncSendState();
  const newConnection=String(state.cloud.connected);
  if($("chat-panel").dataset.connected!==newConnection)$("cloud-key-details").open=!state.cloud.connected;
  $("chat-panel").dataset.connected=newConnection;
}
let diagnosticChecking=false;
function renderDiagnostic(){
  const d=state.cloud.diagnostic;
  const label=d?.message||"Подключение ещё не проверено.";
  $("cloud-diagnostic-status").textContent=label+(Number.isInteger(d?.elapsed_ms)?" · "+d.elapsed_ms+" мс":"");
  $("cloud-check").disabled=!state.cloud.connected||sending||diagnosticChecking;
}
$("cloud-check").onclick=async()=>{
  if(sending||!state.cloud.connected||diagnosticChecking)return;
  diagnosticChecking=true;$("cloud-check").disabled=true;$("cloud-diagnostic-status").textContent="Проверяю каталог…";
  try{state.cloud.diagnostic=await api("cloud-check",{});}catch(err){$("cloud-error").textContent=err.message;}
  finally{diagnosticChecking=false;renderDiagnostic();}
};
let timelineKey="",chatOpened=false,chatScroll=0,chatAtBottom=true,knownMessages=new Set();
function formatInline(parent,source){
  // A deliberately small text-only markup subset. Never interpret HTML or arbitrary URLs.
  const text=String(source);
  const items=/(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*|_[^_\n]+_)/g;
  let index=0,match;
  while((match=items.exec(text))){
    parent.append(document.createTextNode(text.slice(index,match.index)));
    const part=match[0],tag=part.startsWith("`")?"code":part.startsWith("**")?"strong":"em",strip=tag==="strong"?2:1;
    parent.append(el(tag,"",part.slice(strip,-strip)));
    index=match.index+part.length;
  }
  parent.append(document.createTextNode(text.slice(index)));
}
function renderRichText(content){
  const box=el("div","message-text");
  const lines=String(content).replace(/\r\n?/g,"\n").split("\n");
  let i=0;
  const isHeading=line=>/^#{1,4}\s+\S/.test(line),
        isList=line=>/^\s*(?:[-*+]\s+|\d+\.\s+)\S/.test(line),
        isQuote=line=>/^>\s?/.test(line),isCode=line=>/^```/.test(line),
        isScene=line=>chatView.cinematic&&/^(?:#{1,4}\s+)?(?:Сцена|Глава|Часть)(?:\s+\d+|\s*[:—–]\s*\S)/i.test(line),
        isDialogue=line=>chatView.cinematic&&/^—\s*\S/.test(line),
        isThought=line=>chatView.cinematic&&/^\*{0,2}(?:Мысль|Мысли|Внутренний голос|Внутренние мысли)\*{0,2}\s*:/i.test(line.trim()),
        isAction=line=>chatView.cinematic&&(/^\*[^*]+\*$/.test(line.trim())||/^\*{0,2}Действие\*{0,2}\s*:/i.test(line.trim())),
        isDivider=line=>chatView.cinematic&&/^(?:-{3,}|\*{3,}|_{3,})$/.test(line.trim()),
        isTransition=line=>chatView.cinematic&&/^(?:#{1,4}\s+)?(?:Переход|Смена сцены)\s*:\s*\S/i.test(line.trim());
  while(i<lines.length){
    const line=lines[i];
    if(!line.trim()){i++;continue;}
    if(isCode(line)){
      let closing=i+1;while(closing<lines.length&&!/^```\s*$/.test(lines[closing]))closing++;
      if(closing<lines.length){
        const pre=el("pre","message-code"),code=el("code","",lines.slice(i+1,closing).join("\n"));pre.append(code);box.append(pre);i=closing+1;continue;
      }
    }
    if(isDivider(line)){const divider=el("div","scene-divider");divider.setAttribute("role","separator");divider.setAttribute("aria-label","Переход между сценами");divider.append(el("i","scene-transition-gem"));box.append(divider);i++;continue;}
    if(isTransition(line)){const t=el("p","scene-transition");formatInline(t,line.trim().replace(/^#{1,4}\s+/,""));box.append(t);i++;continue;}
    if(isHeading(line)||isScene(line)){const h=el("h3","message-heading"+(isScene(line)?" scene-heading":""));formatInline(h,line.replace(/^#{1,4}\s+/,""));box.append(h);i++;continue;}
    if(isList(line)){
      const ordered=/^\s*\d+\.\s+/.test(line),list=el(ordered?"ol":"ul","message-list");
      if(ordered){const first=Number(line.match(/^\s*(\d+)\./)[1]);if(Number.isSafeInteger(first)&&first>0&&first<10000)list.start=first;}
      while(i<lines.length&&isList(lines[i])&&/^\s*\d+\.\s+/.test(lines[i])===ordered){
        const li=el("li");formatInline(li,lines[i].replace(/^\s*(?:[-*+]|\d+\.)\s+/,""));list.append(li);i++;
      }
      box.append(list);continue;
    }
    if(isQuote(line)){
      const values=[];while(i<lines.length&&isQuote(lines[i]))values.push(lines[i++].replace(/^>\s?/,""));
      const quote=el("blockquote","message-quote");formatInline(quote,values.join("\n"));box.append(quote);continue;
    }
    if(isDialogue(line)||isThought(line)||isAction(line)){
      const p=el("p",isDialogue(line)?"scene-dialogue":isThought(line)?"scene-thought":"scene-action");formatInline(p,line);box.append(p);i++;continue;
    }
    const parts=[line];i++;
    while(i<lines.length&&lines[i].trim()&&!isHeading(lines[i])&&!isList(lines[i])&&!isQuote(lines[i])&&!isCode(lines[i])&&!isScene(lines[i])&&!isDialogue(lines[i])&&!isThought(lines[i])&&!isAction(lines[i])&&!isDivider(lines[i])&&!isTransition(lines[i]))parts.push(lines[i++]);
    const p=el("p");formatInline(p,parts.join("\n"));box.append(p);
  }
  return box;
}
function messageTime(m){
  if(!m.created)return "";
  const d=new Date(m.created);
  if(!Number.isFinite(d.getTime()))return "";
  return new Intl.DateTimeFormat("ru-RU",{hour:"2-digit",minute:"2-digit"}).format(d);
}
function formatDay(m){
  const d=new Date(m.created);if(!Number.isFinite(d.getTime()))return "";
  const today=new Date(),yesterday=new Date();yesterday.setDate(today.getDate()-1);
  if(d.toDateString()===today.toDateString())return "Сегодня";
  if(d.toDateString()===yesterday.toDateString())return "Вчера";
  return new Intl.DateTimeFormat("ru-RU",{day:"numeric",month:"long",year:d.getFullYear()===today.getFullYear()?undefined:"numeric"}).format(d);
}
function messageArticle(m){
  const isUser=m.role==="user",article=el("article","message "+(isUser?"user":"assistant"));article.dataset.messageId=String(m.id);
  if(!isUser&&m.content.length>4000)article.classList.add("long-answer");
  const meta=el("div","message-meta"),label=el("div","sr-only",isUser?"Ты":"Тэнрейсия"),time=el("time","message-time",messageTime(m));
  if(m.created)time.dateTime=m.created;
  meta.append(label,time);
  const body=isUser?el("div","message-text",m.content):renderRichText(m.content);
  article.append(meta,body);
  if(!isUser){
    const actions=el("div","message-actions"),copy=el("button","copy-message");copy.type="button";copy.setAttribute("aria-label","Копировать ответ Тэнрейсии");copy.title="Копировать";
    const icon=document.createElementNS("http://www.w3.org/2000/svg","svg");icon.setAttribute("viewBox","0 0 24 24");icon.setAttribute("fill","none");icon.setAttribute("stroke","currentColor");icon.setAttribute("stroke-width","1.6");icon.setAttribute("aria-hidden","true");
    const rect=document.createElementNS("http://www.w3.org/2000/svg","rect");for(const [k,v] of Object.entries({x:"8",y:"8",width:"12",height:"12",rx:"2"}))rect.setAttribute(k,v);
    const path=document.createElementNS("http://www.w3.org/2000/svg","path");path.setAttribute("d","M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2");icon.append(rect,path);
    const status=el("span","sr-only","Копировать");copy.append(icon,status);
    copy.onclick=async()=>{try{await navigator.clipboard.writeText(m.content);status.textContent="Скопировано";copy.title="Скопировано";copy.dataset.copied="true";setTimeout(()=>{status.textContent="Копировать";copy.title="Копировать";delete copy.dataset.copied;},1600);}catch{status.textContent="Не удалось скопировать";copy.title=status.textContent;}};
    actions.append(copy);article.append(actions);
  }
  return article;
}
function atBottom(target){return target.scrollHeight-target.scrollTop-target.clientHeight<70;}
function syncLatest(){const target=$("messages");if(!chat.open)return;chatAtBottom=atBottom(target);chatScroll=target.scrollTop;$("chat-latest").hidden=chatAtBottom;scheduleReading();}
function goLatest(){const target=$("messages");target.scrollTop=target.scrollHeight;syncLatest();}
function renderMessages(){
  const target=$("messages"),visible=chat.open,stay=!visible?chatAtBottom:atBottom(target),oldTop=target.scrollTop;
  const top=visible?target.getBoundingClientRect().top:0;
  const anchor=visible&&!stay?[...target.querySelectorAll(".message")].find(node=>node.getBoundingClientRect().bottom>top):null;
  const anchorId=anchor?.dataset.messageId,anchorOffset=anchor?anchor.getBoundingClientRect().top-top:0;
  const key=JSON.stringify([state.cloud.connected,modelId,state.messages.map(m=>[m.id,m.content,m.role,m.created])]);
  if(key===timelineKey){renderLive();return;}
  timelineKey=key;
  if(!state.messages.length){
    const w=el("div","welcome"),portrait=el("img","welcome-portrait");portrait.src=(state.avatar_catalog||[]).find(p=>p.id===avatarPrefs.pose)?.[avatarPrefs.quality]||"/empress.webp";portrait.alt="";
    w.append(portrait,el("div","welcome-eyebrow","ЛИЧНОЕ ПРОСТРАНСТВО"),el("h3","","Добро пожаловать."),el("p","",state.cloud.connected?(modelId?"Начнём разговор.":"Выбери модель в настройках."):"Подключи Cloud.ru, чтобы начать разговор."));
    if(!state.cloud.connected||!modelId){const b=el("button","secondary",state.cloud.connected?"Выбрать модель":"Подключить модель");b.onclick=openSettings;w.append(b);}target.replaceChildren(w);
  }else{
    const timeline=el("div","message-timeline");let day="";
    for(const m of state.messages){const next=formatDay(m);if(next&&next!==day){timeline.append(el("div","chat-day",next));day=next;}const node=messageArticle(m);if((knownMessages.size||activeRequestId)&&!knownMessages.has(m.id)){if(chatView.animate)node.classList.add("message-enter");if(chatView.animate&&chatView.glow&&m.role==="assistant")node.classList.add("answer-glow");}timeline.append(node);}
    target.replaceChildren(timeline);
    if(visible){
      if(stay)target.scrollTop=target.scrollHeight;
      else {
        const restored=[...target.querySelectorAll(".message")].find(node=>node.dataset.messageId===anchorId);
        target.scrollTop=restored?target.scrollTop+restored.getBoundingClientRect().top-target.getBoundingClientRect().top-anchorOffset:oldTop;
      }
      syncLatest();
    }
  }
  knownMessages=new Set(state.messages.map(m=>m.id));
  renderLive();
}
async function refresh(first=false){state=await api("state");if(first){restoreDraft();avatarPosition=state.avatar_position||{x:1,y:1};chatWindow=state.chat_geometry||{...DEFAULT_CHAT_WINDOW};modelId=state.cloud.selected_model||"";chatView={...DEFAULT_CHAT_VIEW,...(state.chat_view||{})};readingPosition=state.chat_reading||{bottom:true,message_id:0,offset:0};readingReady=true;applyChatView();}avatarPrefs=state.avatar_preferences||avatarPrefs;desktopActive=!!state.desktop?.active;renderCategories();renderNotes();renderCloud();renderMessages();renderAvatar();
  if(first){resizeDraft();recoverLatest(state.latest_request);}
  if(state.uncertain&&!sending&&!first)$("chat-warning").textContent="Есть запросы с неизвестным результатом. Автоповтор отключён.";
}
function openNote(n){editing=n?.id||null;$("note-heading").textContent=n?"Редактировать запись":"Новая запись";$("note-title").value=n?.title||"";$("note-body").value=n?.body||"";$("note-error").textContent="";$("note-category").replaceChildren(...state.categories.map(c=>{const o=el("option","",c);o.value=c;return o;}));$("note-category").value=n?.category||section||state.categories[0];$("delete-note").hidden=!n;$("note-dialog").showModal();$("note-title").focus();}
let avatarPosition={x:1,y:1},avatarPrefs={pose:"classic",size:240,opacity:100,particles:25,motion:true,quality:"hd",glow:false,shimmer:false,petals:false,float:false,pulse:true,locked:false,profiles:{}},desktopActive=false,drag=null,suppressClick=false,avatarRevision=0,avatarQueue=Promise.resolve(),longPressTimer=null,blockDialogClick=false;
const panel=$("empress-panel"),avatar=$("open-chat"),chat=$("chat-panel");
const DEFAULT_CHAT_STYLE={theme:"graphite",font:"normal",width:"normal",cinematic:true,animate:true,fontFamily:"system",sceneFont:"serif",glow:true,background:"plain"};
const DEFAULT_CHAT_VIEW={...DEFAULT_CHAT_STYLE,fullscreen:false,profiles:{}};
let chatView={...DEFAULT_CHAT_VIEW},readingPosition={bottom:true,message_id:0,offset:0},readingTimer=null,readingQueue=Promise.resolve(),viewQueue=Promise.resolve(),viewRevision=0,readingReady=false,readingMode=false;
const styleKeys=Object.keys(DEFAULT_CHAT_STYLE);
const settingsTabs=["model","look","window"];
function selectSettingsTab(name,focus=false){
  for(const tab of settingsTabs){
    const active=tab===name,b=$("settings-tab-"+tab);
    b.setAttribute("aria-selected",String(active));b.tabIndex=active?0:-1;
    $("settings-"+tab).hidden=!active;if(active&&focus)b.focus();
  }
}
for(const tab of settingsTabs){
  const button=$("settings-tab-"+tab);
  button.onclick=()=>selectSettingsTab(tab);
  button.onkeydown=e=>{
    if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;e.preventDefault();
    let ix=settingsTabs.indexOf(tab);selectSettingsTab(settingsTabs[e.key==="Home"?0:e.key==="End"?2:(ix+(e.key==="ArrowLeft"?2:1))%3],true);
  };
}
function populateStyleProfiles(){
  const control=$("chat-profile"),selected=control.value;
  control.replaceChildren(new Option("Выбрать стиль…",""),...Object.keys(chatView.profiles||{}).map(name=>new Option(name,name)));
  if(Object.hasOwn(chatView.profiles||{},selected))control.value=selected;
  $("chat-profile-load").disabled=$("chat-profile-delete").disabled=!control.value;
}
function applyChatView(){
  for(const key of [...styleKeys,"fullscreen"]){chat.dataset[key]=String(chatView[key]);$("chat-preview").dataset[key]=String(chatView[key]);}
  $("chat-theme").value=chatView.theme;$("chat-background").value=chatView.background;$("chat-font").value=chatView.font;$("chat-line-width").value=chatView.width;
  $("chat-font-family").value=chatView.fontFamily;$("chat-scene-font").value=chatView.sceneFont;
  $("chat-cinematic").checked=chatView.cinematic;$("chat-animate").checked=chatView.animate;$("chat-glow").checked=chatView.glow;
  $("chat-fullscreen").setAttribute("aria-pressed",String(chatView.fullscreen));
  const title=chatView.fullscreen?"Свернуть полноэкранный режим":"На весь экран";
  $("chat-fullscreen").setAttribute("aria-label",title);$("chat-fullscreen").title=title;
  populateStyleProfiles();applyChatWindow();
}
function saveChatView(){
  const value=JSON.parse(JSON.stringify(chatView)),revision=++viewRevision;
  $("chat-style-status").textContent="Сохранение…";
  viewQueue=viewQueue.catch(()=>{}).then(()=>api("chat-view",value)).then(()=>{if(revision===viewRevision)$("chat-style-status").textContent="Сохранено локально";}).catch(()=>{if(revision===viewRevision)$("chat-style-status").textContent="Настройки оформления не сохранены.";});
}
function applyStyle(value){
  const saved=currentReading(),oldCinematic=chatView.cinematic;
  chatView={...chatView,...value};
  applyChatView();
  if(chatView.cinematic!==oldCinematic){timelineKey="";renderMessages();if(liveRequest){const live=$("messages").querySelector(".live-text");if(live)delete live.dataset.content;renderLive();}}
  restoreReading(saved);saveChatView();
}
function changeChatView(){
  applyStyle({theme:$("chat-theme").value,background:$("chat-background").value,font:$("chat-font").value,width:$("chat-line-width").value,cinematic:$("chat-cinematic").checked,animate:$("chat-animate").checked,fontFamily:$("chat-font-family").value,sceneFont:$("chat-scene-font").value,glow:$("chat-glow").checked});
}
for(const id of ["chat-theme","chat-background","chat-font","chat-line-width","chat-cinematic","chat-animate","chat-font-family","chat-scene-font","chat-glow"])$(id).addEventListener("change",changeChatView);
$("chat-fullscreen").onclick=()=>{const saved=currentReading();chatView={...chatView,fullscreen:!chatView.fullscreen};applyChatView();restoreReading(saved);saveChatView();};
$("chat-profile").onchange=()=>{$("chat-profile-load").disabled=$("chat-profile-delete").disabled=!$("chat-profile").value;};
$("chat-profile-save").onclick=()=>{
  const name=$("chat-profile-name").value.trim();
  if(!name||name.length>36||["__proto__","constructor","prototype"].includes(name)){$("chat-style-status").textContent="Введи название своего стиля.";return;}
  if(Object.hasOwn(chatView.profiles,name)&&!confirm("Заменить стиль?"))return;
  if(!Object.hasOwn(chatView.profiles,name)&&Object.keys(chatView.profiles).length>=12){$("chat-style-status").textContent="Можно сохранить до 12 стилей.";return;}
  const profile=Object.fromEntries(styleKeys.map(key=>[key,chatView[key]]));
  chatView={...chatView,profiles:{...chatView.profiles,[name]:profile}};
  $("chat-profile-name").value="";populateStyleProfiles();$("chat-profile").value=name;$("chat-profile").onchange();saveChatView();
};
$("chat-profile-load").onclick=()=>{const name=$("chat-profile").value;if(Object.hasOwn(chatView.profiles,name))applyStyle(chatView.profiles[name]);};
$("chat-profile-delete").onclick=()=>{
  const name=$("chat-profile").value;if(!Object.hasOwn(chatView.profiles,name)||!confirm("Удалить сохранённый стиль?"))return;
  const profiles={...chatView.profiles};delete profiles[name];chatView={...chatView,profiles};populateStyleProfiles();saveChatView();
};
function setReadingMode(enabled){
  const saved=currentReading();readingMode=enabled;chat.dataset.reading=String(enabled);
  $("exit-reading").hidden=!enabled;
  if(chat.open){restoreReading(saved);if(enabled)$("exit-reading").focus({preventScroll:true});else $("chat-identity").focus({preventScroll:true});}
}
$("enter-reading").onclick=()=>{$("cloud-dialog").close();if(!chat.open)toggleChat(true);setReadingMode(true);};
$("exit-reading").onclick=()=>setReadingMode(false);
function currentReading(){
  if(!chat.open)return readingPosition;
  const target=$("messages"),top=target.getBoundingClientRect().top;
  if(atBottom(target))return {bottom:true,message_id:0,offset:0};
  const first=[...target.querySelectorAll(".message[data-message-id]")].find(node=>/^\d+$/.test(node.dataset.messageId)&&node.getBoundingClientRect().bottom>top);
  if(!first)return {bottom:true,message_id:0,offset:0};
  return {bottom:false,message_id:Number(first.dataset.messageId),offset:Math.max(-250000,Math.min(250000,Math.round(first.getBoundingClientRect().top-top)))};
}
function restoreReading(value){
  if(!chat.open)return;
  const target=$("messages");
  const anchor=[...target.querySelectorAll(".message[data-message-id]")].find(node=>node.dataset.messageId===String(value.message_id));
  if(value.bottom||!anchor)target.scrollTop=target.scrollHeight;
  else target.scrollTop+=anchor.getBoundingClientRect().top-target.getBoundingClientRect().top-value.offset;
  syncLatest();
}
function flushReading(){
  clearTimeout(readingTimer);readingTimer=null;
  if(!readingReady)return;
  const value={...readingPosition};
  readingQueue=readingQueue.catch(()=>{}).then(()=>api("chat-reading",value)).catch(()=>{});
}
function scheduleReading(){
  if(!readingReady||!chat.open)return;readingPosition=currentReading();
  clearTimeout(readingTimer);readingTimer=setTimeout(flushReading,320);
}
window.addEventListener("pagehide",()=>{
  if(!readingReady||!chat.open)return;
  const value=currentReading();
  try{fetch("/api/chat-reading",{method:"POST",headers:{"X-Tenreisia":token,"Content-Type":"application/json"},body:JSON.stringify(value),keepalive:true}).catch(()=>{});}catch{}
});

// The touch that opened a modal must never activate a newly revealed control.
document.addEventListener("pointerdown",e=>{if($("avatar-dialog").contains(e.target))blockDialogClick=false;},true);
document.addEventListener("click",e=>{if(blockDialogClick&&$("avatar-dialog").open&&e.detail>0){e.preventDefault();e.stopImmediatePropagation();blockDialogClick=false;}},true);
const clamp=v=>Math.min(1,Math.max(0,v));
const DEFAULT_CHAT_WINDOW={width:866,height:844,x:.5,y:.5};
let chatWindow={...DEFAULT_CHAT_WINDOW},windowDrag=null,geometryQueue=Promise.resolve();
const chatDesktop=()=>!chatView.fullscreen&&window.innerWidth>670&&window.innerHeight>420;
const CHAT_GAP=10;
function chatBounds(){
  const maxW=Math.max(1,window.innerWidth-2*CHAT_GAP),maxH=Math.max(1,window.innerHeight-2*CHAT_GAP);
  return {maxW,maxH,minW:Math.min(360,maxW),minH:Math.min(320,maxH)};
}
function getChatRect(value){
  const b=chatBounds(),w=Math.max(b.minW,Math.min(value.width,b.maxW)),h=Math.max(b.minH,Math.min(value.height,b.maxH));
  return {width:w,height:h,left:CHAT_GAP+Math.max(0,b.maxW-w)*value.x,top:CHAT_GAP+Math.max(0,b.maxH-h)*value.y};
}
function placeChat(rect){
  for(const name of ["width","height","left","top"])chat.style[name]=Math.round(rect[name])+"px";
  chat.style.right="auto";chat.style.bottom="auto";chat.style.margin="0";
}
function applyChatWindow(){
  if(!chat.open)return;
  const wasBottom=atBottom($("messages"));
  if(!chatDesktop()){
    for(const key of ["width","height","left","top","right","bottom","margin"])chat.style.removeProperty(key);
  }else placeChat(getChatRect(chatWindow));
  if(chatOpened&&wasBottom)goLatest();
}
function saveChatWindow(value){
  const copy={...value};
  geometryQueue=geometryQueue.catch(()=>{}).then(()=>api("chat-geometry",copy)).catch(()=>{$("chat-warning").textContent="Положение окна не сохранено.";});
}
function startWindowPointer(e,mode){
  if(e.button!==0||!e.isPrimary||e.pointerType==="touch"||!chatDesktop()||!chat.open)return;
  if(mode==="move"&&e.target.closest("button,input,select,a"))return;
  e.preventDefault();
  const r=chat.getBoundingClientRect();
  windowDrag={id:e.pointerId,mode,x:e.clientX,y:e.clientY,left:r.left,top:r.top,width:r.width,height:r.height,rect:null};
  e.currentTarget.setPointerCapture(e.pointerId);
  chat.classList.add("window-dragging");
}
function moveWindowPointer(e){
  if(!windowDrag||windowDrag.id!==e.pointerId)return;
  const d=windowDrag,b=chatBounds(),dx=e.clientX-d.x,dy=e.clientY-d.y;
  let r={left:d.left,top:d.top,width:d.width,height:d.height};
  if(d.mode==="move"){
    r.left=Math.max(CHAT_GAP,Math.min(window.innerWidth-CHAT_GAP-d.width,d.left+dx));
    r.top=Math.max(CHAT_GAP,Math.min(window.innerHeight-CHAT_GAP-d.height,d.top+dy));
  }else{
    r.width=Math.max(b.minW,Math.min(3000,window.innerWidth-CHAT_GAP-d.left,d.width+dx));
    r.height=Math.max(b.minH,Math.min(2200,window.innerHeight-CHAT_GAP-d.top,d.height+dy));
  }
  d.rect=r;placeChat(r);
}
function endWindowPointer(e){
  if(!windowDrag||windowDrag.id!==e.pointerId)return;
  const d=windowDrag;windowDrag=null;chat.classList.remove("window-dragging");
  if(e.type==="pointercancel"){applyChatWindow();return;}
  if(!d.rect)return;
  const r=d.rect,b=chatBounds();
  const preferredWidth=d.mode==="resize"?Math.round(r.width):chatWindow.width;
  const preferredHeight=d.mode==="resize"?Math.round(r.height):chatWindow.height;
  chatWindow={width:Math.max(360,Math.min(3000,preferredWidth)),height:Math.max(320,Math.min(2200,preferredHeight)),
    x:clamp((r.left-CHAT_GAP)/Math.max(1,b.maxW-r.width)),y:clamp((r.top-CHAT_GAP)/Math.max(1,b.maxH-r.height))};
  applyChatWindow();saveChatWindow(chatWindow);
}
for(const [id,mode] of [["chat-drag-handle","move"],["chat-resize-handle","resize"]]){
  const handle=$(id);handle.addEventListener("pointerdown",e=>startWindowPointer(e,mode));
  handle.addEventListener("pointermove",moveWindowPointer);
  for(const event of ["pointerup","pointercancel","lostpointercapture"])handle.addEventListener(event,endWindowPointer);
}
window.addEventListener("resize",()=>{if(!windowDrag)applyChatWindow();});
$("reset-chat-window").onclick=()=>{chatWindow={...DEFAULT_CHAT_WINDOW};applyChatWindow();saveChatWindow(chatWindow);$("cloud-error").textContent="Размер и положение восстановлены.";};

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
    chat.showModal();applyChatWindow();document.body.classList.add("chat-open");avatar.setAttribute("aria-expanded","true");
    renderAvatar();
    if(!chatOpened)restoreReading(readingPosition);else if(chatAtBottom)goLatest();else{$("messages").scrollTop=chatScroll;syncLatest();}
    chatOpened=true;resizeDraft();$("chat-identity").focus({preventScroll:true});
  }else if(!open&&chat.open){syncLatest();flushReading();chat.close();}
}
chat.addEventListener("cancel",e=>{if(readingMode){e.preventDefault();setReadingMode(false);return;}syncLatest();flushReading();});
chat.addEventListener("close",()=>{readingMode=false;chat.dataset.reading="false";$("exit-reading").hidden=true;document.body.classList.remove("chat-open");avatar.setAttribute("aria-expanded","false");renderAvatar();
  if(!desktopActive)avatar.focus({preventScroll:true});else $("return-avatar").focus({preventScroll:true});
});
function openAvatarSettings(){
  if(!$("avatar-dialog").open&&!chat.open){renderAvatar();$("avatar-dialog").showModal();}
}
avatar.addEventListener("contextmenu",event=>{event.preventDefault();clearTimeout(longPressTimer);suppressClick=true;setTimeout(()=>suppressClick=false,350);openAvatarSettings();});
avatar.addEventListener("keydown",event=>{if(event.key==="ContextMenu"||(event.shiftKey&&event.key==="F10")){event.preventDefault();openAvatarSettings();}});
avatar.onclick=event=>{if(event.detail===0&&!$("avatar-dialog").open)toggleChat(true);};
$("messages").addEventListener("scroll",syncLatest,{passive:true});
$("chat-latest").onclick=goLatest;
$("close-chat").onclick=()=>toggleChat(false);
$("portrait-close").onclick=()=>toggleChat(false);
avatar.addEventListener("pointerdown",e=>{
  if(e.button!==0||!e.isPrimary)return;
  const r=panel.getBoundingClientRect();drag={id:e.pointerId,x:e.clientX,y:e.clientY,left:r.left,top:r.top,moved:false};
  suppressClick=false;avatar.setPointerCapture(e.pointerId);
  clearTimeout(longPressTimer);
  if(e.pointerType==="touch")longPressTimer=setTimeout(()=>{
    if(!drag||drag.moved)return;
    drag.longPressed=true;suppressClick=true;blockDialogClick=true;openAvatarSettings();
  },550);
});
avatar.addEventListener("pointermove",e=>{
  if(!drag||drag.id!==e.pointerId)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(drag.longPressed||(!drag.moved&&Math.hypot(dx,dy)<7))return;
  if(avatarPrefs.locked){clearTimeout(longPressTimer);drag.blocked=true;return;}
  clearTimeout(longPressTimer);drag.moved=true;panel.classList.add("dragging");
  positionFromPixels(drag.left+dx,drag.top+dy);
});
function endDrag(e){
  if(!drag||drag.id!==e.pointerId)return;
  const moved=drag.moved,longPressed=drag.longPressed,blocked=drag.blocked;clearTimeout(longPressTimer);drag=null;panel.classList.remove("dragging");
  if(longPressed||blocked){suppressClick=true;setTimeout(()=>suppressClick=false,400);return;}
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
  panel.dataset.locked=String(avatarPrefs.locked);
  $("portrait-close").classList.toggle("ai-working",sending&&avatarPrefs.pulse);
  $("portrait-close").classList.toggle("static-working",!avatarPrefs.motion);
  const pose=(state.avatar_catalog||[]).find(p=>p.id===avatarPrefs.pose);
  const source=pose?.[avatarPrefs.quality]||(avatarPrefs.quality==="balanced"?"/empress-balanced.webp":"/empress.webp");
  for(const img of document.querySelectorAll("#portrait-close img,.welcome-portrait,.preview-head img")){
    if(img.getAttribute("src")!==source)img.setAttribute("src",source);
    img.dataset.pose=pose?.id||"classic";
  }
  $("avatar-resolution").textContent=avatarPrefs.quality==="balanced"?"Экономичный · 440 × 440":"Оригинал · 1254 × 1254 · без потерь";
  panel.style.setProperty("--avatar-width",avatarPrefs.size+"px");
  panel.style.setProperty("--avatar-mobile-width",Math.round(avatarPrefs.size*.60)+"px");
  const preview=document.querySelector(".preview-art");
  preview.style.setProperty("--preview-width",Math.round(116+((avatarPrefs.size-160)/280)*62)+"px");
  for(const art of document.querySelectorAll(".avatar-art")){
    art.dataset.motion=String(avatarPrefs.motion);
    art.dataset.pose=pose?.id||"classic";
    for(const key of ["glow","shimmer","petals","float"])art.dataset[key]=String(avatarPrefs[key]);
    art.dataset.pulse=String(avatarPrefs.pulse&&sending);
    for(const img of art.querySelectorAll("img"))if(img.getAttribute("src")!==source)img.setAttribute("src",source);
    const petals=art.querySelector(".avatar-petals");
    if(avatarPrefs.petals&&petals.childElementCount===0){
      for(let i=0;i<7;i++){const leaf=el("i");leaf.style.setProperty("--x",(10+i*13)+"%");leaf.style.setProperty("--y",(17+(i*29)%65)+"%");leaf.style.setProperty("--delay",(-i*.8)+"s");petals.append(leaf);}
    } else if(!avatarPrefs.petals)petals.replaceChildren();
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
        star.style.setProperty("--spark-size",(2+i%3*.9)+"px");
        layer.append(star);
      }
    }
  }
}
function syncAvatarControls(){
  const grid=$("pose-grid"),catalog=state.avatar_catalog||[];
  if(grid.childElementCount!==catalog.length){
    grid.replaceChildren();
    for(const pose of catalog){
      const button=el("button","pose-card"),img=el("img"),title=el("span");
      button.type="button";button.dataset.pose=pose.id;button.setAttribute("aria-label",pose.label);
      img.src=pose.thumb;img.alt="";img.loading="lazy";img.decoding="async";title.textContent=pose.label;
      button.append(img,title);button.onclick=()=>{avatarPrefs={...avatarPrefs,pose:pose.id};renderAvatar();persistAvatarPrefs();};grid.append(button);
    }
  }
  for(const button of grid.children)button.setAttribute("aria-pressed",String(button.dataset.pose===avatarPrefs.pose));
  $("pose-selected").textContent=catalog.find(p=>p.id===avatarPrefs.pose)?.label||"Оригинал";
  $("avatar-size-range").value=String(avatarSizes.indexOf(avatarPrefs.size));
  $("avatar-size-range").setAttribute("aria-valuetext",avatarPrefs.size+" пикселей");
  $("avatar-size-value").textContent=avatarPrefs.size+" px";
  $("avatar-opacity").value=String(avatarPrefs.opacity);$("avatar-opacity-value").textContent=avatarPrefs.opacity+"%";
  $("avatar-particles").value=String(avatarPrefs.particles);$("avatar-particles-value").textContent=avatarPrefs.particles+"%";
  $("avatar-motion").checked=avatarPrefs.motion;
  $("avatar-quality").value=avatarPrefs.quality;
  const selectedPreset=Object.entries(state.avatar_presets||{}).find(([name,preset])=>Object.keys(preset).every(key=>avatarPrefs[key]===preset[key]));
  $("avatar-preset").value=selectedPreset?.[0]||"";
  for(const key of ["glow","shimmer","petals","float","pulse","locked"])$("avatar-"+key).checked=!!avatarPrefs[key];
  const profiles=$("avatar-profile-select"),selected=profiles.value;
  profiles.replaceChildren(new Option("Выбрать сохранённый…",""),...Object.keys(avatarPrefs.profiles||{}).map(name=>new Option(name,name)));
  if(Object.hasOwn(avatarPrefs.profiles||{},selected))profiles.value=selected;
  $("avatar-profile-load").disabled=$("avatar-profile-delete").disabled=!profiles.value;
}
function persistAvatarPrefs(){
  clearTimeout(prefsTimer);prefsTimer=null;
  const revision=++prefsRevision,copy=JSON.parse(JSON.stringify(avatarPrefs));
  $("avatar-save-state").textContent="Сохранение…";
  prefsQueue=prefsQueue.catch(()=>{}).then(()=>api("avatar-preferences",copy)).then(()=>{
    if(revision===prefsRevision)$("avatar-save-state").textContent="Сохранено локально";
  }).catch(e=>{if(revision===prefsRevision)$("avatar-save-state").textContent=e.message;});
}
function changeAvatarPrefs(){
  avatarPrefs={...avatarPrefs,size:avatarSizes[Number($("avatar-size-range").value)],
    opacity:Number($("avatar-opacity").value),particles:Number($("avatar-particles").value),motion:$("avatar-motion").checked,quality:$("avatar-quality").value};
  for(const key of ["glow","shimmer","petals","float","pulse","locked"])avatarPrefs[key]=$("avatar-"+key).checked;
  renderAvatar();
  $("avatar-save-state").textContent="Сохранение…";clearTimeout(prefsTimer);prefsTimer=setTimeout(persistAvatarPrefs,220);
}
for(const id of ["avatar-size-range","avatar-opacity","avatar-particles","avatar-motion","avatar-quality","avatar-glow","avatar-shimmer","avatar-petals","avatar-float","avatar-pulse","avatar-locked"]){
  $(id).addEventListener("input",changeAvatarPrefs);
  $(id).addEventListener("change",()=>{changeAvatarPrefs();persistAvatarPrefs();});
}
const avatarTabs=["look","effects","behavior"];
function selectAvatarTab(tab,focus=false){
  for(const name of avatarTabs){
    const active=name===tab,b=$("avatar-tab-"+name);
    b.setAttribute("aria-selected",String(active));b.tabIndex=active?0:-1;$("avatar-"+name).hidden=!active;
    if(active&&focus)b.focus();
  }
}
for(const name of avatarTabs){
  const button=$("avatar-tab-"+name);button.onclick=()=>selectAvatarTab(name);
  button.onkeydown=e=>{if(["ArrowLeft","ArrowRight","Home","End"].includes(e.key)){e.preventDefault();const ix=avatarTabs.indexOf(name);selectAvatarTab(avatarTabs[e.key==="Home"?0:e.key==="End"?2:(ix+(e.key==="ArrowLeft"?2:1))%3],true);}};
}
$("avatar-preset").onchange=()=>{
  const preset=state.avatar_presets?.[$("avatar-preset").value];
  if(preset){avatarPrefs={...avatarPrefs,...preset};renderAvatar();persistAvatarPrefs();}
};
$("avatar-profile-select").onchange=()=>{$("avatar-profile-load").disabled=$("avatar-profile-delete").disabled=!$("avatar-profile-select").value;};
$("avatar-profile-save").onclick=()=>{
  const name=$("avatar-profile-name").value.trim();
  if(!name||name.length>36||["__proto__","constructor","prototype"].includes(name)){toast("Введи название профиля.");return;}
  if(Object.hasOwn(avatarPrefs.profiles,name)&&!confirm("Заменить профиль?"))return;
  if(!Object.hasOwn(avatarPrefs.profiles,name)&&Object.keys(avatarPrefs.profiles).length>=12){toast("Можно сохранить до 12 профилей.");return;}
  const {profiles,...appearance}=avatarPrefs;
  avatarPrefs={...avatarPrefs,profiles:{...profiles,[name]:appearance}};$("avatar-profile-name").value="";renderAvatar();$("avatar-profile-select").value=name;$("avatar-profile-select").onchange();persistAvatarPrefs();
};
$("avatar-profile-load").onclick=()=>{
  const name=$("avatar-profile-select").value;if(!Object.hasOwn(avatarPrefs.profiles,name))return;
  avatarPrefs={...avatarPrefs,...avatarPrefs.profiles[name]};renderAvatar();persistAvatarPrefs();
};
$("avatar-profile-delete").onclick=()=>{
  const name=$("avatar-profile-select").value;if(!Object.hasOwn(avatarPrefs.profiles,name)||!confirm("Удалить профиль?"))return;
  const profiles={...avatarPrefs.profiles};delete profiles[name];avatarPrefs={...avatarPrefs,profiles};renderAvatar();persistAvatarPrefs();
};
$("avatar-dialog").addEventListener("close",()=>{if(prefsTimer)persistAvatarPrefs();});
setInterval(async()=>{if(!desktopActive)return;try{const r=await api("desktop/status");if(!r.active){desktopActive=false;const latest=await api("state");avatarPrefs=latest.avatar_preferences||avatarPrefs;renderAvatar();}}catch{}},2500);
function openSettings(){if($("cloud-dialog").open)return;selectSettingsTab("model");$("api-key").value="";$("cloud-error").textContent="";renderCloud();$("cloud-dialog").showModal();}
// Keep the newest edit, never a request per keystroke. A local recovery buffer
// protects text even if the tab reloads before SQLite has accepted that edit.
const draftBufferKey="tenreisia.draft-buffer.v1";
let draftRevision=0,draftDirty=false,draftTimer=null,draftFlight=false,draftResizeFrame=0;
function readDraftBuffer(){
  try{
    const v=JSON.parse(localStorage.getItem(draftBufferKey)||"null");
    return v&&typeof v.text==="string"&&v.text.length<=12000&&Number.isSafeInteger(v.revision)&&v.revision>0?v:null;
  }catch{return null;}
}
function bufferDraft(){
  try{
    const previous=readDraftBuffer();
    if(!previous||previous.revision<=draftRevision)localStorage.setItem(draftBufferKey,JSON.stringify({revision:draftRevision,text:$("draft").value}));
    return true;
  }catch{return false;}
}
function clearDraftBuffer(revision){
  try{const entry=readDraftBuffer();if(entry&&entry.revision<=revision)localStorage.removeItem(draftBufferKey);}catch{}
}
function nextDraftRevision(){
  draftRevision=Math.max(Date.now()*1000,draftRevision+2,(state.draft_revision||0)+2,(readDraftBuffer()?.revision||0)+2);
  return draftRevision;
}
function restoreDraft(){
  const local=readDraftBuffer(),saved=state.draft_revision||0;
  draftRevision=saved;
  if(local&&(local.revision>saved||(local.revision===saved&&local.text!==(state.draft||"")))){
    draftRevision=local.revision;$("draft").value=local.text;
    if(local.revision===saved){nextDraftRevision();bufferDraft();}
    draftDirty=true;scheduleDraft();
  }else{
    $("draft").value=state.draft||"";draftDirty=false;clearDraftBuffer(saved);
  }
}
function scheduleDraft(delay=180){
  clearTimeout(draftTimer);draftTimer=setTimeout(flushDraft,delay);
}
async function flushDraft(){
  clearTimeout(draftTimer);draftTimer=null;
  if(draftFlight||!draftDirty)return;
  const revision=draftRevision,text=$("draft").value;
  draftFlight=true;draftDirty=false;
  try{
    const result=await api("draft",{text,revision});
    if(revision===draftRevision){
      if(result.accepted){clearDraftBuffer(revision);$("draft-state").textContent="";}
      else if(result.revision>=revision){
        // A newer edit/terminal response won in SQLite. Do not retry stale text.
        $("draft-state").textContent="В базе есть более новый черновик.";
      }
    }
  }catch{
    if(revision===draftRevision){draftDirty=true;$("draft-state").textContent=readDraftBuffer()?.revision===revision?"Черновик сохранён в браузере. Сервер недоступен.":"Черновик пока не сохранён. Проверь запуск.";}
  }finally{
    draftFlight=false;
    if(draftDirty&&draftRevision!==revision)scheduleDraft(0);
  }
}
function preserveDraft(){
  nextDraftRevision();draftDirty=true;
  const backed=bufferDraft();
  if(!backed)$("draft-state").textContent="Локальное хранилище недоступно; сохраняю в базе.";
  scheduleDraft();
}
function flushOnExit(){
  const entry=readDraftBuffer();
  if(!entry||entry.revision!==draftRevision)return;
  // This can run concurrently with an older save; SQLite rejects stale revisions.
  fetch("/api/draft",{method:"POST",headers:{"X-Tenreisia":token,"Content-Type":"application/json"},
    keepalive:true,body:JSON.stringify(entry)}).catch(()=>{});
}
window.addEventListener("pagehide",flushOnExit);
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden")flushOnExit();});
function resizeDraft(){const field=$("draft");field.style.height="auto";const height=Math.min(160,Math.max(58,field.scrollHeight));field.style.height=height+"px";}
function queueDraftResize(){if(!draftResizeFrame)draftResizeFrame=requestAnimationFrame(()=>{draftResizeFrame=0;resizeDraft();});}
$("draft").addEventListener("input",()=>{queueDraftResize();syncSendState();preserveDraft();});
$("draft").addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)&&!e.isComposing){e.preventDefault();if(!$("send").disabled)$("send").click();}});
$("all").onclick=()=>choose("");$("search").oninput=renderNotes;$("new-note").onclick=()=>openNote();$("settings").onclick=openSettings;$("chat-settings").onclick=openSettings;$("welcome-settings").onclick=openSettings;
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(""+b.dataset.close).close());
$("note-form").onsubmit=async e=>{e.preventDefault();try{await api("note",{id:editing,title:$("note-title").value,body:$("note-body").value,category:$("note-category").value});$("note-dialog").close();await refresh();toast("Запись сохранена");}catch(err){$("note-error").textContent=err.message;}};
$("delete-note").onclick=async()=>{if(!confirm("Удалить эту запись из локальной базы?"))return;try{await api("delete",{id:editing});$("note-dialog").close();await refresh();toast("Запись удалена");}catch(err){$("note-error").textContent=err.message;}};
$("cloud-form").onsubmit=async e=>{
  e.preventDefault();if(sending)return;
  $("connect").disabled=true;$("cloud-error").textContent="Загружаем каталог…";
  const key=$("api-key").value;$("api-key").value="";
  try{await modelQueue.catch(()=>{});state.cloud=await api("connect",{key});modelId=state.cloud.selected_model||"";renderCloud();renderMessages();$("cloud-error").textContent="Каталог загружен. Выбери модель.";}
  catch(err){$("cloud-error").textContent=err.message;try{state.cloud.diagnostic=await api("cloud-diagnostic");renderDiagnostic();}catch{}}finally{$("connect").disabled=false;}
};
$("disconnect").onclick=async()=>{if(sending)return;try{await modelQueue.catch(()=>{});state.cloud=await api("disconnect",{});modelId="";renderCloud();renderMessages();$("cloud-error").textContent="Cloud.ru отключён.";}catch(err){$("cloud-error").textContent=err.message;}};
let modelQueue=Promise.resolve(),modelChangeRevision=0;
$("model").onchange=e=>{
  const selected=e.target.value,revision=++modelChangeRevision;modelId=selected;syncSendState();renderCloud();renderMessages();
  modelQueue=modelQueue.catch(()=>{}).then(()=>api("chat-model",{model:selected})).then(latest=>{
    if(revision===modelChangeRevision){state.cloud=latest;modelId=latest.selected_model||"";renderCloud();renderMessages();$("cloud-error").textContent="";}
  }).catch(err=>{if(revision===modelChangeRevision){$("cloud-error").textContent=err.message;}});
};
let liveRequest=null,activeRequestId="",pollTimer=null,pollEpoch=0,liveFrame=0;
const pendingKey="tenreisia.active-request.v1";
function rememberedRequest(){
  try{const id=localStorage.getItem(pendingKey);return id&&/^[a-zA-Z0-9_-]{1,80}$/.test(id)?id:"";}catch{return "";}
}
function rememberRequest(id){localStorage.setItem(pendingKey,id);}
function forgetRequest(id){try{if(rememberedRequest()===id)localStorage.removeItem(pendingKey);}catch{}}
function currentRequest(id,epoch){return epoch===pollEpoch&&activeRequestId===id;}

function setSending(value){
  sending=value;chat.dataset.sending=String(value);syncSendState();renderDiagnostic();renderAvatarEffects();
}
function renderLive(){
  const target=$("messages");
  const before=target.scrollTop,stay=chat.open&&atBottom(target);
  let live=target.querySelector(".live-exchange");
  if(!liveRequest){
    if(live)live.remove();
    if(chat.open){if(stay)target.scrollTop=target.scrollHeight;else target.scrollTop=before;syncLatest();}
    return;
  }
  let timeline=target.querySelector(".message-timeline");
  if(!timeline){timeline=el("div","message-timeline");target.replaceChildren(timeline);}
  if(!live){
    live=el("div","live-exchange");timeline.append(live);
    live.append(messageArticle({id:"live-user",role:"user",content:liveRequest.prompt||"",created:liveRequest.created}));
    const answer=el("article","message assistant live-answer");
    const text=el("div","live-text");answer.append(text);live.append(answer);
    if(chatView.animate)live.classList.add("message-enter");
  }
  live.dataset.state=liveRequest.state;
  const answer=live.querySelector(".live-answer"),text=answer.querySelector(".live-text");
  const content=liveRequest.answer||"";
  if(text.dataset.content!==content||text.dataset.state!==liveRequest.state){
    const firstText=content&&!text.dataset.content;
    text.replaceChildren(content?renderRichText(content):el("span","stream-wait",liveRequest.state==="unknown"?"Текст ответа не получен.":"Ожидаю ответ…"));
    text.dataset.content=content;text.dataset.state=liveRequest.state;
    if(firstText&&chatView.animate&&chatView.glow)answer.classList.add("answer-glow");
  }
  answer.querySelector(".partial-note")?.remove();
  if(liveRequest.state==="unknown")answer.append(el("p","partial-note","Неполный ответ · результат не подтверждён"));
  if(chat.open){if(stay)target.scrollTop=target.scrollHeight;else target.scrollTop=before;syncLatest();}
}
function clearLive(){
  if(liveFrame){cancelAnimationFrame(liveFrame);liveFrame=0;}
  liveRequest=null;
  renderLive();
}
function setLive(request){
  const same=liveRequest?.id===request.id,firstText=!liveRequest?.answer&&!!request.answer;
  if(!same)clearLive();
  liveRequest=request;
  if(!same||firstText||request.state!=="pending"){
    if(liveFrame){cancelAnimationFrame(liveFrame);liveFrame=0;}
    renderLive();
  }else if(!liveFrame)liveFrame=requestAnimationFrame(()=>{liveFrame=0;renderLive();});
}
function schedulePoll(id,epoch,delay=240,missing=0){
  clearTimeout(pollTimer);pollTimer=setTimeout(()=>pollRequest(id,epoch,missing),delay);
}
async function finishStream(request,epoch){
  if(epoch!==pollEpoch)return;
  // Do not discard the displayed partial until the already committed history can be read.
  const previous=liveRequest;if(liveFrame){cancelAnimationFrame(liveFrame);liveFrame=0;}liveRequest=null;
  try{
    await refresh();
    renderLive();
  }catch(err){
    liveRequest=previous;renderLive();throw err;
  }
  if(epoch!==pollEpoch)return;
  if($("draft").value.trim()===request.prompt&&state.draft===""&&
      (request.draft_revision===undefined?!draftDirty:draftRevision<=request.draft_revision)){
    $("draft").value="";draftDirty=false;clearTimeout(draftTimer);draftTimer=null;
    clearDraftBuffer(state.draft_revision||draftRevision);
    draftRevision=Math.max(draftRevision,state.draft_revision||0);resizeDraft();
    $("draft-state").textContent="";
  }
  forgetRequest(request.id);activeRequestId="";setSending(false);renderCloud();
  $("chat-warning").textContent=state.uncertain?"Есть запросы с неизвестным результатом.":"";
  if(state.latest_request?.state==="pending")recoverLatest(state.latest_request);
}
async function acceptStatus(r,id,epoch){
  if(!currentRequest(id,epoch))return true;
  if(r.id!==id)throw Error("Неверный идентификатор ответа.");
  if(r.state==="done"){await finishStream(r,epoch);return true;}
  if(r.state==="pending"){
    setLive(r);$("chat-warning").textContent="Тэнрейсия готовит ответ…";return false;
  }
  if(r.state==="unknown"){
    setLive(r);forgetRequest(id);activeRequestId="";setSending(false);
    $("chat-warning").textContent=(r.diagnostic||"Ответ прерван.")+" Повторный запрос не отправлен.";
    try{state.cloud.diagnostic=await api("cloud-diagnostic");renderDiagnostic();}catch{}
    return true;
  }
  if(r.state==="sealed"){
    clearLive();forgetRequest(id);activeRequestId="";setSending(false);
    if($("draft").value){draftDirty=true;scheduleDraft(0);}
    $("chat-warning").textContent="Запрос не был принят. Поздняя отправка заблокирована. Новый запрос только вручную.";
    return true;
  }
  if(r.state!=="missing")throw Error("Неизвестный статус.");
  return false;
}
async function watchEvents(id,epoch){
  if(!currentRequest(id,epoch))return;
  let reader=null,controller=new AbortController(),timer=null;
  function deadline(ms=22000){clearTimeout(timer);timer=setTimeout(()=>controller.abort(),ms);}
  try{
    // The local stream must deliver its initial status promptly, even if the model thinks.
    deadline(2000);
    const response=await fetch("/api/chat-events?request_id="+encodeURIComponent(id),{
      headers:{"X-Tenreisia":token},cache:"no-store",signal:controller.signal});
    if(!response.ok||!response.body)throw Error("Поток недоступен.");
    reader=response.body.getReader();
    const decoder=new TextDecoder();let buffer="";
    while(currentRequest(id,epoch)){
      const {done,value}=await reader.read();
      if(done)break;
      deadline();buffer+=decoder.decode(value,{stream:true});
      if(buffer.length>1500000)throw Error("Слишком большой пакет.");
      let nl;
      while((nl=buffer.indexOf("\n"))>=0){
        const line=buffer.slice(0,nl);buffer=buffer.slice(nl+1);
        if(!line)continue;
        const r=JSON.parse(line);
        if(r.heartbeat)continue;
        if(r.state==="missing"){schedulePoll(id,epoch,400);return;}
        if(await acceptStatus(r,id,epoch))return;
      }
    }
    if(currentRequest(id,epoch))throw Error("Поток прерван.");
  }catch{
    if(currentRequest(id,epoch)){
      $("chat-warning").textContent="Восстанавливаю сохранённый ответ…";
      schedulePoll(id,epoch,100);
    }
  }finally{clearTimeout(timer);controller.abort();if(reader)try{await reader.cancel();}catch{}}
}
async function pollRequest(id,epoch,missing=0){
  if(!currentRequest(id,epoch))return;
  try{
    let r=await api("request-status",{request_id:id});
    if(!currentRequest(id,epoch))return;
    if(r.state==="missing"){
      if(missing<3){schedulePoll(id,epoch,700,missing+1);return;}
      // Atomic local seal: a delayed original POST cannot start generation after this.
      r=await api("seal-missing",{request_id:id});
    }
    if(await acceptStatus(r,id,epoch))return;
    schedulePoll(id,epoch,240);
  }catch{
    if(!currentRequest(id,epoch))return;
    $("chat-warning").textContent="Связь прервалась. Проверяю сохранённый результат…";
    schedulePoll(id,epoch,1200,missing);
  }
}
function recoverLatest(request){
  const saved=rememberedRequest();
  const id=request?.state==="pending"?request.id:saved;
  if(id){
    if(activeRequestId===id&&sending)return;
    activeRequestId=id;const epoch=++pollEpoch;setSending(true);
    if(request?.id===id)setLive(request);
    $("chat-warning").textContent="Восстанавливаю текущий ответ…";watchEvents(id,epoch);
  }else if(request?.state==="unknown"){
    setLive(request);$("chat-warning").textContent=(request.diagnostic||"Предыдущий ответ не подтверждён.")+" Автоповтор отключён.";
  }
}
async function sendOnce(){
  if(sending||$("send").disabled)return;
  if(rememberedRequest()){recoverLatest(state.latest_request);return;}
  const raw=$("draft").value,text=raw.trim(),model=modelId,id=crypto.randomUUID(),epoch=++pollEpoch;
  try{rememberRequest(id);}catch{$("chat-warning").textContent="Не удалось сохранить ID запроса. Разреши локальное хранилище браузера.";return;}
  // This revision and the request are committed together on the server.
  // Never wait for the background draft writer before invoking the explicit send.
  const revision=nextDraftRevision();bufferDraft();
  clearTimeout(draftTimer);draftTimer=null;draftDirty=false;
  activeRequestId=id;setSending(true);
  setLive({id,prompt:text,answer:"",model,state:"pending",created:new Date().toISOString()});
  $("chat-warning").textContent="Тэнрейсия готовит ответ…";
  try{
    const r=await api("start-stream",{text:raw,model,request_id:id,send_action:true,draft_revision:revision});
    if(!currentRequest(id,epoch))return;
    if(await acceptStatus(r,id,epoch))return;
    watchEvents(id,epoch);
  }catch(err){
    if(!currentRequest(id,epoch))return;
    if(err.status===400||err.status===403){
      clearLive();forgetRequest(id);activeRequestId="";setSending(false);$("chat-warning").textContent=err.message;
      if($("draft").value){draftDirty=true;scheduleDraft(0);}
      try{await refresh();recoverLatest(state.latest_request);}catch{}
    }else{
      $("chat-warning").textContent="Проверяю состояние запроса. Повторной отправки не будет.";watchEvents(id,epoch);
    }
  }
}
$("send").onclick=async()=>{
  if(sending||$("send").disabled)return;
  if(navigator.locks){
    await navigator.locks.request("tenreisia-send",{ifAvailable:true},async lock=>{
      if(lock)await sendOnce();else $("chat-warning").textContent="Запрос уже отправляется из другого окна.";
    });
  }else await sendOnce();
};
refresh(true).then(()=>{if(new URLSearchParams(location.search).get("chat")==="1")toggleChat(true);}).catch(e=>toast(e.message));
