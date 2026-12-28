/* T016 (V0.5.9) · One-click independent board window topmost pin/unpin controller. */
let pinTopmost=false;
const pinTag=(document.querySelector('meta[name=win-tag]')||{}).content||'';

function pinRender(){
 const b=$('pinBtn');
 if(!b)return;
 b.classList.toggle('active',!!pinTopmost);
 b.setAttribute('aria-pressed',pinTopmost?'true':'false');
 b.title=pinTopmost?'当前已置顶（仅限本白板独立窗口），点击取消置顶':'将本白板独立窗口一键置顶（仅限白板自行启动的独立窗口）';
 b.innerHTML='<span class="pin-dot" aria-hidden="true"></span>'+(pinTopmost?'已置顶':'置顶');
}

async function pinSync(){
 try{
  const r=await api({op:'pin',action:'status'});
  pinTopmost=!!r.topmost;
  pinRender();
 }catch{}
}

async function handlePinToggle(){
 const origTitle=document.title;
 const want=!pinTopmost;
 try{
  if(pinTag&&!origTitle.includes(pinTag)){
   document.title=origTitle+' · '+pinTag;
   await new Promise(r=>setTimeout(r,80));
  }
  const r=await api({op:'pin',action:'set',pinned:want});
  pinTopmost=!!r.topmost;
  pinRender();
  if(r.message)notify(r.message);
 }catch(err){
  notify(err.message||'置顶切换失败');
 }finally{
  if(document.title!==origTitle)document.title=origTitle;
 }
}

window.addEventListener('DOMContentLoaded',()=>{pinRender();setTimeout(pinSync,400);});
